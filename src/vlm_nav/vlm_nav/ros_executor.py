"""ROS-backed executor for the mission service (plan epics 1, 2, 3).

Runs inside the application container, next to the navigator. It uses:
- Nav2 `ComputePathToPose` to check each proposed stop and leg before the route is shown,
- Nav2 `NavigateToPose` to drive to each approved stop,
- the latest colour frame for photos, and the Ollama client for detection, classification,
  planning, and summaries.

Unverified until the image is built and the simulation runs (see docs/validation.md).
"""

import json
import math
import os
import threading
import time
from pathlib import Path

import cv2
import rclpy
from cv_bridge import CvBridge
from nav2_msgs.action import ComputePathToPose, NavigateToPose
from nav_msgs.msg import OccupancyGrid
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import Image, LaserScan
from std_msgs.msg import Float32, String
from std_srvs.srv import Empty, Trigger
from tf2_ros import Buffer, TransformException, TransformListener

from vlm_nav.arrival import ARRIVAL_SERVICE, NO_POSE, arrived, distance, too_far
from vlm_nav.localization import LocalizationHealth
from vlm_nav.classify import classification_prompt
from vlm_nav.perception import InferenceClient
from vlm_nav.photos import unused_path
from vlm_nav.plan import OccupancyView, check_keepout, validate_route
from vlm_nav.scan_match import MapMatcher
from vlm_nav.reasons import LOCALIZATION_LOST, RejectedInput, WAYPOINT_UNREACHABLE
from vlm_nav.start_position_client import StartPositionClient

FRESH_SECONDS = 2.0
ACTION_TIMEOUT = 120.0
CANCEL_WAIT_SECONDS = 10.0  # how long a timed-out goal has to end after it is asked to
GOAL_SUCCEEDED = 4  # action_msgs/GoalStatus
POSE_WAIT_SECONDS = 2.0  # how long to wait for a pose newer than the goal result
POSE_REQUEST_SECONDS = 0.5  # AMCL publishes only when the robot moves: after this long it is asked for a pose
GOAL_CANCELED = 5
HEALTH_TOPIC = "/vlm_nav/localization_health"
HEALTH_PERIOD_S = 0.2  # 5 Hz: at 0.2 m/s a 1 s delay is 0.2 m of pose error (33-U.3)
UNCERTAINTY_TOPIC = "/vlm_nav/localization_uncertainty_m"  # Float32, metres (33-U.1)
CAMERA_CHECK_TOPIC = "/vlm_nav/camera_check"  # the start check of the camera, JSON, latched (34-C)
UNCERTAINTY_PERIOD_S = 0.2
SCAN_CHECK_PERIOD_S = 0.3  # how often the newest lidar scan is scored against the map
# 30-B: the project behaviour tree for route stops, as installed in the Nav2 container. VLM_BT_XML="" turns it off
# (Nav2's default tree then drives every goal).
BEHAVIOR_TREE = "/ws/install/vlm_nav_bringup/share/vlm_nav_bringup/config/behavior_trees/vlm_navigate_to_pose.xml"


class _DriveTimeout(Exception):
    """A navigation goal was not answered or did not finish in time. The text is for the operator."""


def _cancel_if_accepted(future):
    handle = future.result()
    if handle is not None and handle.accepted:
        handle.cancel_goal_async()


def _yaw(orientation):
    return 2.0 * math.atan2(orientation.z, orientation.w)


def _pose(x, y, yaw, frame="map"):
    pose = PoseStamped()
    pose.header.frame_id = frame
    pose.pose.position.x, pose.pose.position.y = float(x), float(y)
    pose.pose.orientation.z, pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
    return pose


class RosExecutor:
    def __init__(self, zone_poses, inference_url, photo_dir, clearance=0.45, home=(0.0, 0.0), clock=time.monotonic,
                 areas=None):
        self.zone_poses = dict(zone_poses)
        self.behavior_tree = os.environ.get("VLM_BT_XML", BEHAVIOR_TREE)
        self.areas = areas  # areas.Areas: a stop inside a keep-out area is refused (plan 30-Z)
        self.clearance = clearance
        self.home = home
        self.photo_dir = Path(photo_dir)
        self.photo_dir.mkdir(parents=True, exist_ok=True)
        self.backend = InferenceClient(inference_url, timeout=ACTION_TIMEOUT, box_convention="normalized")
        self.clock = clock
        self._bridge = CvBridge()
        self._frame = None
        self._frame_time = 0.0
        self._map = None
        self._matcher = None  # MapMatcher of the latest map
        self._scan = None  # the newest lidar scan not yet scored
        self.scan_check = os.environ.get("VLM_SCAN_CHECK", "1") != "0"
        self._goal = None
        self._pose = None  # (x, y, time) of the last AMCL pose
        self.health = LocalizationHealth()  # 30-L: AMCL against the odometry; refuses motion while it is faulty
        self.last_navigate_note = ""
        self.last_navigate_fault = ""  # LOCALIZATION_LOST when the last navigate stopped for it
        self.last_navigate_refusal = ""  # WAYPOINT_IN_KEEP_OUT when the last navigate was refused for the stop's place
        self.last_navigate_timeout = ""  # what happened when the last navigate ran out of time, for the operator
        self._lock = threading.Lock()
        rclpy.init()
        self.node = Node("mission_executor")
        self.node.create_subscription(Image, "/camera/color/image_raw", self._on_image, qos_profile_sensor_data)
        # /map is latched by map_server (transient local): a volatile subscriber never receives it.
        self.node.create_subscription(
            OccupancyGrid,
            "/map",
            self._on_map,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        # AMCL publishes its pose latched (transient local), like /map.
        self.node.create_subscription(
            PoseWithCovarianceStamped,
            "/amcl_pose",
            self._on_pose,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self.node.create_subscription(Odometry, "/odom", self._on_odom, qos_profile_sensor_data)
        self._camera_check = None
        self.node.create_subscription(
            String,
            CAMERA_CHECK_TOPIC,
            self._on_camera_check,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self._health_pub = self.node.create_publisher(String, HEALTH_TOPIC, qos_profile=10)
        self.node.create_timer(HEALTH_PERIOD_S, self._publish_health)
        self._uncertainty_pub = self.node.create_publisher(Float32, UNCERTAINTY_TOPIC, qos_profile=10)
        self.node.create_timer(UNCERTAINTY_PERIOD_S, self._publish_uncertainty)
        if self.scan_check:
            self._tf = Buffer()
            self._tf_listener = TransformListener(self._tf, self.node)
            self.node.create_subscription(LaserScan, "/scan", self._on_scan, qos_profile_sensor_data)
            self.node.create_timer(SCAN_CHECK_PERIOD_S, self._score_scan)
            # The agent robot and the Navigator drive on their own and ask here whether a drive really arrived.
            # The answer waits for new scans, which the timer above scores: another group, or it would block that timer.
            self.node.create_service(Trigger, ARRIVAL_SERVICE, self._on_arrival_check,
                                     callback_group=ReentrantCallbackGroup())
        self._path = ActionClient(self.node, ComputePathToPose, "/compute_path_to_pose")
        self._nav = ActionClient(self.node, NavigateToPose, "/navigate_to_pose")
        self._nomotion = self.node.create_client(Empty, "/request_nomotion_update")
        self._start_position = StartPositionClient(self.node)
        self._executor = MultiThreadedExecutor()
        self._executor.add_node(self.node)
        threading.Thread(target=self._executor.spin, daemon=True).start()

    # --- sensors --------------------------------------------------------------
    def _on_image(self, msg):
        frame = self._bridge.imgmsg_to_cv2(msg, "bgr8")
        with self._lock:
            self._frame, self._frame_time = frame, self.clock()

    def _on_pose(self, msg):
        position = msg.pose.pose.position
        with self._lock:
            self._pose = (position.x, position.y, self.clock())
        cov = msg.pose.covariance  # row-major 6x6: x, y and yaw variances on the diagonal
        self.health.observe_amcl(self.clock(), position.x, position.y, _yaw(msg.pose.pose.orientation),
                                 cov[0], cov[7], cov[35])

    def _on_odom(self, msg):
        position = msg.pose.pose.position
        self.health.observe_odom(position.x, position.y, _yaw(msg.pose.pose.orientation))

    def _on_scan(self, msg):
        with self._lock:
            self._scan = msg

    def _on_arrival_check(self, _request, response):
        fault = self.health.arrival_verdict(self.clock, time.sleep)
        response.success, response.message = not fault, fault
        return response

    def _score_scan(self):
        with self._lock:
            scan, matcher = self._scan, self._matcher
        if scan is None or matcher is None:
            return
        try:  # the lidar's own pose in the map at the time of the scan, so no mount offset is needed
            t = self._tf.lookup_transform("map", scan.header.frame_id, Time.from_msg(scan.header.stamp)).transform
        except TransformException:
            return  # not there yet: the next tick tries again, with this scan or a newer one
        with self._lock:
            if self._scan is scan:
                self._scan = None
        pose = (t.translation.x, t.translation.y, _yaw(t.rotation))
        fit = matcher.score(pose, mount=(0.0, 0.0, 0.0), ranges=scan.ranges, angle_min=scan.angle_min,
                            angle_increment=scan.angle_increment, range_min=scan.range_min, range_max=scan.range_max)
        self.health.observe_scan(self.clock(), fit)

    def _on_camera_check(self, msg):
        try:
            report = json.loads(msg.data)
        except ValueError:
            return
        with self._lock:
            self._camera_check = report

    def camera_check_report(self):
        """The start check of the camera (34-C) as the navigation launch made it, or None before it is known."""
        with self._lock:
            return self._camera_check

    def localization_report(self):
        """The health flag, for the status bar. The rules run here too, so a stall shows while the robot is idle."""
        now = self.clock()
        self.health.check(now)
        return self.health.report(now)

    def _publish_uncertainty(self):
        found = self.health.uncertainty()
        if found is not None:
            self._uncertainty_pub.publish(Float32(data=float(found[0])))

    def _publish_health(self):
        self._health_pub.publish(String(data=json.dumps(self.localization_report())))

    def _on_map(self, msg):
        matcher = MapMatcher(msg.data, width=msg.info.width, height=msg.info.height, resolution=msg.info.resolution,
                             origin_x=msg.info.origin.position.x, origin_y=msg.info.origin.position.y)
        with self._lock:
            self._matcher = matcher
            self._map = OccupancyView(
                msg.data,
                msg.info.width,
                msg.info.height,
                msg.info.resolution,
                msg.info.origin.position.x,
                msg.info.origin.position.y,
            )

    def _wait(self, future, timeout=ACTION_TIMEOUT):
        deadline = self.clock() + timeout
        while not future.done():
            if self.clock() > deadline:
                raise RejectedInput(WAYPOINT_UNREACHABLE, "Nav2 did not answer in time.")
            time.sleep(0.05)
        return future.result()

    # --- start position ---------------------------------------------------------
    def start_position(self):
        return self._start_position.report()

    def confirm_start_position(self):
        self._start_position.confirm()
        self.health.acknowledge(self.clock())  # the operator has checked where the robot is

    # --- planning checks ------------------------------------------------------
    def check_route(self, proposed):
        """Map and reachability checks before the route is shown to the operator."""
        with self._lock:
            view = self._map
        if view is None:
            raise RejectedInput(WAYPOINT_UNREACHABLE, "No map has been received yet.")
        if not self._path.server_is_ready():
            raise RejectedInput(WAYPOINT_UNREACHABLE, "Nav2 path planner is not available.")

        def reachable(previous, stop):
            goal = ComputePathToPose.Goal()
            goal.goal = _pose(stop.x, stop.y, stop.yaw)
            if previous is not None:
                goal.start = _pose(previous.x, previous.y, previous.yaw)
                goal.use_start = True
            handle = self._wait(self._path.send_goal_async(goal))
            if not handle.accepted:
                return False
            outcome = self._wait(handle.get_result_async()).result
            return outcome.error_code == 0 and len(outcome.path.poses) > 0

        return validate_route(proposed, view, self.clearance, start=None, reachable=reachable, areas=self.areas)

    # --- tools ----------------------------------------------------------------
    def plan(self, prompt):
        return self.backend.complete(None, prompt, 256)

    def _fault(self, reason):
        """A navigate refused or stopped for a localization fault: the stop is retried, not failed."""
        self.last_navigate_fault = LOCALIZATION_LOST
        self.last_navigate_note = reason
        return False

    def _wait_goal(self, handle):
        """The goal's result, or None when a localization fault appears first; the goal is then cancelled."""
        future = handle.get_result_async()
        deadline = self.clock() + ACTION_TIMEOUT
        while not future.done():
            if self.clock() > deadline:
                raise _DriveTimeout(self._cancel_timed_out(handle, future))
            if self.health.check(self.clock()):
                self._wait(handle.cancel_goal_async())
                return None
            time.sleep(0.05)
        return future.result()

    def _cancel_timed_out(self, handle, future):
        """Cancel a goal that ran out of time and wait for it to end. Returns what to tell the operator."""
        handle.cancel_goal_async()
        deadline = self.clock() + CANCEL_WAIT_SECONDS
        while not future.done():
            if self.clock() > deadline:
                return (f"the drive did not finish in {ACTION_TIMEOUT:.0f} s and Nav2 did not confirm that it "
                        "stopped: the robot may still be moving, press STOP")
            time.sleep(0.05)
        with self._lock:
            self._goal = None
        return f"the drive did not finish in {ACTION_TIMEOUT:.0f} s and was cancelled"

    def navigate(self, stop):
        self.last_navigate_fault = ""
        self.last_navigate_refusal = ""
        self.last_navigate_timeout = ""
        self.last_navigate_note = ""  # the reason of an earlier drive is not this drive's reason
        try:
            check_keepout(stop.x, stop.y, self.areas)  # before anything is sent to Nav2
        except RejectedInput as refused:
            self.last_navigate_refusal, self.last_navigate_note = refused.code, refused.message
            return False
        if not self._nav.server_is_ready():
            self.last_navigate_note = "Nav2 is not ready to take a drive request"
            return False
        fault = self.health.check(self.clock())
        if fault:  # 30-L.2: the robot does not move on a position it cannot trust
            return self._fault(fault)
        goal = NavigateToPose.Goal()
        goal.pose = _pose(stop.x, stop.y, stop.yaw)
        goal.behavior_tree = self.behavior_tree  # empty: Nav2 uses its default tree
        sent = self._nav.send_goal_async(goal)
        try:
            handle = self._wait(sent)
        except RejectedInput:
            sent.add_done_callback(_cancel_if_accepted)  # Nav2 may still accept it, with nobody waiting on the drive
            self.last_navigate_timeout = self.last_navigate_note = (
                f"Nav2 did not answer the drive request in {ACTION_TIMEOUT:.0f} s; it is cancelled if accepted later")
            return False
        if not handle.accepted:
            self.last_navigate_note = "Nav2 did not accept the drive request"
            return False
        with self._lock:
            self._goal = handle
        try:
            outcome = self._wait_goal(handle)
        except _DriveTimeout as timeout:  # an unconfirmed goal stays in _goal, so STOP can cancel it again
            self.last_navigate_timeout = self.last_navigate_note = str(timeout)
            return False
        with self._lock:
            self._goal = None
        if outcome is None:  # cancelled by the fault
            return self._fault(self.health.check(self.clock()))
        if outcome.status != GOAL_SUCCEEDED:
            fault = self.health.verdict(self.clock, time.sleep)  # a failed goal can be the localization's doing
            if fault:
                return self._fault(fault)
            self.last_navigate_note = f"Nav2 ended the drive without reaching the stop (status {outcome.status})"
            return False
        # Nav2 says the goal is reached; the robot's own pose must agree (a stop is done only when the robot is there).
        finished = self.clock()
        deadline = finished + POSE_WAIT_SECONDS
        ask_at = finished + POSE_REQUEST_SECONDS
        pose = None
        while self.clock() < deadline:
            with self._lock:
                pose = self._pose
            if pose is not None and pose[2] >= finished:
                break
            if self.clock() >= ask_at:  # the robot may have stopped before Nav2 reported: then no pose comes by itself
                self._nomotion.call_async(Empty.Request())
                ask_at = self.clock() + POSE_REQUEST_SECONDS
            time.sleep(0.05)
        if pose is None or pose[2] < finished:
            self.last_navigate_note = NO_POSE
            return False
        if not arrived((stop.x, stop.y), (pose[0], pose[1])):
            self.last_navigate_note = too_far(distance((stop.x, stop.y), (pose[0], pose[1])))
            return False
        if self.scan_check:  # everything above trusts the AMCL pose; this asks the lidar
            fault = self.health.arrival_verdict(self.clock, time.sleep)
            if fault:
                return self._fault(fault)
        return True

    def photo(self, stop):
        with self._lock:
            frame, taken = self._frame, self._frame_time
        if frame is None or self.clock() - taken > FRESH_SECONDS:
            return None
        path = unused_path(self.photo_dir, f"stop{stop.id}")  # an earlier mission's photo is kept
        cv2.imwrite(str(path), frame)
        return path

    def classify(self, stop, labels):
        with self._lock:
            frame = self._frame
        if frame is None:
            return '{"objects": []}'
        ok, jpeg = cv2.imencode(".jpg", frame)
        return self.backend.complete(jpeg.tobytes(), classification_prompt(labels), 256)

    def summarize(self, prompt):
        return self.backend.complete(None, prompt, 256)

    def go_home(self):
        stop = type("Home", (), {"x": self.home[0], "y": self.home[1], "yaw": 0.0})()
        return self.navigate(stop)

    def cancel(self):
        with self._lock:
            handle = self._goal
        if handle is not None:
            self._wait(handle.cancel_goal_async())

    def shutdown(self):
        self._executor.shutdown()
        rclpy.shutdown()
