"""A drive that does not finish in time is cancelled and the mission pauses. No ROS: its imports are stubbed."""
import importlib
import sys
import threading
from types import SimpleNamespace
from unittest import mock

import pytest

from vlm_nav.gateway import _run_safely
from vlm_nav.mission import State, Stop
from vlm_nav.mission_service import MissionService

ROS_MODULES = [
    "cv2", "rclpy", "rclpy.action", "rclpy.callback_groups", "rclpy.executors", "rclpy.node", "rclpy.qos", "cv_bridge",
    "nav2_msgs", "nav2_msgs.action", "nav_msgs", "nav_msgs.msg", "geometry_msgs", "geometry_msgs.msg", "sensor_msgs",
    "sensor_msgs.msg", "std_msgs", "std_msgs.msg", "std_srvs", "std_srvs.srv", "vlm_nav.start_position_client",
    "rclpy.time", "tf2_ros",
]


class Future:
    def __init__(self, result=None, done=False):
        self._result, self._done, self.callbacks = result, done, []

    def done(self):
        return self._done

    def result(self):
        return self._result

    def add_done_callback(self, callback):
        self.callbacks.append(callback)
        if self._done:
            callback(self)

    def finish(self, result):
        self._result, self._done = result, True
        for callback in self.callbacks:
            callback(self)


class Handle:
    """A goal that runs until it is cancelled. With `obeys=False`, not even a cancel ends it."""

    accepted = True

    def __init__(self, obeys=True):
        self.obeys, self.cancels, self.outcome = obeys, 0, Future()

    def get_result_async(self):
        return self.outcome

    def cancel_goal_async(self):
        self.cancels += 1
        if self.obeys:
            self.outcome.finish(SimpleNamespace(status=5))
        return Future(done=True)


@pytest.fixture
def module():
    with mock.patch.dict(sys.modules, {name: mock.MagicMock() for name in ROS_MODULES}):
        if "vlm_nav.ros_executor" in sys.modules:
            del sys.modules["vlm_nav.ros_executor"]
        yield importlib.import_module("vlm_nav.ros_executor")


@pytest.fixture
def executor(module, monkeypatch):
    now = [0.0]

    def sleep(_seconds):
        now[0] += 5.0  # simulated time: the timeouts pass without waiting for them

    monkeypatch.setattr(module, "time", SimpleNamespace(sleep=sleep))
    built = object.__new__(module.RosExecutor)
    built.clock = lambda: now[0]
    built.areas = None
    built.behavior_tree = ""
    built.home = (0.0, 0.0)
    built._lock = threading.Lock()
    built._goal = None
    built._pose = None
    built._nav = mock.MagicMock()
    built.health = mock.MagicMock()
    built.health.check.return_value = ""
    built.health.verdict.return_value = ""
    built.last_navigate_note = built.last_navigate_fault = built.last_navigate_refusal = ""
    built.localization_report = lambda: None
    return built


def accepts(executor, handle):
    executor._nav.send_goal_async.return_value = Future(handle, done=True)
    return handle


def running_mission(tmp_path, executor, stops):
    service = MissionService(tmp_path, executor)
    mission = service.create("check the crossing")
    mission.move(State.PLANNING)
    mission.move(State.APPROVING)
    mission.stops = stops
    service.approve(mission.id)
    return service, mission


def test_a_drive_that_times_out_is_cancelled(executor):
    handle = accepts(executor, Handle())
    assert executor.navigate(Stop(id=1, x=1.0, y=0.0, reason="t")) is False
    assert handle.cancels == 1
    assert "did not finish" in executor.last_navigate_timeout
    assert executor._goal is None


def test_an_unconfirmed_cancel_says_so_and_stop_can_try_again(executor):
    handle = accepts(executor, Handle(obeys=False))
    assert executor.navigate(Stop(id=1, x=1.0, y=0.0, reason="t")) is False
    assert "may still be moving" in executor.last_navigate_timeout
    assert executor._goal is handle
    executor.cancel()
    assert handle.cancels == 2


def test_a_goal_accepted_after_we_gave_up_is_cancelled(executor):
    sent = Future()
    executor._nav.send_goal_async.return_value = sent
    assert executor.navigate(Stop(id=1, x=1.0, y=0.0, reason="t")) is False
    assert "did not answer" in executor.last_navigate_timeout
    late = Handle()
    sent.finish(late)
    assert late.cancels == 1


def test_the_next_drive_does_not_inherit_the_timeout(executor):
    accepts(executor, Handle())
    executor.navigate(Stop(id=1, x=1.0, y=0.0, reason="t"))
    executor._nav.server_is_ready.return_value = False
    executor.navigate(Stop(id=2, x=1.0, y=0.0, reason="t"))
    assert executor.last_navigate_timeout == ""


def test_the_mission_pauses_and_the_stop_can_be_retried(executor, tmp_path):
    accepts(executor, Handle())
    service, mission = running_mission(tmp_path, executor, [Stop(id=1, x=1.0, y=0.0, reason="t")])
    _run_safely(service, mission.id, tmp_path)
    assert mission.state is State.PAUSED
    assert mission.stops[0].status == "pending"


def test_a_drive_home_that_times_out_pauses_instead_of_reporting(executor, tmp_path):
    handle = accepts(executor, Handle(obeys=False))
    service, mission = running_mission(tmp_path, executor, [])
    _run_safely(service, mission.id, tmp_path)
    assert handle.cancels == 1
    assert mission.state is State.PAUSED
