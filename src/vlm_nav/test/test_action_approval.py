"""Per-action approval (plan task 28-G.5): nothing is done before the operator answers."""

import threading
import time

import pytest

from test_agent_service import ZONES, GoalPlanner, agent_world
from test_envelope import Robot
from test_web_agent import WEB
from vlm_nav.action_approval import APPROVED, APPROVED_ALL, AUTOMATIC, DENIED, STOPPED, UNANSWERED, ApprovalGate
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService
from vlm_nav.reasons import RejectedInput
from vlm_nav.settings import Settings

DRIVE = '{"action": "goto_zone", "args": {"zone": "central crossing"}}'
WAIT_S = 5.0


def wait_until(condition):
    end = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def asked(gate, **options):
    """Start `gate.ask` in a thread and return (thread, results) once the action can be answered."""
    results = []
    thread = threading.Thread(target=lambda: results.append(gate.ask("drive", poll=0.01, **options)), daemon=True)
    thread.start()
    wait_until(lambda: gate.pending is not None)
    return thread, results


# --- the gate ----------------------------------------------------------------------
@pytest.mark.parametrize("decision", [APPROVED, DENIED])
def test_the_gate_holds_until_the_operator_answers(decision):
    gate = ApprovalGate()
    thread, results = asked(gate)
    time.sleep(0.05)
    assert thread.is_alive() and results == []
    gate.answer(gate.pending.id, decision)
    thread.join(WAIT_S)
    assert results == [decision] and gate.pending is None


def test_silence_never_approves():
    now = [0.0]
    gate = ApprovalGate(seconds=10, clock=lambda: now[0])
    thread, results = asked(gate)
    request = gate.pending.id
    now[0] = 11.0
    thread.join(WAIT_S)
    assert results == [UNANSWERED]
    with pytest.raises(RejectedInput):
        gate.answer(request, APPROVED)


def test_an_old_answer_cannot_approve_a_later_action():
    gate = ApprovalGate()
    thread, _results = asked(gate)
    first = gate.pending.id
    gate.answer(first, APPROVED)
    thread.join(WAIT_S)
    thread, results = asked(gate)
    with pytest.raises(RejectedInput):
        gate.answer(first, APPROVED)
    assert thread.is_alive() and results == []
    gate.cancel()
    thread.join(WAIT_S)
    assert results == [STOPPED]


@pytest.mark.parametrize("decision", ["", "yes", None, AUTOMATIC, STOPPED])
def test_only_the_three_answers_are_accepted(decision):
    gate = ApprovalGate()
    thread, results = asked(gate)
    with pytest.raises(RejectedInput):
        gate.answer(gate.pending.id, decision)
    assert results == []
    gate.cancel()
    thread.join(WAIT_S)


def test_approve_all_covers_later_actions_until_stop():
    gate = ApprovalGate()
    thread, results = asked(gate)
    gate.answer(gate.pending.id, APPROVED_ALL)
    thread.join(WAIT_S)
    assert results == [APPROVED_ALL] and gate.ask("turn") == AUTOMATIC
    gate.cancel()
    assert gate.ask("drive") == STOPPED


def test_a_run_that_is_no_longer_wanted_ends_the_wait():
    gate = ApprovalGate()
    assert gate.ask("drive", abandoned=lambda: True) == STOPPED


# --- the agent loop ----------------------------------------------------------------
class Watched(Robot):
    def __init__(self, answers=()):
        super().__init__(answers=answers)
        self.looks = 0

    def look(self, label, attributes):
        self.looks += 1
        return []


def run_loop(replies, answers=()):
    robot = Watched(answers=answers)
    questions = []
    replies = list(replies)

    def approve(text, opened):
        opened()
        questions.append((text, robot.looks, len(robot.drives)))
        return replies.pop(0)

    report = AgentLoop(robot, ["red chair"], clock=lambda: 0.0, approve=approve).run("find the red chair")
    return robot, questions, report


def test_nothing_runs_before_the_first_answer():
    robot, questions, report = run_loop(replies=[DENIED])
    assert robot.looks == 0 and robot.drives == [] and robot.prompts == []
    assert report.status == "not_approved" and "denied" in report.reason and questions[0][0].startswith("look")


def test_a_denied_drive_does_not_start():
    robot, questions, report = run_loop(replies=[APPROVED, DENIED], answers=[DRIVE])
    assert robot.looks == 1 and robot.drives == []
    assert "central crossing" in questions[1][0] and report.status == "not_approved"


def test_each_action_is_asked_before_it_runs():
    robot, questions, report = run_loop(replies=[APPROVED, APPROVED, APPROVED], answers=[DRIVE, DRIVE])
    assert [drives for _text, _looks, drives in questions] == [0, 0, 1]
    assert len(robot.drives) == 2 and report.status == "asked"  # ask_user itself needs no approval


@pytest.mark.parametrize("reply, status", [(UNANSWERED, "not_approved"), (STOPPED, "stopped")])
def test_no_answer_and_stop_run_nothing(reply, status):
    robot, _questions, report = run_loop(replies=[reply])
    assert robot.looks == 0 and report.status == status


def test_without_the_mode_nothing_is_asked():
    robot = Watched(answers=[DRIVE])
    report = AgentLoop(robot, ["red chair"], clock=lambda: 0.0).run("find the red chair")
    assert len(robot.drives) == 1 and not [e for e in report.log if e["kind"].startswith("approval")]


def test_stop_that_arrives_with_the_approval_wins():
    robot = Watched()
    stopped = []
    robot.stop_requested = lambda: bool(stopped)

    def approve(text, opened):
        stopped.append(True)
        return APPROVED

    report = AgentLoop(robot, ["red chair"], clock=lambda: 0.0, approve=approve).run("find the red chair")
    assert report.status == "stopped" and robot.looks == 0


def test_waiting_for_an_answer_is_not_mission_time():
    now = [0.0]

    def approve(text, opened):
        now[0] += 1000.0
        return APPROVED

    robot = Watched(answers=[DRIVE, DRIVE])
    report = AgentLoop(robot, ["red chair"], max_seconds=60, clock=lambda: now[0], approve=approve).run("find it")
    assert report.status == "asked" and len(robot.drives) == 2


class FarSighting(Watched):
    """Sees the target far away, so that a look wants to drive closer."""

    def __init__(self):
        super().__init__()
        self.pose = (0.0, 0.0)
        self.limits = []

    def look(self, label, attributes):
        self.looks += 1
        return [{"label": label, "x": 6.0, "y": 0.0}]

    def start_search(self, seconds):
        self.limits.append(("start", seconds))

    def end_search(self):
        self.limits.append(("end", None))
        return False


def test_a_drive_that_a_look_adds_is_asked_too_and_the_search_limit_is_held():
    now = [0.0]
    robot = FarSighting()
    replies = [APPROVED, DENIED]
    texts = []

    def approve(text, opened):
        texts.append(text)
        now[0] += 1000.0  # far longer than the 3-minute search limit
        return replies.pop(0)

    loop = AgentLoop(robot, ["red chair"], clock=lambda: now[0], approve=approve)
    report = loop.run("find the red chair")
    assert robot.drives == [] and report.status == "not_approved"
    assert texts[1].startswith("move closer")
    assert [kind for kind, _ in robot.limits][:2] == ["start", "end"]  # lifted on the robot while waiting


def test_an_approved_drive_inside_a_look_keeps_what_was_left_of_the_search_limit():
    now = [0.0]
    robot = FarSighting()

    def approve(text, opened):
        now[0] += 1000.0
        return APPROVED

    AgentLoop(robot, ["red chair"], max_steps=0, clock=lambda: now[0], approve=approve).run("find the red chair")
    starts = [seconds for kind, seconds in robot.limits if kind == "start"]
    assert len(robot.drives) == 1 and starts == [180.0, 180.0]


class NeedsSecondView(Watched):
    """A near sighting that waits for confirmation, with a second place to look from."""

    confirm_sightings = True
    second_views = True

    def __init__(self):
        super().__init__()
        self.pose = (0.0, 0.0)

    def look(self, label, attributes):
        self.looks += 1
        return [{"label": label, "x": 1.0, "y": 0.0}]

    def second_view(self, spot, avoid):
        return (1.0, 2.0)


def test_a_drive_to_a_second_view_is_asked_too():
    robot = NeedsSecondView()
    replies = [APPROVED, DENIED]
    texts = []

    def approve(text, opened):
        texts.append(text)
        return replies.pop(0)

    report = AgentLoop(robot, ["red chair"], clock=lambda: 0.0, approve=approve).run("find the red chair")
    assert texts[1].startswith("second view") and robot.drives == [] and report.status == "not_approved"


# --- service and gateway -----------------------------------------------------------
def gateway(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    service.approval_gate = lambda: ApprovalGate(seconds=WAIT_S)
    world = agent_world(tmp_path)
    app = create_app(
        service, Settings(tmp_path / "s.json"), hash_pin("000111"), list(ZONES.items()), report_dir=tmp_path / "r",
        web_root=WEB, enforce_lan=False, background=True, agent_executor=world,
    )
    client = app.test_client()
    client.post("/api/login", json={"pin": "000111"})
    return service, app, client


def start(client, approve_actions=True):
    body = {"text": "find the red chair", "approve_actions": approve_actions}
    mission = client.post("/api/agent/missions", json=body).get_json()
    client.post(f"/api/missions/{mission['id']}/approve")
    assert client.post(f"/api/missions/{mission['id']}/agent/run").status_code == 202
    return mission["id"]


def summary(client, mission_id):
    return client.get(f"/api/missions/{mission_id}").get_json()


def next_action(client, mission_id, after=None):
    found = []

    def fresh():
        waiting = summary(client, mission_id)["pending_action"]
        if waiting and waiting["id"] != after:
            found.append(waiting)
        return bool(found)

    wait_until(fresh)
    return found[0]


def idle(service, mission_id):
    wait_until(lambda: mission_id not in service.executing)


def answer(client, mission_id, request_id, decision):
    return client.post(f"/api/missions/{mission_id}/actions/{request_id}", json={"decision": decision})


def test_a_mission_with_the_mode_waits_and_finishes_after_approve_all(tmp_path):
    service, _app, client = gateway(tmp_path)
    mission_id = start(client)
    waiting = next_action(client, mission_id)
    assert summary(client, mission_id)["approve_actions"] is True
    assert waiting["text"].startswith("look") and 0 < waiting["seconds_left"] <= WAIT_S
    assert answer(client, mission_id, waiting["id"], APPROVED_ALL).status_code == 200
    idle(service, mission_id)
    assert summary(client, mission_id)["state"] == "done" and not service.gates


def test_deny_pauses_the_mission_without_a_rejection(tmp_path):
    service, _app, client = gateway(tmp_path)
    mission_id = start(client)
    waiting = next_action(client, mission_id)
    answer(client, mission_id, waiting["id"], DENIED)
    idle(service, mission_id)
    done = summary(client, mission_id)
    assert done["state"] == "paused" and done["pending_action"] is None
    assert not [e for e in service.journal.read(mission_id) if e["decision"] == "rejected"]
    assert answer(client, mission_id, waiting["id"], APPROVED).status_code == 409
    texts = [e.payload.get("text", "") for e in service.get(mission_id).log.since()]
    assert any(t.startswith("Denied (after ") and ": look" in t for t in texts)


def test_stop_releases_a_waiting_action_and_a_new_run_asks_again(tmp_path):
    service, _app, client = gateway(tmp_path)
    mission_id = start(client)
    first = next_action(client, mission_id)
    client.post(f"/api/missions/{mission_id}/stop")
    idle(service, mission_id)
    assert service.get(mission_id).state is State.PAUSED
    assert answer(client, mission_id, first["id"], APPROVED).status_code == 409
    client.post(f"/api/missions/{mission_id}/resume", json={"confirmed": True})
    client.post(f"/api/missions/{mission_id}/agent/run")
    second = next_action(client, mission_id, after=first["id"])
    client.post(f"/api/missions/{mission_id}/stop")
    idle(service, mission_id)
    assert second["id"] != first["id"]


def test_answering_needs_a_login(tmp_path):
    service, app, client = gateway(tmp_path)
    mission_id = start(client)
    waiting = next_action(client, mission_id)
    assert answer(app.test_client(), mission_id, waiting["id"], APPROVED).status_code == 401
    assert service.pending_action(mission_id).id == waiting["id"]
    client.post(f"/api/missions/{mission_id}/stop")
    idle(service, mission_id)


def test_the_mode_is_off_unless_asked_for(tmp_path):
    service, _app, client = gateway(tmp_path)
    mission_id = start(client, approve_actions=False)
    idle(service, mission_id)
    assert summary(client, mission_id)["state"] == "done" and not service.gates


@pytest.mark.parametrize("value", ["true", 1, None])
def test_the_mode_must_be_true_or_false(tmp_path, value):
    service, _app, client = gateway(tmp_path)
    response = client.post("/api/agent/missions", json={"text": "find the red chair", "approve_actions": value})
    assert response.status_code == 400 and not service.missions
