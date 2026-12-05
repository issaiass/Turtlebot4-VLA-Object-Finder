"""The command watchdog of the base, the gateway lease, and the restart on a dead bridge (docs/watchdog_design.md)."""

import threading
import time
from pathlib import Path

import pytest
import yaml
from werkzeug.serving import make_server

from test_action_approval import wait_until
from test_agent_bridge import TOKEN, FakeRobot
from test_agent_service import ZONES, GoalPlanner, agent_world
from vlm_nav.agent_bridge import EXIT_NOT_STARTED, create_bridge, restart_needed
from vlm_nav.agent_client import AgentBridgeError, RemoteAgentExecutor
from vlm_nav.base_watchdog import CHECK_S, TIMEOUT_S, CommandWatchdog
from vlm_nav.gateway_lease import LEASE_S, RENEW_S, Lease
from vlm_nav.mission_service import LEASE_LOST, MissionService

SRC = Path(__file__).resolve().parents[2]


AHEAD = (0.2, 0.0)  # a moving command: linear, angular
SLOWER = (0.1, 0.0)
HALT = (0.0, 0.0)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


# --- layer 1: the base ---------------------------------------------------------------
def watchdog():
    clock = Clock()
    return clock, CommandWatchdog(timeout=0.5, zeros=1.0, clock=clock)


def test_a_moving_command_followed_by_silence_trips_once():
    clock, base = watchdog()
    base.command(*AHEAD)
    clock.now = 0.5
    assert base.check() == (False, None)
    clock.now = 0.6
    assert base.check() == (True, pytest.approx(expected=0.6))
    clock.now = 1.0
    assert base.check() == (True, None)  # zero is repeated, the reason is not
    clock.now = 2.0
    assert base.check() == (False, None)


@pytest.mark.parametrize("command", [(0.2, 0.0), (-0.05, 0.0), (0.0, 0.5)])
def test_commands_that_keep_coming_never_trip(command):
    clock, base = watchdog()
    for step in range(100):
        clock.now = step * 0.1
        base.command(*command)
        assert base.check() == (False, None)


def test_silence_after_a_zero_command_is_normal():
    clock, base = watchdog()
    base.command(*AHEAD)
    base.command(*HALT)
    clock.now = 100.0
    assert base.check() == (False, None)


def test_a_new_command_ends_the_zeros():
    clock, base = watchdog()
    base.command(*AHEAD)
    clock.now = 1.0
    assert base.check()[0]
    base.command(*SLOWER)
    assert base.check() == (False, None)


def test_the_limits_leave_room_for_normal_gaps():
    assert 0.197 < TIMEOUT_S <= 0.5 and CHECK_S < TIMEOUT_S  # the longest gap measured on 2026-12-05
    assert LEASE_S >= 3 * RENEW_S


def test_the_simulated_base_listens_to_the_watchdog_only():
    bridge = yaml.safe_load((SRC / "vlm_nav_sim" / "config" / "bridge.yaml").read_text(encoding="utf-8"))
    to_base = [row["ros_topic_name"] for row in bridge if row["gz_topic_name"] == "/cmd_vel"]
    assert to_base == ["/cmd_vel_base"]
    assert "executable='base_watchdog'" in (SRC / "vlm_nav_sim" / "launch" / "sim.launch.py").read_text()
    assert "scripts/base_watchdog" in (SRC / "vlm_nav" / "CMakeLists.txt").read_text()


# --- layer 2: the gateway lease ------------------------------------------------------
def lease():
    clock, expired = Clock(), []
    return clock, expired, Lease(on_expire=lambda: expired.append(clock.now), clock=clock)


def test_a_renewed_lease_does_not_expire():
    clock, expired, held = lease()
    held.start(3.0)
    for step in range(19):
        clock.now = float(step + 1)
        assert held.renew() is False
    assert held.end() is False and expired == []


def test_a_lease_that_is_not_renewed_expires_once_and_is_not_revived():
    clock, expired, held = lease()
    held.start(3.0)
    clock.now = 3.5
    assert held.renew() is True
    clock.now = 10.0
    held.check()
    assert expired == [3.5] and held.end() is True
    held.start(3.0)
    assert held.renew() is False


def test_an_idle_or_ended_lease_never_stops_the_robot():
    clock, expired, held = lease()
    clock.now = 100.0
    held.check()
    held.start(3.0)
    held.end()
    clock.now = 200.0
    held.check()
    assert expired == []


@pytest.fixture()
def served():
    robot = FakeRobot()
    app = create_bridge(robot, TOKEN)
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield robot, RemoteAgentExecutor(f"http://127.0.0.1:{server.server_port}", TOKEN, timeout=10)
    server.shutdown()


def test_the_bridge_stops_the_robot_when_the_gateway_goes_silent(served):
    robot, client = served
    client._call("POST", "/lease/start", {"seconds": 0.3})
    assert not robot.stopped
    wait_until(lambda: robot.stopped)
    assert client._call("POST", "/lease/renew", {})["expired"] is True


def test_the_client_keeps_the_lease_while_its_run_lasts(served):
    robot, client = served
    with client.hold_lease(seconds=0.6, every=0.1) as held:
        time.sleep(1.5)
        assert not robot.stopped
    time.sleep(1.0)
    assert held.lost is False and not robot.stopped  # ended: no stop afterwards


def test_a_gateway_that_stops_renewing_loses_the_lease(served):
    robot, client = served
    with client.hold_lease(seconds=0.3, every=5.0) as held:
        wait_until(lambda: robot.stopped)
    assert held.lost is True


def test_a_new_run_ends_an_old_lease(served):
    robot, client = served
    client._call("POST", "/lease/start", {"seconds": 0.3})
    client.clear_stop()
    time.sleep(0.8)
    assert not robot.stopped


@pytest.mark.parametrize("seconds", [0, -1, 61, "3", None])
def test_a_lease_needs_a_sensible_length(served, seconds):
    _robot, client = served
    with pytest.raises(AgentBridgeError, match="400"):
        client._call("POST", "/lease/start", {"seconds": seconds})


class LostWorld:
    """The mock world behind a lease that runs out during the run."""

    def __init__(self, world, lost):
        self.world_, self.lost = world, lost

    def __getattr__(self, name):
        return getattr(self.world_, name)

    def hold_lease(self):
        import contextlib
        import types

        return contextlib.nullcontext(types.SimpleNamespace(lost=self.lost))


@pytest.mark.parametrize("lost", [True, False])
def test_the_mission_log_says_when_the_lease_ran_out(tmp_path, lost):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    service.run_agent(mission.id, LostWorld(agent_world(tmp_path), lost=lost), tmp_path / "r")
    texts = [e.payload.get("text") for e in mission.log.since()]
    assert (LEASE_LOST in texts) is lost


# --- layer 3: a dead bridge ----------------------------------------------------------
@pytest.mark.parametrize("returncode, restart", [(1, True), (-9, True), (-11, True), (0, True)])
def test_a_bridge_that_served_and_ended_restarts_the_application(returncode, restart):
    assert restart_needed(returncode) is restart


def test_a_bridge_that_never_started_leaves_the_navigator_running():
    assert restart_needed(EXIT_NOT_STARTED) is False
    assert "restart_needed" in (SRC / "vlm_nav_bringup" / "launch" / "navigation.launch.py").read_text()
