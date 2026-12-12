"""Position correction from AprilTag markers at known places (plan task 33-K, docs/tag_localization.md).

apriltag_ros finds the tags in the camera image and publishes where each one is relative to the camera. Each tag's
place in the map is known (config/tags.yaml of vlm_nav_sim, the same file that puts the boards in the simulated
warehouse). From the two, the robot's own pose in the map follows. When that pose differs from the AMCL pose by more
than a small amount, the correction is sent to AMCL as an initial pose, and the correction is recorded.

The module has two parts: the geometry and the decision (pure functions and TagCorrector, tested without ROS) and
the node (main) that connects them to the topics and the transform tree.

Conventions. The tag frame of apriltag_ros has z out of the tag toward the viewer, y down and x to the viewer's left
(measured on the simulated tags, 2026-12-12). A tag is placed by the map position of its centre, its height above
the ground and the yaw of its outward normal (the direction the face points).
"""
import json
import math
import time

import numpy as np

# What is accepted as a sighting. The camera is 320 x 240 pixels: a 0.5 m tag has about 3.6 pixels per module at 3 m.
MAX_RANGE_M = 2.5
MIN_DECISION_MARGIN = 40.0  # apriltag's own measure of how clean the decode is; the simulated tags give 200 and more
# What counts as a correction, and what is too far from AMCL to believe.
# Measured 2026-12-12 against the true pose (28 sightings, robot driving and turning): a tag sighting is off by up to
# 0.15 m and AMCL by up to 0.13 m. A difference of 0.10 m is inside that noise, so it is not corrected; 0.20 m is still
# under the 0.25 m goal tolerance.
CORRECT_ABOVE_M = 0.20  # below this, AMCL and the tag agree and nothing is sent
CORRECT_ABOVE_RAD = 0.10
MAX_JUMP_M = 1.5  # a larger difference is more likely a wrong tag position than a wrong AMCL pose
MAX_JUMP_RAD = 0.8
MIN_PERIOD_S = 3.0  # AMCL needs a few updates to settle on a new pose; no second correction before then
# How sure the correction says it is (the covariance sent to AMCL).
CORRECTION_XY_STD_M = 0.1
CORRECTION_YAW_STD_RAD = 0.05

RETRY_PERIOD_S = 0.05  # how often the sightings waiting for a transform are tried again
RETRY_LIMIT_S = 1.5  # a sighting whose transforms have not come by then is dropped; the next one will do

CORRECTED, AGREES, REJECTED, SETTLING = "corrected", "agrees", "rejected", "settling"


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def transform_matrix(translation, quaternion):
    """4x4 homogeneous transform from a translation (x, y, z) and a quaternion (x, y, z, w)."""
    x, y, z, w = quaternion
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    rotation = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    result = np.eye(4)
    result[:3, :3] = rotation
    result[:3, 3] = translation
    return result


def tag_in_map(x, y, yaw, height):
    """The tag frame in the map: the centre at (x, y, height), the face pointing along `yaw`.

    Tag axes in the map: z is the outward normal, y is straight down, x completes the right-handed frame (the
    viewer's left)."""
    normal = np.array([math.cos(yaw), math.sin(yaw), 0.0])
    down = np.array([0.0, 0.0, -1.0])
    left = np.cross(down, normal)
    result = np.eye(4)
    result[:3, 0], result[:3, 1], result[:3, 2] = left, down, normal
    result[:3, 3] = (x, y, height)
    return result


def planar_pose(matrix):
    """(x, y, yaw) of a frame, taking the heading from its x axis. The robot is planar."""
    return float(matrix[0, 3]), float(matrix[1, 3]), math.atan2(matrix[1, 0], matrix[0, 0])


def robot_in_map(map_to_tag, base_to_tag):
    """The robot's (x, y, yaw) in the map, from the tag's place in the map and the tag as seen from the robot."""
    return planar_pose(map_to_tag @ np.linalg.inv(base_to_tag))


def compose(a, b):
    """The pose b (given in frame a) expressed in the frame a is in: SE(2) product."""
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], wrap(a[2] + b[2]))


def invert(a):
    c, s = math.cos(a[2]), math.sin(a[2])
    return (-(c * a[0] + s * a[1]), s * a[0] - c * a[1], wrap(-a[2]))


def pose_now(tag_pose_then, odom_then, odom_now):
    """The robot pose in the map now, given the tag-derived pose at the time of the image.

    The robot moved between the image and now, which the odometry knows to a few centimetres. The map to odom
    correction at the image time is applied to the odometry pose now."""
    map_to_odom = compose(tag_pose_then, invert(odom_then))
    return compose(map_to_odom, odom_now)


def distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


class TagCorrector:
    """Decides what a sighting of a known tag does. tags maps a tag id to its tag-in-map 4x4 matrix."""

    def __init__(self, tags):
        self.tags = tags
        self.last_correction_s = None
        self.counts = {CORRECTED: 0, AGREES: 0, REJECTED: 0, SETTLING: 0}

    def consider(self, tag_id, base_to_tag, current_pose, decision_margin, stamp_s):
        """One sighting. base_to_tag: the tag frame in the robot's base frame. current_pose: the AMCL pose
        (x, y, yaw) in the map at the time of the image. Returns a dict with `action` and the numbers behind it."""
        decision = {"tag": tag_id, "stamp_s": round(stamp_s, ndigits=3), "action": REJECTED}
        if tag_id not in self.tags:
            decision["reason"] = "unknown tag id"
            return self._count(decision)
        seen_range = float(np.hypot(base_to_tag[0, 3], base_to_tag[1, 3]))
        decision["range_m"] = round(seen_range, ndigits=3)
        if seen_range > MAX_RANGE_M:
            decision["reason"] = f"too far ({seen_range:.2f} m, limit {MAX_RANGE_M} m)"
            return self._count(decision)
        if decision_margin < MIN_DECISION_MARGIN:
            decision["reason"] = f"weak detection (margin {decision_margin:.0f}, limit {MIN_DECISION_MARGIN:.0f})"
            return self._count(decision)
        tag_pose = robot_in_map(self.tags[tag_id], base_to_tag)
        error_m = distance(tag_pose, current_pose)
        error_rad = abs(wrap(tag_pose[2] - current_pose[2]))
        decision.update(tag_pose=[round(v, ndigits=4) for v in tag_pose],
                        amcl_pose=[round(v, ndigits=4) for v in current_pose],
                        error_m=round(error_m, ndigits=4), error_rad=round(error_rad, ndigits=4))
        if error_m > MAX_JUMP_M or error_rad > MAX_JUMP_RAD:
            decision["reason"] = (f"differs from AMCL by {error_m:.2f} m and {error_rad:.2f} rad: "
                                  "more likely a wrong tag position than a wrong pose")
            return self._count(decision)
        if error_m < CORRECT_ABOVE_M and error_rad < CORRECT_ABOVE_RAD:
            decision["action"] = AGREES
            return self._count(decision)
        if self.last_correction_s is not None and stamp_s - self.last_correction_s < MIN_PERIOD_S:
            decision["action"] = SETTLING
            return self._count(decision)
        self.last_correction_s = stamp_s
        decision["action"] = CORRECTED
        return self._count(decision)

    def _count(self, decision):
        self.counts[decision["action"]] += 1
        return decision


def load_tags(path):
    """The tags file: a list of entries with id, x, y, yaw (direction the face points) and height (centre), all
    required."""
    import yaml
    with open(path) as handle:
        entries = yaml.safe_load(handle)["tags"]
    return {int(entry["id"]): tag_in_map(x=entry["x"], y=entry["y"], yaw=entry["yaw"], height=entry["height"])
            for entry in entries}


def covariance_for_initial_pose():
    covariance = [0.0] * 36
    covariance[0] = covariance[7] = CORRECTION_XY_STD_M**2
    covariance[35] = CORRECTION_YAW_STD_RAD**2
    return covariance


def record_line(decision):
    return json.dumps(decision, sort_keys=True)


def main(args=None):  # pragma: no cover - runs in the application container
    import rclpy
    from apriltag_msgs.msg import AprilTagDetectionArray
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.node import Node
    from rclpy.time import Time
    from std_msgs.msg import String
    from tf2_ros import Buffer, TransformListener

    rclpy.init(args=args)
    node = Node("tag_localizer", parameter_overrides=[rclpy.parameter.Parameter("use_sim_time", value=True)])
    node.declare_parameter("tags_file", "")
    node.declare_parameter("log_file", "/tmp/tag_corrections.jsonl")
    node.declare_parameter("family", "tag36h11")
    node.declare_parameter(name="log_all", value=False)  # also record the sightings that agree and the ones that settle
    corrector = TagCorrector(load_tags(node.get_parameter("tags_file").value))
    log_path = node.get_parameter("log_file").value
    family = node.get_parameter("family").value
    log_all = node.get_parameter("log_all").value
    buffer = Buffer()
    # Its own thread: the lookups below wait for a transform that is a few milliseconds newer than the latest one, and
    # a listener on this node's single executor thread could not receive it while the callback waits (2026-12-12:
    # most sightings were dropped that way and corrections took 2 to 12 s).
    TransformListener(buffer, node, spin_thread=True)
    initial_pose = node.create_publisher(PoseWithCovarianceStamped, "/initialpose", qos_profile=10)
    recorded = node.create_publisher(String, "/vlm_nav/tag_correction", qos_profile=10)

    def pose_of(target, source, at):
        t = buffer.lookup_transform(target, source, at).transform
        q = t.rotation
        return planar_pose(transform_matrix((t.translation.x, t.translation.y, t.translation.z), (q.x, q.y, q.z, q.w)))

    pending = []  # (detection, stamp, wall time received): sightings whose transforms have not all arrived yet

    def handle(detection, stamp):
        """Act on one sighting. False if a transform is not there yet (try again), True when it has been dealt with."""
        try:
            t = buffer.lookup_transform("base_link", f"{family}:{detection.id}", stamp).transform
            q = t.rotation
            base_to_tag = transform_matrix((t.translation.x, t.translation.y, t.translation.z), (q.x, q.y, q.z, q.w))
            amcl = pose_of("map", "base_link", stamp)
            odom_then = pose_of("odom", "base_link", stamp)
            odom_now = pose_of("odom", "base_link", Time())
        except Exception as error:  # the transforms of this image arrive a little after the detection message
            if log_all:
                node.get_logger().info(f"tag {detection.id}: waiting for a transform at {stamp.nanoseconds / 1e9:.2f}: "
                                       f"{str(error)[:60]}")
            return False
        decision = corrector.consider(tag_id=detection.id, base_to_tag=base_to_tag, current_pose=amcl,
                                      decision_margin=detection.decision_margin, stamp_s=stamp.nanoseconds / 1e9)
        if decision["action"] == CORRECTED:
            corrected = pose_now(tuple(decision["tag_pose"]), odom_then, odom_now)
            pose = PoseWithCovarianceStamped()
            pose.header.frame_id = "map"
            pose.header.stamp = node.get_clock().now().to_msg()
            pose.pose.pose.position.x, pose.pose.pose.position.y = corrected[0], corrected[1]
            pose.pose.pose.orientation.z = math.sin(corrected[2] / 2)
            pose.pose.pose.orientation.w = math.cos(corrected[2] / 2)
            pose.pose.covariance = covariance_for_initial_pose()
            initial_pose.publish(pose)
            decision["sent_pose"] = [round(v, ndigits=4) for v in corrected]
        if decision["action"] in (CORRECTED, REJECTED) or log_all:
            line = record_line(decision)
            node.get_logger().info(f"tag {decision['tag']}: {decision['action']}: {line}")
            recorded.publish(String(data=line))
            with open(log_path, "a") as handle_file:
                handle_file.write(line + "\n")
        return True

    def retry():
        now = time.time()
        pending[:] = [(d, s, t) for d, s, t in pending if now - t < RETRY_LIMIT_S and not handle(d, s)]

    def on_detections(message):
        stamp = Time.from_msg(message.header.stamp)
        for detection in message.detections:
            if detection.family == family and not handle(detection, stamp):
                pending.append((detection, stamp, time.time()))

    node.create_timer(RETRY_PERIOD_S, retry)
    node.create_subscription(AprilTagDetectionArray, "/detections", on_detections, qos_profile=10)
    rclpy.spin(node)
    return 0
