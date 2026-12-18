"""Robot executor for the dynamic agent (epic 6): the loop's actions on the real robot in simulation.

Runs inside the application container, where ROS, Nav2, and the camera are available. It provides
the methods AgentLoop calls (see mock_world.WorldExecutor for the same interface):
- decide: one model answer per step, from the Ollama client;
- look: detect the target in the latest colour frame, back-project it with the aligned depth, and
  transform it into the map frame with TF;
- navigate / rotate: Nav2 NavigateToPose and Spin actions, cancellable with request_stop;
- search_step: the next frontier viewpoint on /map (greedy or random);
- pose: the robot's pose in the map frame.
Unverified until it runs in the simulation (see docs/validation.md).
"""

import argparse
import math
import os
import random
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np
import rclpy
import yaml
from cv_bridge import CvBridge
from geometry_msgs.msg import PointStamped, PoseStamped, Twist
from nav2_msgs.action import NavigateToPose, Spin
from nav_msgs.msg import Odometry, OccupancyGrid
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image, LaserScan
from std_msgs.msg import String
from std_srvs.srv import Trigger
from tf2_geometry_msgs import do_transform_point
from tf2_ros import Buffer, TransformListener

from vlm_nav import detection_marks, retention
from vlm_nav.arrival import ARRIVAL_SERVICE, verdict as arrival_verdict
from vlm_nav.areas import read_areas
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.agent_goal import query_text
from vlm_nav.envelope import EnvelopeError, load_checked
from vlm_nav.escape import (
    FORWARD,
    LOW_START_M,
    LOW_STOP_M,
    NO_RETURN_M,
    REVERSE,
    arc_minima,
    escape_direction,
    lethal_points,
    lidar_progress,
    low_obstacle_clearance,
    should_back_out,
    side_closing,
    wheels_slipping,
)
from vlm_nav import camera_check
from vlm_nav import depth_tools
from vlm_nav.objects3d import ObjectMap, box_size_m
from vlm_nav.explore import search_viewpoint
from vlm_nav.goal_stop import hold_goal
from vlm_nav.manual_drive import ManualDrive
from vlm_nav.photos import file_stem, last_photo_number, write_diagnostic, write_photo_record
from vlm_nav.model_device import read_gpu_share
from vlm_nav.perception import (
    approach_toward_box,
    names_the_object,
    ObjectNotFound,
    PerceptionError,
    TURN,
    CLOSER,
    FARTHER,
    SIDE,
    CloserLooks,
    better_view,
    InferenceClient,
    REFUSED_PREFIX,
    SensorReason,
    UnusableDetection,
    project_box,
    require_complete_box,
    second_view_points,
    side_view_points,
    step_back_points,
    turn_to_heading,
    turn_toward_box,
    worth_a_closer_look,
)

SENSOR_MAX_AGE_S = 2.0  # a camera frame older than this (on this node's clock) is not used
CLOSER_LOOK_M = 1.5  # a partly hidden sighting: move this far toward it, then look again
BETTER_VIEWS_IN_A_ROW = 3  # for one candidate: for example two closer looks and then a side view
TURNS_PER_MISSION = 10  # turns to centre a candidate, one per robot position
APPROACHES_PER_MISSION = 5  # closer looks at a candidate, one per robot position
SIDE_VIEWS_PER_MISSION = 4  # looks at a candidate from an angle, one per candidate position
STEP_BACKS_PER_MISSION = 4  # looks at a candidate from farther away, one per candidate position
KEEP_AWAY_M = 1.0  # a closer look stops at least this far from the candidate
DEPTH_APPROACH_M = 4.0  # a sighting beyond the depth range: move this far toward it, then look again
NO_TARGET_FRAMES_PER_MISSION = 200  # diagnostic frames kept per mission: a long search must not fill the cap
from vlm_nav.plan import OccupancyView
from vlm_nav.view_drive import ViewDrivePermit
from vlm_nav.search_limit import SearchDeadline
from vlm_nav.start_position_client import StartPositionClient

GOAL_SUCCEEDED = 4
# action_msgs/GoalStatus values -> outcome names used by navigate (escape.should_back_out)
GOAL_OUTCOMES = {4: "succeeded", 5: "canceled", 6: "aborted"}
ARRIVAL_ANSWER_S = 10.0  # the gateway waits for new scans (about 4 s at most) before it answers
MAP_FRAME = "map"
BASE_FRAME = "base_link"  # the navigator's base_frame parameter


def load_zones(path):
    data = yaml.safe_load(open(path, encoding="utf-8"))
    return {name: (float(v["x"]), float(v["y"])) for name, v in data["zones"].items()}


class RobotExecutor(Node):
    confirm_sightings = True  # noisy real sightings need a second agreeing one (agent_loop._confirms)

    def __init__(
        self, zones, inference_url, seed=0, search_clearance=0.45, photo_dir="/ws/agent_photos", envelope=None,
        areas=None,
    ):
        super().__init__("agent_executor")
        self._envelope = envelope
        self._areas = areas  # areas.Areas: no drive to a point inside a keep-out area (plan 30-Z)
        self.photo_dir = Path(photo_dir)
        self.photo_dir.mkdir(parents=True, exist_ok=True)
        days = int(os.environ.get("RETENTION_DAYS", "30") or 0)
        retention.start_daily([(self.photo_dir, retention.ROBOT_FOLDERS)], days=days)
        self._photo_count = last_photo_number(self.photo_dir)  # never overwrite the photo of an earlier run
        self.object_map = ObjectMap(self.photo_dir / "objects3d.jsonl")  # plan 10.2: detections as 3D map objects
        self.zones = dict(zones)
        self.world = type("World", (), {"zones": self.zones})()
        self.inference_url = inference_url
        self.backend = InferenceClient(inference_url, timeout=120.0, box_convention="normalized")
        self.rng = random.Random(seed)
        self.clearance = search_clearance
        self.bridge = CvBridge()
        self._lock = threading.Lock()
        self._color = None
        self._depth = None
        self._info = None
        self._color_at = None  # node-clock arrival times: staleness is measured on this node's clock
        self._depth_at = None
        self.last_reasons = []  # reason codes of sensor failures during the last scan
        self._closer_look = False  # True during the one closer look after a partly hidden sighting
        self._closer_count = 0  # closer looks so far (each one is written to the diagnostics folder)
        self._depth_invalid_count = 0  # depth-invalid sightings so far (their frames go to the diagnostics folder)
        self._turns = CloserLooks(limit=TURNS_PER_MISSION)  # turns for a better look at a candidate
        self._approaches = CloserLooks(limit=APPROACHES_PER_MISSION)  # drives for a better look
        self._sides = CloserLooks(limit=SIDE_VIEWS_PER_MISSION)  # views of a candidate from an angle
        self._step_backs = CloserLooks(limit=STEP_BACKS_PER_MISSION)  # views of a candidate from farther away
        self._view_depth = 0  # better views of the current candidate so far
        self._no_target_count = 0  # looks that found no usable target (frames go to the diagnostics folder, capped)
        self._no_target_budget = NO_TARGET_FRAMES_PER_MISSION
        self._map = None
        self._stop = False
        self._search_limit = SearchDeadline()  # limits the motion of the running search action
        self._view_permit = ViewDrivePermit()  # asked before a drive for a better view, with per-action approval
        self._backouts = 0  # back-outs used in the current mission (escape.MAX_BACKOUTS)
        self._goal = None
        self._pushing = False  # True while the back-out drives
        self.tf = Buffer(cache_time=Duration(seconds=60))
        TransformListener(self.tf, self)
        self.create_subscription(Image, "/camera/color/image_raw", self._on_color, qos_profile_sensor_data)
        self.create_subscription(Image, "/camera/aligned_depth/image_raw", self._on_depth, qos_profile_sensor_data)
        self.create_subscription(CameraInfo, "/camera/color/camera_info", self._on_info, qos_profile_sensor_data)
        self.create_subscription(
            OccupancyGrid,
            "/map",
            self._on_map,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self._nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")
        self._start_position = StartPositionClient(self)
        # Lidar and velocity, used only to back out of a spot where the planner cannot start (see back_out).
        self._scan_min = 9.0
        self._scan_rear_min = 0.0  # blocked until a scan has been placed in the robot frame
        self._scan_front_min = 0.0
        self._scan_side_min = 0.0
        self._lidar_yaw = None
        self._scan = None  # the latest scan, kept once the lidar yaw is known
        self.create_subscription(LaserScan, "/scan", self._on_scan, qos_profile_sensor_data)
        self._low_points = None  # obstacles below the lidar, from the depth layer; None until it publishes
        self.create_subscription(
            OccupancyGrid,
            "/global_costmap/depth_layer",
            self._on_depth_layer,
            QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        self._cmd_pub = self.create_publisher(Twist, "/cmd_vel", qos_profile=10)
        self.manual = ManualDrive()  # the operator's takeover with its deadman (plan task 32-D)
        self._manual_was_active = False
        self.create_timer(timer_period_sec=0.1, callback=self._manual_tick)
        self._mark_pub = self.create_publisher(String, detection_marks.TOPIC, qos_profile=10)
        self._odom_xy = None
        self.create_subscription(Odometry, "/odom", self._on_odom, qos_profile=10)
        self._spin = ActionClient(self, Spin, "/spin")
        self._arrival = self.create_client(Trigger, ARRIVAL_SERVICE)  # served by the gateway: does the lidar agree?
        self.last_navigate_note = ""  # why the last drive did not arrive, for the mission's event log
        self._executor = MultiThreadedExecutor()
        self._executor.add_node(self)
        threading.Thread(target=self._executor.spin, daemon=True).start()

    # --- sensors ---------------------------------------------------------------
    def _on_color(self, msg):
        with self._lock:
            self._color = msg
            self._color_at = self.get_clock().now()

    def _on_depth(self, msg):
        with self._lock:
            self._depth = msg
            self._depth_at = self.get_clock().now()

    def _on_info(self, msg):
        with self._lock:
            self._info = msg

    def _on_map(self, msg):
        with self._lock:
            self._map = msg

    def _wait_for(self, future, timeout=120.0):
        deadline = time.monotonic() + timeout
        while not future.done():
            if time.monotonic() > deadline:
                raise TimeoutError("ROS action did not answer in time")
            time.sleep(0.05)
        return future.result()

    # --- loop interface ----------------------------------------------------------
    def wait_ready(self, timeout=30.0):
        """Block until Nav2 actions and the map are discovered. Discovery takes seconds after start."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._lock:
                have_map = self._map is not None
            if self._nav.server_is_ready() and self._spin.server_is_ready() and have_map:
                return True
            time.sleep(0.3)
        raise TimeoutError("Nav2 actions or the map were not available")

    def start_position_trusted(self):
        """False after an application restart away from the start pose, until the operator confirms."""
        return self._start_position.report()["trusted"]

    def decide(self, prompt):
        return self.backend.complete(None, prompt, 256)

    def model_stats(self):
        return self.backend.stats()

    def gpu_share(self):
        """Share of the loaded model held on the GPU (0 to 1), or None when no model is loaded."""
        return read_gpu_share(self.inference_url)

    def stop_requested(self):
        return self._stop

    # --- manual takeover (plan task 32-D) ----------------------------------------------
    def _manual_tick(self):
        """While the operator drives: publish the capped velocity, or zero without a fresh heartbeat. Nothing is
        published when no takeover is active (and once more, zero, when one has just ended), so Nav2 is not fought."""
        active = self.manual.active
        if not active and not self._manual_was_active:
            return
        front = min(self._scan_front_min, self._low_clearance(FORWARD))
        rear = min(self._scan_rear_min, self._low_clearance(REVERSE))
        linear, angular = self.manual.command(front_min=front, rear_min=rear)
        cmd = Twist()
        cmd.linear.x, cmd.angular.z = float(linear), float(angular)
        self._cmd_pub.publish(cmd)
        self._manual_was_active = self.manual.active

    def manual_start(self):
        """The operator takes over. Refused while a drive, a turn or a back-out is still running."""
        with self._lock:
            handle = self._goal
        if handle is not None or self._pushing:
            raise RuntimeError("The robot is still moving; stop it first.")
        self.manual.start()
        return self.manual.state()

    def manual_drive(self, linear, angular):
        self.manual.beat(linear, angular)

    def manual_end(self, reason="operator"):
        was = self.manual.end(reason)
        self._cmd_pub.publish(Twist())  # zero now, without waiting for the next tick
        return was

    def manual_state(self):
        return self.manual.state()

    def request_stop(self):
        """Stop the robot. True when a drive, a turn, or a back-out was running."""
        if self.manual.end("stop"):
            self._cmd_pub.publish(Twist())
        self._stop = True
        self._view_permit.cancel()  # a drive waiting for permission is refused
        with self._lock:
            handle = self._goal
        moving = handle is not None or self._pushing
        if handle is not None:
            self._wait_for(handle.cancel_goal_async(), timeout=10.0)
        return moving

    def envelope(self):
        """The operating envelope. Without one this robot gives the agent loop nothing to run with."""
        if self._envelope is None:
            raise EnvelopeError("this robot executor was started without an operating envelope")
        return self._envelope

    def require_view_approval(self, required):
        """With per-action approval, every drive added to a look waits for the operator. `clear_stop` ends this."""
        self._view_permit.require(required)

    def pending_view_drive(self):
        return self._view_permit.pending()

    def answer_view_drive(self, request_id, allowed):
        self._view_permit.answer(request_id, allowed)

    def _drive_for_a_view(self, target, why):
        """A drive the robot adds to a look to see better. False when it is not allowed or fails."""
        return self._view_permit.drive(
            f"better view during a look, {why}: drive to ({target[0]:.1f}, {target[1]:.1f})",
            stopped=lambda: self._stop,
            stop=self.request_stop,
            navigate=lambda: self.navigate(target),
        )

    def start_search(self, seconds):
        self._search_limit.start(seconds)

    def end_search(self):
        return self._search_limit.end()

    def _motion_timeout(self, longest=120.0):
        """Seconds to wait for a drive or a turn: no longer than the running search has left."""
        return self._search_limit.remaining() if self._search_limit.remaining() < longest else longest

    def clear_stop(self):
        self._stop = False
        self._view_permit.require(False)  # a run that needs approval asks for it again
        self._search_limit.end()  # a limit left by an earlier mission must not cut this one short
        self._backouts = 0  # a new mission starts with its back-out allowance
        self._no_target_budget = NO_TARGET_FRAMES_PER_MISSION  # and its own allowance of diagnostic frames
        self._turns = CloserLooks(limit=TURNS_PER_MISSION)  # and of better looks
        self._approaches = CloserLooks(limit=APPROACHES_PER_MISSION)
        self._sides = CloserLooks(limit=SIDE_VIEWS_PER_MISSION)
        self._step_backs = CloserLooks(limit=STEP_BACKS_PER_MISSION)
        try:
            self._mark_pub.publish(String(data=detection_marks.clear_json()))  # the dashboard starts empty
        except Exception:  # noqa: BLE001 - the dashboard must never stop a mission from starting
            pass

    def _pose_or_none(self):
        try:
            t = self.tf.lookup_transform(MAP_FRAME, BASE_FRAME, Time(), timeout=Duration(seconds=1)).transform
            return (t.translation.x, t.translation.y)
        except Exception:
            return None

    @property
    def pose(self):
        return self._pose_or_none() or (0.0, 0.0)

    def _ask_lidar(self):
        """Why the lidar does not match the map where the robot is, or ''. Asks the gateway, which scores every scan."""
        if not self._arrival.service_is_ready():
            return ""  # the gateway runs without the lidar check (VLM_SCAN_CHECK=0), or is not up
        try:
            answer = self._wait_for(self._arrival.call_async(Trigger.Request()), timeout=ARRIVAL_ANSWER_S)
        except TimeoutError:
            return "the lidar check did not answer, so the arrival cannot be confirmed"
        return "" if answer.success else answer.message

    def _arrived(self, target):
        """Nav2 says the drive succeeded. True when the robot's own pose and the lidar agree.

        A lidar that disagrees means the robot is not where it believes: it stops the mission, because a lost robot
        must not drive on to the next viewpoint. A drive that merely ends short of the target is an ordinary failure."""
        lost = []

        def ask_lidar():
            reason = self._ask_lidar()
            if reason:
                lost.append(reason)
            return reason

        reason = arrival_verdict(target, self._pose_or_none(), ask_lidar=ask_lidar)
        if not reason:
            return True
        self.last_navigate_note = reason
        self.get_logger().warning(f"navigate: not arrived at ({target[0]:.2f}, {target[1]:.2f}): {reason}")
        if lost:
            self.request_stop()
        return False

    def _save_no_target(self, label, bgr, kind, message):
        """Keep the frame of a look that found no usable target (diagnostics only; capped; never raises)."""
        try:
            self._no_target_count += 1
            if self._no_target_budget <= 0:
                return
            self._no_target_budget -= 1
            stem = f"no_target_{self._no_target_count:03d}"
            folder = self.photo_dir / "diagnostics"
            folder.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(folder / f"{stem}_color.png"), bgr)
            write_diagnostic(
                folder,
                stem,
                {
                    "label": label,
                    "kind": kind,
                    "message": message,
                    "pose": [round(float(v), 3) for v in self.pose],
                    "yaw_deg": round(math.degrees(self._yaw()), 1),
                },
            )
        except Exception:  # noqa: BLE001 - a diagnostic must never change the look
            return

    def _save_depth_invalid(self, label, box, bgr, depth_m, message):
        """Keep the frame and depth of a sighting refused for depth (diagnostics only; never raises)."""
        try:
            self._depth_invalid_count += 1
            stem = f"depth_invalid_{self._depth_invalid_count:03d}"
            folder = self.photo_dir / "diagnostics"
            folder.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(folder / f"{stem}_color.png"), bgr)
            np.save(folder / f"{stem}_depth.npy", depth_m)
            x1, y1, x2, y2 = [int(round(v)) for v in box]
            roi = depth_m[max(0, y1) : max(0, y2), max(0, x1) : max(0, x2)]
            valid = int(np.count_nonzero(np.isfinite(roi) & (roi > 0.15) & (roi < 8.0)))
            write_diagnostic(
                folder,
                stem,
                {
                    "label": label,
                    "box": [x1, y1, x2, y2],
                    "valid_pixels": valid,
                    "box_pixels": int(roi.size),
                    "message": message,
                    "pose": [round(float(v), 3) for v in self.pose],
                    "yaw_deg": round(math.degrees(self._yaw()), 1),
                },
            )
        except Exception:  # noqa: BLE001 - a diagnostic must never change the look
            return

    def heading_deg(self):
        """Robot heading in the map frame, in degrees from -180 to 180."""
        return round(math.degrees(self._yaw()), 1)

    def _yaw(self):
        """Robot heading in the map frame (0 when the transform is not available)."""
        try:
            q = self.tf.lookup_transform(MAP_FRAME, BASE_FRAME, Time(), timeout=Duration(seconds=1)).transform.rotation
            return 2.0 * math.atan2(q.z, q.w)
        except Exception:  # noqa: BLE001 - a missing heading only changes the direction of the closer look
            return 0.0

    def view(self):
        # The map is latched, but discovery of map_server can take a few seconds after the node starts.
        deadline = time.monotonic() + 20.0
        while True:
            with self._lock:
                msg = self._map
            if msg is not None or time.monotonic() > deadline:
                break
            time.sleep(0.2)
        if msg is None:
            raise PerceptionError("No map has been received yet.")
        return OccupancyView(
            msg.data,
            msg.info.width,
            msg.info.height,
            msg.info.resolution,
            msg.info.origin.position.x,
            msg.info.origin.position.y,
        )

    def zone(self, name):
        return self.zones.get(name)

    def _on_scan(self, msg):
        vals = [v for v in msg.ranges if math.isfinite(v) and v > 0.05]
        self._scan_min = min(vals) if vals else 9.0
        if self._lidar_yaw is None:
            try:
                mount = self.tf.lookup_transform(BASE_FRAME, msg.header.frame_id, Time()).transform.rotation
            except Exception:  # noqa: BLE001 - without the mount angle the arcs stay blocked and nothing moves
                return
            self._lidar_yaw = 2.0 * math.atan2(mount.z, mount.w)
            self.get_logger().info(f"lidar yaw on the robot: {math.degrees(self._lidar_yaw):.0f} degrees")
        self._scan_rear_min, self._scan_front_min, self._scan_side_min = arc_minima(
            ranges=msg.ranges, angle_min=msg.angle_min, angle_increment=msg.angle_increment, mount_yaw=self._lidar_yaw
        )
        self._scan = msg  # the latest whole scan: the back-out compares two of them

    def _on_odom(self, msg):
        self._odom_xy = (msg.pose.pose.position.x, msg.pose.pose.position.y)

    def _on_depth_layer(self, msg):
        origin = msg.info.origin.position
        self._low_points = lethal_points(
            data=msg.data, width=msg.info.width, height=msg.info.height, resolution=msg.info.resolution,
            origin_x=origin.x, origin_y=origin.y,
        )

    def _low_clearance(self, direction):
        """Free travel before a low obstacle in `direction`. NO_RETURN_M without depth layer data (the layer is
        off) or without the robot's pose: the back-out then relies on the lidar alone, as it did before."""
        points = self._low_points
        if points is None:
            return NO_RETURN_M
        try:
            t = self.tf.lookup_transform(MAP_FRAME, BASE_FRAME, Time(), timeout=Duration(seconds=1)).transform
        except Exception:  # noqa: BLE001 - without a pose the marks cannot be placed around the robot
            self.get_logger().warning("back_out: no robot pose; low obstacles are not checked")
            return NO_RETURN_M
        yaw = 2.0 * math.atan2(t.rotation.z, t.rotation.w)
        return low_obstacle_clearance(
            points=points, xy=(t.translation.x, t.translation.y), yaw=yaw, direction=direction
        )

    def back_out(self, distance=1.0, speed=0.05, limit_s=30.0, stop_range=0.2):
        """Leave a spot the planner cannot start from, on /cmd_vel, straight along the clearer side.

        Reverses when the rear is clear; drives forward when only the front is clear (plan section 17).
        Stops after `distance` metres, after `limit_s` seconds, as soon as the chosen side sees a return
        within `stop_range` metres, before it reaches a low obstacle the depth layer has marked, when the robot
        moves into something beside it, or when the wheels turn and
        the lidar sees no movement (something below the lidar holds the robot); then the other side is tried
        once. Returns the distance moved (0.0 when neither side is clear, no odometry, or the wheels only slipped).
        """
        if self._envelope is not None:
            speed = speed if speed < self._envelope.back_out_mps else self._envelope.back_out_mps
        if self._odom_xy is None:
            self.get_logger().info("back_out: no odometry yet; not moving")
            return 0.0
        rear_low, front_low = self._low_clearance(REVERSE), self._low_clearance(FORWARD)
        direction = escape_direction(
            rear_min=self._scan_rear_min, front_min=self._scan_front_min, stop_range=stop_range,
            rear_low=rear_low, front_low=front_low,
        )
        if direction is None:
            self.get_logger().info(
                f"back_out: both sides blocked (rear {self._scan_rear_min:.2f} m, "
                f"front {self._scan_front_min:.2f} m; free before a low obstacle: rear {rear_low:.2f} m, "
                f"front {front_low:.2f} m); not moving"
            )
            return 0.0
        moved, slipped = self._drive_straight(
            direction=direction, distance=distance, speed=speed, limit_s=limit_s, stop_range=stop_range
        )
        if not slipped:
            return moved
        other = -direction
        if self._stop or (self._scan_rear_min if other == REVERSE else self._scan_front_min) < stop_range:
            return 0.0
        if self._low_clearance(other) < LOW_START_M:
            return 0.0
        moved, slipped = self._drive_straight(
            direction=other, distance=distance, speed=speed, limit_s=limit_s, stop_range=stop_range
        )
        return 0.0 if slipped else moved

    def _drive_straight(self, direction, distance, speed, limit_s, stop_range):
        """One straight push of the back-out. Returns (metres by odometry, True when the wheels only slipped)."""
        side = "rear" if direction == REVERSE else "front"
        start, first = self._odom_xy, self._scan
        beside = self._scan_side_min
        moved, slipped, t0 = 0.0, False, time.monotonic()
        try:
            self._pushing = True
            reason = "distance reached"
            while time.monotonic() - t0 < limit_s and moved < distance:
                if self._stop:
                    reason = "stop request"
                    break
                if self._search_limit.expired():
                    reason = "search time limit"
                    break
                clearance = self._scan_rear_min if direction == REVERSE else self._scan_front_min
                if clearance < stop_range:
                    reason = f"{side} return at {clearance:.2f} m"
                    break
                low = self._low_clearance(direction)
                if low < LOW_STOP_M:
                    reason = f"low obstacle at {side}, {low:.2f} m of free travel left"
                    break
                if side_closing(start_min=beside, now_min=self._scan_side_min):
                    reason = f"closing on a side return at {self._scan_side_min:.2f} m"
                    break
                latest = self._scan
                if first is not None and latest is not None:
                    progress = lidar_progress(
                        start_ranges=first.ranges, now_ranges=latest.ranges, angle_min=latest.angle_min,
                        angle_increment=latest.angle_increment, mount_yaw=self._lidar_yaw, direction=direction,
                    )
                    if wheels_slipping(odom_moved=moved, progress=progress):
                        slipped = True
                        reason = f"wheel slip: the lidar shows {progress:.2f} m"
                        break
                cmd = Twist()
                cmd.linear.x = direction * speed
                self._cmd_pub.publish(cmd)
                time.sleep(0.1)
                now = self._odom_xy or start
                moved = math.hypot(now[0] - start[0], now[1] - start[1])
            if reason == "distance reached" and moved < distance:
                reason = "time limit"
            self.get_logger().info(f"back_out: {side} side, moved {moved:.2f} m by odometry, stopped by {reason}")
        finally:
            self._pushing = False
            for _ in range(10):
                self._cmd_pub.publish(Twist())
                time.sleep(0.05)
        return moved, slipped

    def navigate(self, target):
        """Drive to (x, y). Returns False on any failure, including a timeout: never raises to the caller.

        Backs out once only for a stuck start (escape.should_back_out): a rejected or aborted drive during
        which the robot did not move. A canceled drive (operator stop, or another Nav2 client's goal) never
        backs out.
        """
        if self._envelope is not None and not self._envelope.inside(float(target[0]), float(target[1])):
            self.get_logger().warning(f"navigate: ({target[0]:.2f}, {target[1]:.2f}) is outside the envelope; refused")
            return False
        keepout = None if self._areas is None else self._areas.keepout_at(float(target[0]), float(target[1]))
        if keepout is not None:
            where = f"({target[0]:.2f}, {target[1]:.2f})"
            self.get_logger().warning(f"navigate: {where} is in the keep-out area {keepout!r}; refused")
            return False
        self.last_navigate_note = ""
        start = self._odom_xy
        outcome = self._navigate_once(target)
        if outcome == "succeeded":
            return self._arrived(target)
        now = self._odom_xy
        moved = math.hypot(now[0] - start[0], now[1] - start[1]) if start and now else float("inf")
        if self._stop or not should_back_out(outcome, moved, self._backouts):
            self.get_logger().info(
                f"navigate: {outcome}, moved {moved:.2f} m, back-outs used {self._backouts}; no back-out"
            )
            return False
        self._backouts += 1
        self.get_logger().info(f"navigate: {outcome} without moving ({moved:.2f} m); backing out")
        if self.back_out() <= 0.0:
            return False
        time.sleep(3.0)  # let the costmap clear the spot the robot has just left
        return self._navigate_once(target) == "succeeded" and self._arrived(target)

    def _navigate_once(self, target):
        """One Nav2 drive. Returns its outcome name.

        One of: succeeded, rejected, aborted, canceled, timeout, stopped, not_ready.
        """
        if self._stop:
            return "stopped"
        if self._search_limit.expired():
            return "timeout"
        x, y = float(target[0]), float(target[1])
        goal = NavigateToPose.Goal()
        goal.pose = self._pose(x, y, 0.0)
        if not self._nav.server_is_ready():
            return "not_ready"
        handle = None
        try:
            handle = self._wait_for(self._nav.send_goal_async(goal), timeout=30.0)
            if not handle.accepted:
                return "rejected"
            hold_goal(self, handle)
            outcome = self._wait_for(handle.get_result_async(), timeout=self._motion_timeout())
            return GOAL_OUTCOMES.get(outcome.status, "aborted")
        except TimeoutError:
            if handle is not None:
                try:
                    self._wait_for(handle.cancel_goal_async(), timeout=10.0)
                except TimeoutError:
                    pass
            return "timeout"
        finally:
            with self._lock:
                self._goal = None

    def rotate(self, degrees):
        if self._stop or self._search_limit.expired() or not self._spin.server_is_ready():
            return False
        goal = Spin.Goal()
        goal.target_yaw = math.radians(degrees)
        handle = self._wait_for(self._spin.send_goal_async(goal))
        if not handle.accepted:
            return False
        try:
            hold_goal(self, handle)
            outcome = self._wait_for(handle.get_result_async(), timeout=self._motion_timeout())
        except TimeoutError:
            self._wait_for(handle.cancel_goal_async(), timeout=10.0)
            if self._search_limit.expired():
                return False
            raise
        finally:
            with self._lock:
                self._goal = None
        return outcome.status == GOAL_SUCCEEDED

    def search_step(self, strategy, visited):
        # Frontiers closer than 1.5 m are not targets: a move there covers no new ground (exploration test, epic 5.3).
        view, pose = self.view(), self.pose
        target = search_viewpoint(
            view, pose, list(visited), strategy, self.rng, clearance=self.clearance, min_distance=1.5
        )
        if target is None:  # seen right after a restart with the whole warehouse unvisited: record what it saw
            self.get_logger().warning(
                f"search_step found no viewpoint: pose ({pose[0]:.2f}, {pose[1]:.2f}), map {view.grid.shape} "
                f"at {view.resolution:.3f} m, {len(visited)} visited"
            )
        return target

    def second_view(self, spot, avoid=()):
        """A drivable place from which to see the sighting at `spot` again, away from here. None when none is free."""
        view = self.view()
        for point in second_view_points(robot_xy=self.pose, spot=spot, avoid=avoid):
            if view.drivable(point[0], point[1], self.clearance):
                self.get_logger().info(
                    f"second view of ({spot[0]:.2f}, {spot[1]:.2f}) from ({point[0]:.2f}, {point[1]:.2f})"
                )
                return point
        self.get_logger().info(f"no free place for a second view of ({spot[0]:.2f}, {spot[1]:.2f})")
        return None

    def face(self, spot):
        """Turn toward the map position `spot`, so that the next view has it in the middle."""
        x, y = self.pose
        return self._face(math.atan2(float(spot[1]) - y, float(spot[0]) - x))

    def look(self, label, attributes):
        """Detect `label` in the latest frame; return map positions. Empty list when it is not seen."""
        with self._lock:
            color, depth, info = self._color, self._depth, self._info
            arrived = {"colour": self._color_at, "depth": self._depth_at}
        if color is None or depth is None or info is None:
            return []
        now = self.get_clock().now()
        for kind, received in arrived.items():
            age = (now - received).nanoseconds / 1e9
            if age > SENSOR_MAX_AGE_S:
                raise SensorReason("IMAGE_STALE", f"The camera {kind} frame is {age:.1f} s old.")
        allowed, code, message = camera_check.depth_allowed()  # 34-C: no sighting is placed from an unchecked camera
        if not allowed:
            raise SensorReason(code, message)
        bgr = self.bridge.imgmsg_to_cv2(color, "bgr8")
        box = None
        try:
            box, _ = self.backend.detect(bgr, f"the {query_text(label, attributes)}")
            # A box cut off at the left or right is a partly visible object: not used. Top and bottom may be cut:
            # a tall object seen from close up is still located by its width and the depth in view.
            require_complete_box(box, bgr.shape[1], bgr.shape[0], sides_only=True)
            # Identity check on a crop, as in the navigator: a detection must be confirmed before it is used.
            identity = self.backend.confirm(bgr, box, f"the {query_text(label, attributes)}")
        except (ObjectNotFound, UnusableDetection) as exc:
            self._save_no_target(label, bgr, type(exc).__name__, str(exc))
            if box is not None:
                status = detection_marks.REJECTED if isinstance(exc, ObjectNotFound) else detection_marks.UNUSABLE
                spot = self._rough_position(box, depth, info)
                score, _ = self._mark(label, status, str(exc), box, bgr, position=spot)
                refused = status == detection_marks.REJECTED
                return self._better_look(label, attributes, box, bgr.shape[1], info, spot, score, refused, str(exc))
            return []
        depth_m = self.bridge.imgmsg_to_cv2(depth, desired_encoding="passthrough")
        if depth.encoding == "16UC1":
            depth_m = depth_m.astype(np.float32) / 1000.0
        k = info.k
        try:
            xyz = project_box(box, depth_m, (k[0], k[4], k[2], k[5]))
        except PerceptionError as exc:
            self._mark(label, detection_marks.UNUSABLE, str(exc), box, bgr)
            if "Insufficient valid depth" in str(exc):
                # Seen, but no usable depth (for example beyond the depth range): reported, not stored.
                self._save_depth_invalid(label, box, bgr, depth_m, str(exc))
                if not self._closer_look:
                    # Seen beyond the depth range: move toward it once, then look again (one attempt only).
                    target = self._approach(box=box, k=k, step=DEPTH_APPROACH_M)
                    self._closer_look = True
                    try:
                        why = f"the {label} is beyond the depth range"
                        if target is not None and self._drive_for_a_view(target, why):
                            return self.look(label, attributes)
                    finally:
                        self._closer_look = False
                raise SensorReason("DEPTH_INVALID", str(exc)) from exc
            if "partly hidden" in str(exc):
                if self._closer_look:
                    return []  # still partly hidden from the closer place: not stored from this heading
                # One closer look: move toward the sighting, then look again (the object may be clear from there).
                target = self._approach(box=box, k=k, step=CLOSER_LOOK_M)
                if target is None:
                    return []
                self._closer_look = True
                before = self.pose
                self._closer_count += 1
                stem = f"closer_{self._closer_count:03d}"
                frame_dir = self.photo_dir / "diagnostics"
                frame_dir.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(frame_dir / f"{stem}_color.png"), bgr)
                np.save(frame_dir / f"{stem}_depth.npy", depth_m)
                record = {
                    "closer_look": self._closer_count,
                    "label": label,
                    "box": [int(round(v)) for v in box],
                    "identity_answer": identity,
                    "pose_before": [round(float(v), 3) for v in before],
                    "target": [round(float(v), 3) for v in target[:2]],
                    "partly_hidden": str(exc),
                }
                try:
                    if not self._drive_for_a_view(target, f"the {label} is partly hidden"):
                        record["result"] = "navigation failed or not allowed; no sighting"
                        write_diagnostic(self.photo_dir / "diagnostics", f"closer_{self._closer_count:03d}", record)
                        return []
                    after = self.look(label, attributes)
                    record["pose_after"] = [round(float(v), 3) for v in self.pose]
                    record["result"] = f"{len(after)} sighting(s) after the closer look"
                    write_diagnostic(self.photo_dir / "diagnostics", f"closer_{self._closer_count:03d}", record)
                    return after
                finally:
                    self._closer_look = False
            raise
        point = PointStamped()
        point.header = depth.header
        point.point.x, point.point.y, point.point.z = map(float, xyz)
        optical = self.tf.lookup_transform(
            MAP_FRAME, depth.header.frame_id, Time.from_msg(depth.header.stamp), timeout=Duration(seconds=1)
        )
        mapped = do_transform_point(point, optical)
        spot = (mapped.point.x, mapped.point.y)
        score, similarity = self._mark(label, detection_marks.CONFIRMED, identity or "", box, bgr, position=spot)
        photo = self._save_photo(bgr, box, label, identity=identity, score=score, similarity=similarity)
        width_m, height_m = box_size_m(box, float(xyz[2]), k[0], k[4])
        try:
            self.object_map.add(label, mapped.point.x, mapped.point.y, mapped.point.z, width_m, height_m,
                                range_m=float(xyz[2]), photo=photo)
        except OSError as error:  # the 3D map is a record; a full disk must not lose the sighting
            self.get_logger().warning(f"the 3D object was not kept: {error}")
        return [
            {"label": label, "x": mapped.point.x, "y": mapped.point.y, "z": mapped.point.z, "width_m": width_m,
             "height_m": height_m, "attributes": list(attributes), "photo": photo}
        ]

    def objects(self, label=None):
        """The 3D objects seen so far, as dictionaries (plan 10.2)."""
        return [asdict(item) for item in self.object_map.objects(label)]

    # --- depth as tools (plan 10.4): read-only, the robot does not move ------------------------------------------
    def _fresh_depth(self):
        """The latest depth image in metres with its camera info and frame; SensorReason when it cannot be used."""
        with self._lock:
            depth, info, arrived = self._depth, self._info, self._depth_at
        if depth is None or info is None:
            raise SensorReason("CAMERA_DATA_MISSING", "No depth image or camera info has arrived yet.")
        age = (self.get_clock().now() - arrived).nanoseconds / 1e9
        if age > SENSOR_MAX_AGE_S:
            raise SensorReason("IMAGE_STALE", f"The camera depth frame is {age:.1f} s old.")
        metres = self.bridge.imgmsg_to_cv2(depth, desired_encoding="passthrough")
        if depth.encoding == "16UC1":
            metres = metres.astype(np.float32) / 1000.0
        return metres, info, depth.header.frame_id

    def measure_distance(self):
        """Metres to the nearest thing straight ahead, or None when there is no valid depth there."""
        metres, _, _ = self._fresh_depth()
        return depth_tools.distance_ahead(metres)

    def check_clearance(self, meters):
        """(clear, nearest_m) for the strip `meters` ahead, as wide as the robot; (None, None) when not visible."""
        metres, info, frame = self._fresh_depth()
        k = info.k
        t = self.tf.lookup_transform(BASE_FRAME, frame, Time(), timeout=Duration(seconds=1)).transform
        matrix = camera_check.transform_matrix(
            [t.translation.x, t.translation.y, t.translation.z],
            [t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w],
        )
        return depth_tools.clearance_ahead(metres, (k[0], k[4], k[2], k[5]), matrix, length_m=float(meters))

    def query_3d_map(self, label):
        """The 3D objects with this label, nearest to the robot first, each with its distance and bearing."""
        return depth_tools.nearest_objects(self.objects(label), self.pose, label=label)

    def _better_look(self, label, attributes, box, width, info, spot, score, refused, reason):
        """Turn or drive for a better view of a likely candidate that was not used. Returns the new sightings."""
        if self._stop or self._view_depth >= BETTER_VIEWS_IN_A_ROW:
            return []
        distance = None if spot is None else math.dist(self.pose, spot)
        action = better_view(
            refused=refused, box=box, width=width, score=score, distance=distance, low=detection_marks.SCORE_LOW,
            high=detection_marks.SCORE_HIGH, colour_match=worth_a_closer_look(f"the {label}", reason),
        )
        k = info.k
        if action == TURN and self._turns.allow(self.pose):
            degrees = turn_toward_box(box=box, width=width, fx=k[0], cx=k[2])
            self.get_logger().info(f"better look at {label} (score {score}): turning {degrees:.0f} degrees")
            if not self.rotate(degrees):
                return []
            try:
                return self._look_deeper(label, attributes)
            finally:
                self.rotate(-degrees)  # the scan keeps its headings
        if action == CLOSER:
            step = CLOSER_LOOK_M if distance is None else min(CLOSER_LOOK_M, distance - KEEP_AWAY_M)
            if step <= 0.2:
                return []
            target = self._approach(box=box, k=k, step=step)
            if target is None or not self._approaches.allow(self.pose):
                return []
            self.get_logger().info(f"better look at {label} (score {score}): moving {step:.1f} m closer")
            why = f"closer to a possible {label}"
            if not (self._drive_for_a_view(target, why) and self._face(target[2])):
                return []
            return self._look_deeper(label, attributes)
        if action == SIDE and spot is not None:
            return self._side_look(label, attributes, spot, score, box=box)
        if action == FARTHER and spot is not None:
            return self._step_back_look(label, attributes, spot, score)
        return []

    def _approach(self, box, k, step):
        """A drivable place toward the boxed sighting: `step` metres on, or part of it. None when no part is free."""
        view = self.view()
        for share in (1.0, 2.0 / 3.0, 1.0 / 3.0):
            target = approach_toward_box(
                robot_xy=self.pose, robot_yaw=self._yaw(), box=box, fx=k[0], cx=k[2], step=step * share
            )
            if view.drivable(target[0], target[1], self.clearance):
                return target
        self.get_logger().info(f"closer look skipped: no free place within {step:.1f} m toward the sighting")
        return None

    def _step_back_look(self, label, attributes, spot, score):
        """Drive to a free place farther from the candidate, so more of it fits in the view, and look again."""
        view = self.view()
        free = [
            point for point in step_back_points(robot_xy=self.pose, spot=spot)
            if view.drivable(point[0], point[1], self.clearance)
        ]
        if not free or not self._step_backs.allow(spot):
            return []
        target = free[0]
        self.get_logger().info(
            f"better look at {label} (score {score}): stepping back to ({target[0]:.2f}, {target[1]:.2f})"
        )
        if not (self._drive_for_a_view(target, f"back from a possible {label}") and self._face(target[2])):
            return []
        return self._look_deeper(label, attributes)

    def _side_look(self, label, attributes, spot, score, box=None):
        """Drive to a free place at an angle to the candidate, face it and look again. When the depth shows a nearer
        surface covering one side of the box, the place on the other side comes first (plan 10.4, depth_tools)."""
        view = self.view()
        free = [
            point for point in side_view_points(robot_xy=self.pose, spot=spot)
            if view.clearance(point[0], point[1], self.clearance) >= self.clearance
        ]
        if box is not None:
            try:
                metres, _, _ = self._fresh_depth()
                side = depth_tools.occluder_side(box, metres)
            except (SensorReason, PerceptionError):
                side = 0
            if side:
                self.get_logger().info(f"a nearer surface covers the {'left' if side < 0 else 'right'} of the box")
            free = depth_tools.far_side_first(free, self.pose, spot, side)
        if not free or not self._sides.allow(spot):
            return []
        target = free[0]
        self.get_logger().info(
            f"better look at {label} (score {score}): looking from the side at ({target[0]:.2f}, {target[1]:.2f})"
        )
        if not (self._drive_for_a_view(target, f"beside a possible {label}") and self._face(target[2])):
            return []
        return self._look_deeper(label, attributes)

    def _face(self, heading):
        """Turn to `heading` (radians, map frame): a Nav2 goal from navigate() always ends facing along x."""
        degrees = turn_to_heading(yaw=self._yaw(), heading=heading)
        return abs(degrees) < 5.0 or self.rotate(degrees)

    def _look_deeper(self, label, attributes):
        time.sleep(1.0)  # a frame taken after the motion
        self._view_depth += 1
        try:
            return self.look(label, attributes)
        finally:
            self._view_depth -= 1

    def _mark(self, label, status, reason, box, bgr, position=None):
        """Show a candidate box on the dashboard; return its class score and similarity (or None). Never raises."""
        score = similarity = None
        try:
            score = self.backend.class_probability(bgr, box, label)
            text_of = detection_marks.described(status, reason, REFUSED_PREFIX)
            similarity = None if text_of is None else self.backend.similarity(label, text_of)
            text = detection_marks.mark_json(label=label, status=status, reason=reason, box=box, bgr=bgr,
                                             position=position, score=score, similarity=similarity)
            self._mark_pub.publish(String(data=text))
        except Exception:  # noqa: BLE001 - a mark must never stop the look
            pass
        return score, similarity

    def _rough_position(self, box, depth, info):
        """Map position of a refused candidate, for its mark; None when depth or TF cannot give one."""
        try:
            depth_m = self.bridge.imgmsg_to_cv2(depth, desired_encoding="passthrough")
            if depth.encoding == "16UC1":
                depth_m = depth_m.astype(np.float32) / 1000.0
            k = info.k
            point = PointStamped()
            point.header = depth.header
            xyz = project_box(box, depth_m, (k[0], k[4], k[2], k[5]))
            point.point.x, point.point.y, point.point.z = map(float, xyz)
            transform = self.tf.lookup_transform(
                MAP_FRAME, depth.header.frame_id, Time.from_msg(depth.header.stamp), timeout=Duration(seconds=0.2)
            )
            mapped = do_transform_point(point, transform)
            return (mapped.point.x, mapped.point.y)
        except Exception:  # noqa: BLE001 - a mark without a position is still shown on the frame
            return None

    def _save_photo(self, bgr, box, label, identity=None, score=None, similarity=None):
        """Save the annotated photo, plus the clean frame and a record (box, identity answer, pose) for diagnosis."""
        self._photo_count += 1
        path = self.photo_dir / f"{file_stem(label)}_{self._photo_count:04d}.png"
        try:
            pose = [round(float(v), 3) for v in self.pose]
        except Exception:  # noqa: BLE001 - the record is diagnostic; a missing pose must not stop the sighting
            pose = None
        named = None if identity is None else names_the_object(label, identity)
        write_photo_record(path, bgr, box, label, identity, pose, score=score, similarity=similarity,
                           identity_named=named)
        return str(path)

    def scan(self, queries, headings=8):
        """Look for every (label, attributes) query at each heading, turning 45 degrees between looks.

        Eight headings: an object at the edge of one view (about 27 degrees off the spawn
        heading) is central in another.
        """
        found = {query: [] for query in queries}
        self.last_reasons = []
        for index in range(headings):
            if self._stop or self._search_limit.expired():
                break  # what the earlier headings saw is returned
            if index:
                self.rotate(360.0 / headings)
            for query in queries:
                label, attributes = query
                try:
                    found[query].extend(self.look(label, list(attributes)))
                except SensorReason as reason:
                    # One bad view does not cancel the other headings; the reason is kept for the journal.
                    self.last_reasons.append(reason.code)
        return found

    def _pose(self, x, y, yaw):
        pose = PoseStamped()
        pose.header.frame_id = MAP_FRAME
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.pose.position.x, pose.pose.position.y = x, y
        pose.pose.orientation.z, pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return pose

    def shutdown(self):
        self._executor.shutdown()


def run_trials(executor, instruction, required, truth, trials, home, max_steps):
    """Repeat the mission from home; record status, steps, and position error against the known truth."""
    import json
    import math as _m

    results = []
    for trial in range(trials):
        executor.clear_stop()
        if not executor.navigate(home):
            print("TRIAL_ABORT", trial + 1, "could not return home; the robot position is unknown", flush=True)
            results.append({"trial": trial + 1, "status": "aborted", "reason": "return home failed"})
            break
        time.sleep(2)
        loop = AgentLoop(executor, required, max_steps=max_steps, clock=time.monotonic)
        started = time.monotonic()
        report = loop.run(instruction)
        error = None
        for name, (tx, ty) in truth.items():
            if name in report.landmarks:
                lm = report.landmarks[name]
                error = round(_m.hypot(lm["x"] - tx, lm["y"] - ty), 3)
        results.append(
            {
                "trial": trial + 1,
                "status": report.status,
                "steps": report.steps,
                "seconds": round(time.monotonic() - started, 1),
                "position_error_m": error,
                "landmarks": report.landmarks,
                "log": report.log,
            }
        )
        print("TRIAL", json.dumps(results[-1]), flush=True)
        if report.status != "done":
            print("TRIAL_STOP", trial + 1, report.status, report.reason, flush=True)
            break
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zones", required=True, help="zones.yaml of the bringup package")
    parser.add_argument("--envelope", required=True, help="envelope.yaml of the bringup package")
    parser.add_argument("--nav2", help="the Nav2 parameter file, checked against the envelope speeds")
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--instruction", required=True)
    parser.add_argument("--require", nargs="+", required=True, help="object names that must be found")
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--trials", type=int, default=0, help="repeat the mission this many times from home")
    parser.add_argument("--truth", nargs=3, metavar=("NAME", "X", "Y"), help="known object position for the error")
    args = parser.parse_args(argv)
    zones = load_zones(args.zones)
    envelope = load_checked(args.envelope, zones, nav2_path=args.nav2)
    rclpy.init()
    executor = RobotExecutor(zones, args.url, seed=args.seed, envelope=envelope, areas=read_areas(args.zones))
    try:
        executor.wait_ready()
        if args.trials:
            home = executor.zone("home dock")
            truth = {args.truth[0]: (float(args.truth[1]), float(args.truth[2]))}
            results = run_trials(executor, args.instruction, args.require, truth, args.trials, home, args.max_steps)
            done = sum(r["status"] == "done" for r in results)
            print("SUMMARY done", done, "of", len(results))
            return 0 if done == len(results) else 2
        loop = AgentLoop(executor, args.require, max_steps=args.max_steps, clock=time.monotonic)
        report = loop.run(args.instruction)
        print("STATUS", report.status, "STEPS", report.steps, "REASON", report.reason)
        print("LANDMARKS", report.landmarks)
        for entry in report.log:
            print("LOG", entry)
        return 0 if report.status == "done" else 2
    finally:
        executor.shutdown()
        rclpy.shutdown()


if __name__ == "__main__":
    sys.exit(main())
