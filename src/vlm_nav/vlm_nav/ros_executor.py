"""ROS-backed executor for the mission service (plan epics 1, 2, 3).

Runs inside the application container, next to the navigator. It uses:
- Nav2 `ComputePathToPose` to check each proposed stop and leg before the route is shown,
- Nav2 `NavigateToPose` to drive to each approved stop,
- the latest colour frame for photos, and the Ollama client for detection, classification,
  planning, and summaries.

Unverified until the image is built and the simulation runs (see docs/validation.md).
"""

import math
import threading
import time
from pathlib import Path

import cv2
import rclpy
from cv_bridge import CvBridge
from nav2_msgs.action import ComputePathToPose, NavigateToPose
from nav_msgs.msg import OccupancyGrid
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import Image

from vlm_nav.arrival import arrived, distance
from vlm_nav.classify import classification_prompt
from vlm_nav.perception import InferenceClient
from vlm_nav.photos import unused_path
from vlm_nav.plan import OccupancyView, validate_route
from vlm_nav.reasons import RejectedInput, WAYPOINT_UNREACHABLE
from vlm_nav.start_position_client import StartPositionClient

FRESH_SECONDS = 2.0
ACTION_TIMEOUT = 120.0
GOAL_SUCCEEDED = 4  # action_msgs/GoalStatus
POSE_WAIT_SECONDS = 2.0  # how long to wait for a pose newer than the goal result
GOAL_CANCELED = 5


def _pose(x, y, yaw, frame="map"):
    pose = PoseStamped()
    pose.header.frame_id = frame
    pose.pose.position.x, pose.pose.position.y = float(x), float(y)
    pose.pose.orientation.z, pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
    return pose


class RosExecutor:
    def __init__(self, zone_poses, inference_url, photo_dir, clearance=0.45, home=(0.0, 0.0), clock=time.monotonic):
        self.zone_poses = dict(zone_poses)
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
        self._goal = None
        self._pose = None  # (x, y, time) of the last AMCL pose
        self.last_navigate_note = ""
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
        self._path = ActionClient(self.node, ComputePathToPose, "/compute_path_to_pose")
        self._nav = ActionClient(self.node, NavigateToPose, "/navigate_to_pose")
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

    def _on_map(self, msg):
        with self._lock:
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

        return validate_route(proposed, view, self.clearance, start=None, reachable=reachable)

    # --- tools ----------------------------------------------------------------
    def plan(self, prompt):
        return self.backend.complete(None, prompt, 256)

    def navigate(self, stop):
        if not self._nav.server_is_ready():
            return False
        goal = NavigateToPose.Goal()
        goal.pose = _pose(stop.x, stop.y, stop.yaw)
        handle = self._wait(self._nav.send_goal_async(goal))
        if not handle.accepted:
            return False
        with self._lock:
            self._goal = handle
        outcome = self._wait(handle.get_result_async())
        with self._lock:
            self._goal = None
        if outcome.status != GOAL_SUCCEEDED:
            return False
        # Nav2 says the goal is reached; the robot's own pose must agree (a stop is done only when the robot is there).
        finished = self.clock()
        deadline = finished + POSE_WAIT_SECONDS
        pose = None
        while self.clock() < deadline:
            with self._lock:
                pose = self._pose
            if pose is not None and pose[2] >= finished:
                break
            time.sleep(0.05)
        if pose is None or pose[2] < finished:
            self.last_navigate_note = "no robot pose after the goal"
            return False
        gap = distance((stop.x, stop.y), (pose[0], pose[1]))
        if not arrived((stop.x, stop.y), (pose[0], pose[1])):
            self.last_navigate_note = f"Nav2 reported the goal reached, but the robot is {gap:.2f} m from the stop"
            return False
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
