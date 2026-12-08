"""Plan 22-H.3 and 22-H.4: an approved correction runs at a safe point, through the same checks as any action."""
import datetime
import json

import pytest

from vlm_nav.agent_loop import AgentLoop
from vlm_nav.corrections import Correction
from vlm_nav.mission import State
from vlm_nav.mission_service import CORRECTION_SECONDS, MissionService, MockExecutor
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject
from vlm_nav.reasons import RejectedInput

ROUTE_ZONES = {"aisle A": (1.0, 0.0, 0.0), "dock": (-3.0, -1.0, 0.0)}
WORLD_ZONES = {"home dock": (0.0, 0.0), "central crossing": (6.0, 3.0)}
GRID = [(x, y) for x in (3.0, 6.0, 9.0) for y in (0.0, 3.0, 6.0)]


class Clock:
    def __init__(self):
        self.now = datetime.datetime.fromisoformat("2026-12-07T12:00:00+00:00")

    def __call__(self):
        return self.now

    def later(self, seconds):
        self.now += datetime.timedelta(seconds=seconds)


@pytest.fixture
def route(tmp_path):
    executor = MockExecutor(list(ROUTE_ZONES), scene={}, photo_dir=None)
    executor.zones = dict(ROUTE_ZONES)
    driven = []
    executor.navigate = lambda stop: driven.append(stop.reason) or True
    homes = []
    executor.go_home = lambda: homes.append("home") or True
    clock = Clock()
    service = MissionService(tmp_path, executor, clock=clock)
    mission = service.create("check aisle A and the dock")
    service.plan(mission.id, list(ROUTE_ZONES), ROUTE_ZONES)
    service.approve(mission.id)
    return service, mission, driven, homes, clock


def approved(service, mission, text):
    proposal = service.propose_correction(mission.id, text, list(ROUTE_ZONES))
    service.answer_correction(mission.id, proposal.id, approved=True)
    return proposal


def test_a_proposal_is_not_approved_until_the_operator_says_so(route):
    service, mission, driven, _, _ = route
    proposal = service.propose_correction(mission.id, "skip stop 2", list(ROUTE_ZONES))
    assert service.correction_view(mission)["status"] == "proposed"
    assert service.take_correction(mission.id) is None
    service.run(mission.id)
    assert len(driven) == 2 and proposal.id  # nothing was skipped


def test_an_approved_skip_leaves_the_stop_out_and_the_route_goes_on(route):
    service, mission, driven, _, _ = route
    approved(service, mission, "skip stop 2")
    view = service.correction_view(mission)
    assert view["status"] == "approved" and 0 < view["expires_in"] <= CORRECTION_SECONDS
    service.run(mission.id)
    assert driven == ["check aisle A"] and [s.status for s in mission.stops] == ["done", "skipped"]
    assert mission.correction is None and mission.state is State.REPORTING


def test_a_denied_proposal_moves_nothing_and_clears_the_slot(route):
    service, mission, driven, _, _ = route
    proposal = service.propose_correction(mission.id, "skip stop 2", list(ROUTE_ZONES))
    service.answer_correction(mission.id, proposal.id, approved=False)
    assert mission.correction is None
    service.run(mission.id)
    assert len(driven) == 2


def test_an_answer_for_an_old_proposal_is_refused(route):
    service, mission, _, _, _ = route
    first = service.propose_correction(mission.id, "skip stop 1", list(ROUTE_ZONES))
    second = service.propose_correction(mission.id, "skip stop 2", list(ROUTE_ZONES))
    with pytest.raises(RejectedInput) as refused:
        service.answer_correction(mission.id, first.id, approved=True)
    assert refused.value.code == "MISSION_STATE_INVALID"
    service.answer_correction(mission.id, second.id, approved=True)
    with pytest.raises(RejectedInput):
        service.answer_correction(mission.id, second.id, approved=True)  # already answered


def test_no_new_proposal_while_an_approved_one_waits(route):
    service, mission, _, _, _ = route
    approved(service, mission, "skip stop 2")
    with pytest.raises(RejectedInput) as refused:
        service.propose_correction(mission.id, "skip stop 1", list(ROUTE_ZONES))
    assert refused.value.code == "MISSION_STATE_INVALID"


def test_an_approved_correction_left_too_long_does_not_run(route):
    service, mission, driven, _, clock = route
    approved(service, mission, "skip stop 2")
    clock.later(CORRECTION_SECONDS + 1)
    service.run(mission.id)
    assert len(driven) == 2 and mission.correction is None
    journal = service.journal.read(mission.id)
    outcomes = [e["detail"].get("outcome") for e in journal if e["detail"].get("kind") == "correction_result"]
    assert outcomes == ["expired"]


def test_return_home_on_a_route_skips_the_rest_and_reports(route):
    service, mission, driven, homes, _ = route
    approved(service, mission, "go home")
    service.run(mission.id)
    assert driven == [] and homes == ["home"] and mission.state is State.REPORTING


def test_goto_zone_on_a_route_adds_that_stop_first(route):
    service, mission, driven, _, _ = route
    approved(service, mission, "go to the dock")
    service.run(mission.id)
    assert driven[0] == "check dock" and len(driven) == 3


def test_stop_does_not_clear_an_approved_correction_and_resume_runs_it(route):
    service, mission, driven, _, _ = route
    approved(service, mission, "skip stop 2")
    service.stop(mission.id)
    assert mission.state is State.PAUSED and mission.correction is not None
    service.resume(mission.id, confirmed=True)
    service.run(mission.id)
    assert driven == ["check aisle A"] and [s.status for s in mission.stops] == ["done", "skipped"]


def test_stop_works_while_a_proposal_waits_and_the_proposal_stays_unapproved(route):
    service, mission, driven, _, _ = route
    service.propose_correction(mission.id, "skip stop 2", list(ROUTE_ZONES))
    service.stop(mission.id)
    assert mission.state is State.PAUSED and service.correction_view(mission)["status"] == "proposed"
    assert service.take_correction(mission.id) is None and driven == []


def test_ending_the_mission_clears_the_correction(route):
    service, mission, _, _, _ = route
    approved(service, mission, "skip stop 2")
    service.stop(mission.id)
    service.cancel(mission.id)
    assert mission.correction is None


# --- agent missions -------------------------------------------------------------------------------------------


def model(prompt):
    known = next((l for l in prompt.splitlines() if l.startswith("Known landmarks:")), "")
    obs = next((l for l in prompt.splitlines() if l.startswith("Last observation:")), "")
    if "red chair" in known:
        return json.dumps({"action": "finish", "args": {}})
    if " in view at" in obs:
        return json.dumps({"action": "remember", "args": {"name": "red chair"}})
    if "moved to a new viewpoint" in obs or "start of mission" in obs:
        return json.dumps({"action": "look", "args": {}})
    return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})


class Planner(MockExecutor):
    def plan(self, prompt):
        if prompt.startswith("Read this robot mission"):
            return json.dumps({"targets": [{"label": "red chair"}]})
        return super().plan(prompt)


def world(zones=None):
    return WorldExecutor(
        MockWorld(zones=zones or WORLD_ZONES, viewpoints=GRID, objects=[WorldObject(label="red chair", x=3.0, y=0.0)],
                  home=(0.0, 0.0)),
        (0.0, 0.0), model,
    )


def agent_mission(tmp_path, zones=None):
    service = MissionService(tmp_path, Planner(list(WORLD_ZONES)), clock=Clock())
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(zones or WORLD_ZONES))
    service.approve(mission.id)
    return service, mission


def test_an_approved_goto_zone_is_the_first_action_of_the_agent(tmp_path):
    service, mission = agent_mission(tmp_path)
    proposal = service.propose_correction(mission.id, "go to central crossing", list(WORLD_ZONES))
    service.answer_correction(mission.id, proposal.id, approved=True)
    executor = world()
    driven = []
    real = executor.navigate
    executor.navigate = lambda target: driven.append(target) or real(target)
    report = service.run_agent(mission.id, executor, tmp_path / "reports")
    assert driven[0] == executor.zone("central crossing") and report.status == "done"
    assert any(e.get("corrected") for e in report.log if e["kind"] == "act")
    kinds = [e.type for e in mission.log.since()]
    assert "correction.executing" in kinds and "correction.result" in kinds and mission.correction is None


def test_return_home_pauses_an_agent_mission_and_keeps_its_landmarks(tmp_path):
    service, mission = agent_mission(tmp_path)
    proposal = service.propose_correction(mission.id, "go home", list(WORLD_ZONES))
    assert proposal.args == {"zone": "home dock"}
    service.answer_correction(mission.id, proposal.id, approved=True)
    report = service.run_agent(mission.id, world(), tmp_path / "reports")
    assert report.status == "corrected" and mission.state is State.PAUSED
    assert not [e for e in service.journal.read(mission.id) if e["reason"] == "TASK_TARGET_NOT_FOUND"]


def test_return_home_needs_a_zone_marked_as_home(tmp_path):
    service, mission = agent_mission(tmp_path)
    with pytest.raises(RejectedInput) as refused:
        service.propose_correction(mission.id, "go home", ["central crossing"])
    assert refused.value.code == "TOOL_ARG_OUT_OF_BOUNDS"


def test_a_correction_outside_the_envelope_is_refused_without_motion(tmp_path):
    executor = world()
    driven = []
    executor.navigate = lambda target: driven.append(target) or True
    loop = AgentLoop(executor, ["red chair"], max_steps=1)
    loop.actions = frozenset({"look", "finish"})
    loop.correction_source = lambda: Correction("c1", "goto_zone", {"zone": "central crossing"}, "x", "x")
    assert loop._corrected(1) is None and driven == []
    assert [e["reason"] for e in loop.log if e["kind"] == "correction"] == ["TOOL_UNKNOWN"]


def test_a_correction_for_an_unknown_zone_is_refused_without_motion(tmp_path):
    executor = world()
    driven = []
    executor.navigate = lambda target: driven.append(target) or True
    loop = AgentLoop(executor, ["red chair"], max_steps=1)
    loop.correction_source = lambda: Correction("c1", "goto_zone", {"zone": "moon"}, "x", "x")
    assert loop._corrected(1) is None and driven == []


def test_a_correction_is_not_asked_a_second_time_but_the_model_actions_still_are(tmp_path):
    asked = []
    given = [Correction("c1", "goto_zone", {"zone": "central crossing"}, "x", "x")]
    loop = AgentLoop(
        world(), ["red chair"], approve=lambda text, opened: asked.append(text) or "approve",
        correction=lambda: given.pop() if given else None,
    )
    report = loop.run("find the red chair")
    assert asked and all("central crossing" not in text for text in asked)  # the model's actions were asked, not this
    assert any(e.get("corrected") for e in report.log if e["kind"] == "act")
