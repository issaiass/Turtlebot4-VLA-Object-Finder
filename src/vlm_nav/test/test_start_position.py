"""The start position check after an application restart (docs/watchdog_design.md)."""

import json
import math
from pathlib import Path

import pytest

from test_action_approval import gateway
from test_agent_bridge import TOKEN, FakeRobot
from vlm_nav.agent_bridge import MOTION_PATHS, create_bridge
from vlm_nav.reasons import POSITION_UNCONFIRMED
from vlm_nav.start_position import CHECK, StartPosition, parse_report

SRC = Path(__file__).resolve().parents[2]
HOME = (0.0, 0.0, 0.0)  # odometry at the start pose
AWAY = (-1.8, -0.6, 0.1)


def observed(pose, required=True):
    position = StartPosition(required=required)
    position.observe(*pose)
    return position


@pytest.mark.parametrize("pose", [HOME, (0.2, 0.1, -0.2), (0.0, 0.0, 2 * math.pi)])
def test_a_start_at_the_start_pose_is_trusted(pose):
    assert observed(pose).trusted


@pytest.mark.parametrize("pose", [AWAY, (0.31, 0.0, 0.0), (0.0, 0.0, 0.31), (0.0, 0.0, -3.0)])
def test_a_start_away_from_it_is_not(pose):
    position = observed(pose)
    assert not position.trusted and "unconfirmed" in position.reason()


def test_only_the_first_odometry_counts():
    position = observed(AWAY)
    position.observe(*HOME)
    assert not position.trusted
    position = observed(HOME)
    position.observe(*AWAY)  # driving later changes nothing
    assert position.trusted and position.reason() == ""


def test_without_odometry_nothing_is_trusted_or_confirmed():
    position = StartPosition(required=True)
    assert not position.trusted and position.confirm() is False and not position.trusted


def test_the_operator_can_confirm():
    position = observed(AWAY)
    assert position.confirm() is True and position.trusted
    assert position.report()["confirmed"] and position.report()["moved_m"] == pytest.approx(expected=1.9)


def test_a_robot_without_an_assumed_start_pose_is_always_trusted():
    assert StartPosition(required=False).trusted and observed(AWAY, required=False).trusted


def test_the_report_is_read_from_the_readiness_reply():
    report = observed(AWAY).report()
    assert parse_report(json.dumps({"ready": False, CHECK: report})) == report


@pytest.mark.parametrize("reply", ["", "{}", '{"start_position": {"trusted": "yes"}}', '{"start_position": null}'])
def test_an_unreadable_reply_is_an_error_not_trust(reply):
    with pytest.raises(OSError):
        parse_report(reply)


# --- robot side: the agent bridge ------------------------------------------------------
class Placed(FakeRobot):
    trusted = False
    broken = False

    def start_position_trusted(self):
        if self.broken:
            raise OSError("the navigator is not available")
        return self.trusted


MOTIONS = {
    "/navigate": {"x": 1.0, "y": 0.0}, "/rotate": {"degrees": 90.0}, "/face": {"x": 1.0, "y": 0.0},
    "/look": {"label": "red chair"}, "/scan": {"queries": []}, "/search_step": {"strategy": "greedy"},
}


def post(robot, path, body):
    client = create_bridge(robot, TOKEN).test_client()
    return client.post(path, json=body, headers={"X-Agent-Token": TOKEN})


def test_every_motion_call_is_covered():
    assert set(MOTIONS) == MOTION_PATHS


@pytest.mark.parametrize("path", sorted(MOTIONS))
@pytest.mark.parametrize("broken", [False, True])
def test_the_bridge_refuses_motion_while_the_position_is_untrusted(path, broken):
    robot = Placed()
    robot.broken = broken
    reply = post(robot, path, MOTIONS[path])
    assert reply.status_code == 409 and reply.get_json()["code"] == POSITION_UNCONFIRMED


def test_stop_and_a_trusted_robot_are_not_refused():
    robot = Placed()
    assert post(robot, "/stop", {}).status_code == 200
    robot.trusted = True
    assert post(robot, "/navigate", MOTIONS["/navigate"]).status_code == 200


# --- the gateway -----------------------------------------------------------------------
def with_position(service, position):
    """Give the service's executor the start position of `position`, as the ROS executor has it."""

    def confirm():
        if not position.confirm():
            raise OSError("no odometry yet")

    service.executor.start_position = position.report
    service.executor.confirm_start_position = confirm


def approved(client, path="/api/agent/missions"):
    mission = client.post(path, json={"text": "find the red chair"}).get_json()
    client.post(f"/api/missions/{mission['id']}/approve")
    return mission["id"]


def test_an_agent_run_is_refused_until_the_operator_confirms(tmp_path):
    service, _, client = gateway(tmp_path)
    with_position(service, observed(AWAY))
    mission_id = approved(client)
    reply = client.post(f"/api/missions/{mission_id}/agent/run")
    assert reply.status_code == 409 and reply.get_json()["error"]["code"] == POSITION_UNCONFIRMED
    assert not service.executing and service.get(mission_id).state.value == "running"
    assert client.get("/api/position").get_json()["trusted"] is False
    for body in ({}, {"confirmed": "yes"}):
        assert client.post("/api/position/confirm", json=body).status_code == 400
    assert client.get("/api/position").get_json()["trusted"] is False
    assert client.post("/api/position/confirm", json={"confirmed": True}).get_json()["trusted"] is True
    assert client.post(f"/api/missions/{mission_id}/agent/run").status_code == 202


def test_a_route_run_is_refused_too(tmp_path):
    service, _, client = gateway(tmp_path)
    with_position(service, observed(AWAY))
    mission = service.create("check the loading bay")
    mission.move(mission.state.__class__.PLANNING)
    mission.move(mission.state.__class__.APPROVING)
    service.approve(mission.id)
    reply = client.post(f"/api/missions/{mission.id}/run")
    assert reply.status_code == 409 and reply.get_json()["error"]["code"] == POSITION_UNCONFIRMED


def test_an_unreadable_position_refuses_the_run(tmp_path):
    service, _, client = gateway(tmp_path)

    def unreadable():
        raise OSError("the navigator is not available")

    service.executor.start_position = unreadable
    reply = client.post(f"/api/missions/{approved(client)}/agent/run")
    assert reply.status_code == 409 and "cannot be read" in reply.get_json()["error"]["message"]


def test_a_robot_without_the_check_runs_as_before(tmp_path):
    _, _, client = gateway(tmp_path)
    assert client.get("/api/position").get_json() == {"supported": False, "trusted": True}
    assert client.post("/api/position/confirm", json={"confirmed": True}).status_code == 409


# --- the simulation launch -------------------------------------------------------------
def test_only_the_simulation_application_turns_the_check_on():
    launch = SRC / "vlm_nav_bringup" / "launch"
    assert "'check_start_position': 'true'" in (launch / "navigation.launch.py").read_text(encoding="utf-8")
    assert "'check_start_position', default_value='false'" in (launch / "app.launch.py").read_text(encoding="utf-8")


def test_the_simulation_spawns_where_localization_starts():
    """The check compares odometry with zero, so the spawn pose and the assumed pose must be the same."""
    simulation = (SRC / "vlm_nav_sim" / "launch" / "sim.launch.py").read_text(encoding="utf-8")
    from vlm_nav.pose_source import INITIAL_POSE, localization_settings

    # The launch file takes the start pose from pose_source (plan 37-F), for AMCL in both modes and for the EKF.
    for choice in ("amcl", "ekf"):
        amcl = localization_settings(choice)["amcl"]
        assert (amcl["initial_pose.x"], amcl["initial_pose.y"]) == (-3.0, -1.0) == INITIAL_POSE[:2]
    assert "pose_source['amcl']" in (SRC / "vlm_nav_bringup" / "launch" / "navigation.launch.py").read_text(
        encoding="utf-8")
    assert "'-x', '-3.0', '-y', '-1.0'" in simulation
