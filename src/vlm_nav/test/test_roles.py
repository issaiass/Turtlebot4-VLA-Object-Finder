"""Plan 27-R: operator and reviewer roles, a role check on every changing route, and the audit record."""
import re
from pathlib import Path

import pytest

from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
OPERATOR_PIN = "482913"
REVIEWER_PIN = "770011"
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


def make_app(tmp_path, reviewer=True):
    executor = MockExecutor([z for z, _ in ZONES], scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "photos")
    service = MissionService(tmp_path, executor)
    app = create_app(
        service, Settings(tmp_path / "settings.json"), hash_pin(OPERATOR_PIN), ZONES, report_dir=tmp_path / "reports",
        web_root=WEB, enforce_lan=True, background=False,
        reviewer_pin_hash=hash_pin(REVIEWER_PIN) if reviewer else None,
    )
    app.config["service"] = service
    return app


def session(app, pin):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    assert client.post("/api/login", json={"pin": pin}).status_code == 200
    return client


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


def running_mission(operator):
    mission_id = operator.post("/api/missions", json={"text": "check aisle A and the dock"}).get_json()["id"]
    operator.post(f"/api/missions/{mission_id}/plan")
    operator.post(f"/api/missions/{mission_id}/approve")
    return mission_id


def test_each_pin_gives_its_own_role(app):
    assert session(app, OPERATOR_PIN).get("/api/status").get_json()["role"] == "operator"
    assert session(app, REVIEWER_PIN).get("/api/status").get_json()["role"] == "reviewer"


def test_without_a_reviewer_pin_the_second_pin_is_just_wrong(tmp_path):
    app = make_app(tmp_path, reviewer=False)
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    assert client.post("/api/login", json={"pin": REVIEWER_PIN}).status_code == 401


def test_a_reviewer_can_read_missions_and_reports_but_changes_nothing(app):
    operator, reviewer = session(app, OPERATOR_PIN), session(app, REVIEWER_PIN)
    mission_id = running_mission(operator)
    assert reviewer.get(f"/api/missions/{mission_id}").status_code == 200
    assert reviewer.get(f"/api/missions/{mission_id}/events?since=0").status_code == 200
    refused = reviewer.post("/api/missions", json={"text": "check aisle A"})
    assert refused.status_code == 403 and refused.get_json()["error"]["code"] == "ROLE_FORBIDDEN"
    assert len(app.config["service"].missions) == 1


@pytest.mark.parametrize("path", ["stop", "approve", "resume", "run", "plan", "cancel"])
def test_a_reviewer_gets_403_on_the_mission_control_routes_and_the_state_is_unchanged(app, path):
    operator, reviewer = session(app, OPERATOR_PIN), session(app, REVIEWER_PIN)
    mission_id = running_mission(operator)
    reply = reviewer.post(f"/api/missions/{mission_id}/{path}", json={"confirmed": True})
    assert reply.status_code == 403 and reply.get_json()["error"]["code"] == "ROLE_FORBIDDEN"
    assert app.config["service"].get(mission_id).state.value == "running"


def test_a_reviewer_cannot_propose_or_answer_a_correction(app):
    operator, reviewer = session(app, OPERATOR_PIN), session(app, REVIEWER_PIN)
    mission_id = running_mission(operator)
    assert reviewer.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"}).status_code == 403
    proposal = operator.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"}).get_json()
    pid = proposal["proposal"]["id"]
    assert reviewer.post(f"/api/missions/{mission_id}/correction/{pid}/approve").status_code == 403
    assert reviewer.post(f"/api/missions/{mission_id}/correction/{pid}/deny").status_code == 403
    assert app.config["service"].correction_view(app.config["service"].get(mission_id))["status"] == "proposed"


def test_every_changing_route_refuses_a_reviewer(app):
    reviewer = session(app, REVIEWER_PIN)
    skipped = {"/api/login", "/api/logout"}
    writes = {"POST", "PUT", "PATCH", "DELETE"}
    changing = [rule for rule in app.url_map.iter_rules() if rule.rule not in skipped and rule.methods & writes]
    assert len(changing) >= 15
    for rule in changing:
        path = re.sub(r"<[^>]+>", "x", rule.rule)
        method = sorted(rule.methods & writes)[0].lower()
        reply = getattr(reviewer, method)(path, json={})
        assert reply.status_code == 403, f"{method} {rule.rule} gave {reply.status_code}"


def test_a_reviewer_can_log_out(app):
    reviewer = session(app, REVIEWER_PIN)
    assert reviewer.post("/api/logout").status_code == 200
    assert reviewer.get("/api/status").status_code == 401


def test_the_audit_record_names_who_did_what_to_which_mission(app, tmp_path):
    operator, reviewer = session(app, OPERATOR_PIN), session(app, REVIEWER_PIN)
    mission_id = running_mission(operator)
    operator.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"})
    operator.post(f"/api/missions/{mission_id}/stop")
    reviewer.post(f"/api/missions/{mission_id}/stop")  # refused
    entries = reviewer.get(f"/api/missions/{mission_id}/audit").get_json()["entries"]
    routes = [(e["role"], e["route"], e["status"]) for e in entries]
    assert ("operator", "/api/missions/<mission_id>/approve", 200) in routes
    assert ("operator", "/api/missions/<mission_id>/correction", 201) in routes
    assert ("operator", "/api/missions/<mission_id>/stop", 200) in routes
    assert ("reviewer", "/api/missions/<mission_id>/stop", 403) in routes
    assert all(e["mission_id"] == mission_id and e["client"] == "192.168.1.20" and len(e["session"]) == 8
               for e in entries)
    assert [e["reason"] for e in entries if e["role"] == "reviewer"] == ["ROLE_FORBIDDEN"]


def test_the_audit_record_keeps_no_words_pin_or_session_token(app, tmp_path):
    operator = session(app, OPERATOR_PIN)
    mission_id = running_mission(operator)
    operator.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2 secretword"})
    token = operator.get_cookie("vlm_session").value
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "secretword" not in text and OPERATOR_PIN not in text and token not in text


def test_a_refused_input_is_audited_with_its_reason_code(app):
    operator = session(app, OPERATOR_PIN)
    mission_id = running_mission(operator)
    operator.post(f"/api/missions/{mission_id}/correction", json={"text": "make coffee"})
    entries = operator.get(f"/api/missions/{mission_id}/audit").get_json()["entries"]
    assert any(e["status"] == 400 and e["reason"] == "TASK_UNSUPPORTED" for e in entries)


def test_reading_routes_are_not_audited(app, tmp_path):
    operator = session(app, OPERATOR_PIN)
    mission_id = running_mission(operator)
    before = len(operator.get(f"/api/missions/{mission_id}/audit").get_json()["entries"])
    for _ in range(3):
        operator.get(f"/api/missions/{mission_id}")
    assert len(operator.get(f"/api/missions/{mission_id}/audit").get_json()["entries"]) == before
