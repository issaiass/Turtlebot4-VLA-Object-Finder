"""What the mission page needs from the gateway to run agent missions: goal, progress, one run at a time, and end."""
from pathlib import Path

import pytest

from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService
from vlm_nav.reasons import RejectedInput
from vlm_nav.settings import Settings

from test_agent_service import ZONES, GoalPlanner, agent_world

WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


def gateway(tmp_path, agent=True):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    app = create_app(
        service,
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        list(ZONES.items()),
        report_dir=tmp_path / "r",
        web_root=WEB,
        enforce_lan=False,
        background=False,
        agent_executor=agent_world(tmp_path) if agent else None,
    )
    client = app.test_client()
    client.post("/api/login", json={"pin": "000111"})
    return service, client


def approved(service):
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    return mission


@pytest.mark.parametrize("agent", [True, False])
def test_status_says_whether_the_agent_is_connected(tmp_path, agent):
    _, client = gateway(tmp_path, agent=agent)
    assert client.get("/api/status").get_json()["agent"] is agent


def test_the_mission_summary_carries_goal_and_found_objects(tmp_path):
    _, client = gateway(tmp_path)
    created = client.post("/api/agent/missions", json={"text": "find the red chair"}).get_json()
    assert created["kind"] == "agent" and created["targets"] == ["red chair"] and created["landmarks"] == {}
    client.post(f"/api/missions/{created['id']}/approve")
    client.post(f"/api/missions/{created['id']}/agent/run")
    done = client.get(f"/api/missions/{created['id']}").get_json()
    assert done["state"] == "done" and "red chair" in done["landmarks"] and done["executing"] is False


def test_a_second_run_is_refused_while_one_is_working(tmp_path):
    service, _ = gateway(tmp_path)
    mission = approved(service)
    service.claim_agent_run(mission.id)
    with pytest.raises(RejectedInput):
        service.claim_agent_run(mission.id)


def test_stop_during_a_run_leaves_the_mission_paused_without_an_error(tmp_path):
    service, _ = gateway(tmp_path)
    mission = approved(service)
    world = agent_world(tmp_path)
    decide = world.decide

    def stop_then_decide(prompt):
        service.stop(mission.id)
        world.request_stop()
        return decide(prompt)

    world.decide = stop_then_decide
    service.run_agent(mission.id, world, tmp_path / "r")
    assert mission.state is State.PAUSED and not service.executing
    assert mission.log.since()[-1].type == "agent.idle"
    assert not [e for e in service.journal.read(mission.id) if e["decision"] == "rejected"]


def test_a_resumed_mission_keeps_what_it_found(tmp_path):
    service, _ = gateway(tmp_path)
    mission = approved(service)
    mission.landmarks = {"red chair": {"label": "red chair", "x": 3.0, "y": 0.0, "photo": "", "sha256": ""}}
    report = service.run_agent(mission.id, agent_world(tmp_path), tmp_path / "r")
    assert report.status == "done" and report.landmarks["red chair"]["x"] == pytest.approx(expected=3.0)


def test_ending_a_paused_mission_lets_the_next_one_be_approved(tmp_path):
    service, client = gateway(tmp_path)
    first = approved(service)
    assert client.post(f"/api/missions/{first.id}/cancel").status_code == 409  # still running
    service.stop(first.id)
    assert client.post(f"/api/missions/{first.id}/cancel").get_json()["state"] == "cancelled"
    assert approved(service).state is State.RUNNING


def test_the_goal_card_shows_the_limits_and_zones_before_approval(tmp_path):
    """28-G.3 on the goal card: the operator sees what the agent may do before approving the goal."""
    from types import SimpleNamespace

    agent = agent_world(tmp_path)
    agent.envelope = lambda: SimpleNamespace(
        zones=("home dock", "central crossing"), max_steps=40, max_seconds=2400.0, search_seconds=180.0
    )
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    app = create_app(
        service,
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        list(ZONES.items()),
        report_dir=tmp_path / "r",
        web_root=WEB,
        enforce_lan=False,
        background=False,
        agent_executor=agent,
    )
    client = app.test_client()
    client.post("/api/login", json={"pin": "000111"})
    created = client.post("/api/agent/missions", json={"text": "find the red chair"}).get_json()
    assert created["state"] == "approving"
    assert created["goal_limits"] == {
        "max_steps": 40, "max_minutes": 40.0, "search_minutes": 3.0, "zones": ["home dock", "central crossing"],
    }
    script = (WEB / "static" / "mission.js").read_text()
    assert "goal-limits" in script and "per search" in script
    assert 'id="goal-limits"' in (WEB / "templates" / "mission.html").read_text()
