"""AMCL publishes only when the robot moves, so the arrival check asks it for a pose. ROS imports are stubbed."""
import importlib
import sys
import threading
from types import SimpleNamespace
from unittest import mock

import pytest

from vlm_nav.mission import Stop

importlib.import_module("vlm_nav.scan_match")  # loads numpy before the module mock below, which would unload it again

ROS_MODULES = [
    "cv2", "rclpy", "rclpy.action", "rclpy.executors", "rclpy.node", "rclpy.qos", "rclpy.time", "cv_bridge",
    "nav2_msgs", "nav2_msgs.action", "nav_msgs", "nav_msgs.msg", "geometry_msgs", "geometry_msgs.msg", "sensor_msgs",
    "sensor_msgs.msg", "std_msgs", "std_msgs.msg", "std_srvs", "std_srvs.srv", "tf2_ros",
    "vlm_nav.start_position_client",
]
STOP = Stop(id=1, x=1.0, y=0.0, reason="t")


@pytest.fixture
def robot(monkeypatch):
    """An executor whose Nav2 goal has just succeeded. `amcl` says what AMCL does, in simulated time."""
    with mock.patch.dict(sys.modules, {name: mock.MagicMock() for name in ROS_MODULES}):
        if "vlm_nav.ros_executor" in sys.modules:
            del sys.modules["vlm_nav.ros_executor"]
        module = importlib.import_module("vlm_nav.ros_executor")
        now = [100.0]
        amcl = SimpleNamespace(answers_with=None, publishes_by_itself=None, requests=0)
        built = object.__new__(module.RosExecutor)

        def publish(xy):
            built._pose = (xy[0], xy[1], now[0])

        def sleep(seconds):
            now[0] += seconds
            if amcl.publishes_by_itself is not None:
                publish(amcl.publishes_by_itself)

        def requested(_request):
            amcl.requests += 1
            if amcl.answers_with is not None:
                publish(amcl.answers_with)

        monkeypatch.setattr(module, "time", SimpleNamespace(sleep=sleep))
        built.clock = lambda: now[0]
        built.areas = None
        built.behavior_tree = ""
        built.scan_check = False
        built._lock = threading.Lock()
        built._goal = None
        built._pose = (1.0, 0.0, 90.0)  # at the stop, but from 10 s before the goal ended
        built._nav = mock.MagicMock()
        built._nomotion = mock.MagicMock()
        built._nomotion.call_async.side_effect = requested
        built.health = mock.MagicMock()
        built.health.check.return_value = ""
        built._wait = lambda _future: SimpleNamespace(accepted=True)
        built._wait_goal = lambda _handle: SimpleNamespace(status=module.GOAL_SUCCEEDED)
        built.last_navigate_note = ""
        yield built, amcl


def test_a_robot_that_stopped_before_nav2_reported_is_asked_for_and_has_arrived(robot):
    executor, amcl = robot
    amcl.answers_with = (1.1, 0.0)
    assert executor.navigate(STOP) is True
    assert amcl.requests == 1


def test_a_pose_that_comes_by_itself_needs_no_request(robot):
    executor, amcl = robot
    amcl.publishes_by_itself = (1.1, 0.0)
    assert executor.navigate(STOP) is True
    assert amcl.requests == 0


def test_an_amcl_that_never_answers_still_fails_the_stop_even_with_an_old_pose_at_the_stop(robot):
    executor, amcl = robot
    assert executor.navigate(STOP) is False
    assert executor.last_navigate_note == "no robot pose after the goal"
    assert amcl.requests >= 2  # it asked again before giving up


def test_the_pose_that_was_asked_for_is_still_checked_against_the_stop(robot):
    executor, amcl = robot
    amcl.answers_with = (3.0, 0.0)
    assert executor.navigate(STOP) is False
    assert "2.00 m from the stop" in executor.last_navigate_note
