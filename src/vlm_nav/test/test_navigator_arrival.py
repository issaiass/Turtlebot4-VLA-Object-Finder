"""The Navigator confirms an arrival: Nav2's word, the robot's own pose and the lidar. ROS imports are stubbed.

What must hold: a robot whose lidar disagrees with the map ends the request, and is NOT treated as a viewpoint that
could not be reached (the search skips those and drives on to the next one).
"""
import importlib
import sys
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

from vlm_nav.arrival import NO_POSE

importlib.import_module("vlm_nav.perception")  # real: loaded before the stubs, which must not replace it

ROS_MODULES = [
    "message_filters", "rclpy", "action_msgs", "action_msgs.msg", "cv_bridge", "geometry_msgs", "geometry_msgs.msg",
    "lifecycle_msgs", "lifecycle_msgs.srv", "nav2_msgs", "nav2_msgs.action", "nav_msgs", "nav_msgs.msg",
    "rclpy.action", "rclpy.callback_groups", "rclpy.duration", "rclpy.clock", "rclpy.executors", "rclpy.qos",
    "rclpy.time", "sensor_msgs", "sensor_msgs.msg", "tf2_geometry_msgs", "std_msgs", "std_msgs.msg", "std_srvs",
    "std_srvs.srv", "tf2_ros", "vlm_nav_msgs", "vlm_nav_msgs.action", "vlm_nav_msgs.srv",
    "vlm_nav.start_position_client",
]


def forget(name):
    if name in sys.modules:
        del sys.modules[name]


@pytest.fixture
def module():
    stubs = {name: mock.MagicMock() for name in ROS_MODULES}
    stubs["rclpy.node"] = SimpleNamespace(Node=type("Node", (), {}))  # the Navigator subclasses it
    stubs["vlm_nav.start_position_client"] = SimpleNamespace(CONFIRM_SERVICE="/confirm")
    with mock.patch.dict(sys.modules, stubs):
        forget("vlm_nav.navigator")
        loaded = importlib.import_module("vlm_nav.navigator")
        yield loaded
        forget("vlm_nav.navigator")


def navigator(module, *, at=(2.0, 1.0), lidar="", ready=True, answers=True):
    """A Navigator that is at `at` in the map, and whose gateway answers `lidar` ('' means the scans agree)."""
    built = object.__new__(module.Navigator)
    asked = []

    def robot_xy():
        if at is None:
            raise RuntimeError("no transform")
        return np.array(at), 0.0

    def wait(_future, _seconds):
        asked.append(True)
        if not answers:
            raise TimeoutError("no answer")
        return SimpleNamespace(success=not lidar, message=lidar)

    built.robot_xy = robot_xy
    built.wait = wait
    built.arrival = mock.MagicMock()
    built.arrival.service_is_ready.return_value = ready
    built.asked = asked
    return built


def test_a_robot_at_the_goal_with_a_matching_lidar_has_arrived(module):
    built = navigator(module)
    built.confirm_arrival(gx=2.0, gy=1.0)
    assert built.asked


def test_a_lidar_that_disagrees_ends_the_request_and_is_not_a_skippable_viewpoint(module):
    built = navigator(module, lidar="the lidar does not match the map at the robot's position")
    with pytest.raises(module.ArrivalRefused) as refused:
        built.confirm_arrival(gx=2.0, gy=1.0)
    assert "does not match the map" in str(refused.value)
    # The search loop skips a viewpoint only on a PerceptionError: this must go past it, to the request's abort.
    assert not issubclass(module.ArrivalRefused, module.PerceptionError)


def test_a_drive_that_ends_short_of_the_goal_is_an_ordinary_failure_and_asks_nothing(module):
    built = navigator(module, at=(3.1, 1.0))
    with pytest.raises(module.PerceptionError) as short:
        built.confirm_arrival(gx=2.0, gy=1.0)
    assert "1.10 m from the stop" in str(short.value)
    assert not built.asked


def test_no_pose_is_not_an_arrival(module):
    built = navigator(module, at=None)
    with pytest.raises(module.PerceptionError) as missing:
        built.confirm_arrival(gx=2.0, gy=1.0)
    assert str(missing.value) == NO_POSE


def test_a_gateway_that_does_not_answer_is_not_a_confirmed_arrival(module):
    built = navigator(module, answers=False)
    with pytest.raises(module.ArrivalRefused) as silent:
        built.confirm_arrival(gx=2.0, gy=1.0)
    assert "did not answer" in str(silent.value)


def test_without_the_gateway_check_the_drive_is_judged_by_its_pose_alone(module):
    built = navigator(module, ready=False, lidar="would disagree")
    built.confirm_arrival(gx=2.0, gy=1.0)
    assert not built.asked
