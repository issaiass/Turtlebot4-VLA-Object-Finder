from pathlib import Path
import json

import pytest

from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject
from vlm_nav.reasons import RejectedInput

ZONES = {"home dock": (0.0, 0.0), "central crossing": (6.0, 3.0)}
GRID = [(x, y) for x in (3.0, 6.0, 9.0) for y in (0.0, 3.0, 6.0)]


def find_model(prompt):
    obs = next((l for l in prompt.splitlines() if l.startswith("Last observation:")), "")
    known = next((l for l in prompt.splitlines() if l.startswith("Known landmarks:")), "")
    if "red chair" in known:
        return json.dumps({"action": "finish", "args": {}})
    if " in view at" in obs:
        return json.dumps({"action": "remember", "args": {"name": "red chair"}})
    if "moved to a new viewpoint" in obs or "start of mission" in obs:
        return json.dumps({"action": "look", "args": {}})
    return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})


class GoalPlanner(MockExecutor):
    def plan(self, prompt):
        if prompt.startswith("Read this robot mission"):
            return json.dumps({"targets": [{"label": "red chair"}]})
        return super().plan(prompt)


def agent_world(tmp_path):
    return WorldExecutor(
        MockWorld(zones=ZONES, viewpoints=GRID, objects=[WorldObject("red chair", 3.0, 0.0)], home=(0.0, 0.0)),
        (0.0, 0.0),
        find_model,
    )


def test_agent_mission_goes_plan_approve_run_done(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    assert mission.state is State.APPROVING and [t.name for t in mission.goal.targets] == ["red chair"]
    service.approve(mission.id)
    report = service.run_agent(mission.id, agent_world(tmp_path), tmp_path / "reports")
    assert report.status == "done"
    assert mission.state is State.DONE
    assert "red chair" in mission.landmarks
    texts = [e.payload.get("text", "") for e in mission.log.since() if e.type == "agent.decision"]
    assert any("Goal met" in t for t in texts)


def run_once(service, tmp_path, executor):
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    return mission, service.run_agent(mission.id, executor, tmp_path / "reports")


def test_a_mission_stores_its_sighting_and_the_next_one_looks_again(tmp_path):
    """Plan 29-M.4: with a store the sighting is kept; a later mission does not take it as found."""
    from vlm_nav.memory import LandmarkStore

    store = LandmarkStore(tmp_path / "landmarks.json")
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)), landmark_store=store)
    first, report = run_once(service, tmp_path, agent_world(tmp_path))
    assert report.status == "done" and store.get("red chair").sightings == 1
    # The chair is gone from the world: a mission that trusted the store would finish without looking.
    empty = WorldExecutor(MockWorld(zones=ZONES, viewpoints=GRID, objects=[], home=(0.0, 0.0)), (0.0, 0.0), find_model)
    second, report = run_once(service, tmp_path, empty)
    assert report.status != "done" and "red chair" not in second.landmarks
    assert store.get("red chair").sightings == 1  # nothing new was seen, nothing changed


def test_without_a_store_missions_keep_nothing_between_them(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    assert service.landmark_store is None
    run_once(service, tmp_path, agent_world(tmp_path))
    assert not (tmp_path / "landmarks.json").exists()


def test_agent_mission_that_cannot_finish_pauses_for_the_operator(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    service.executor.plan = lambda p: (
        json.dumps({"targets": [{"label": "blue barrel"}]})
        if p.startswith("Read this robot mission")
        else MockExecutor(list(ZONES)).plan(p)
    )
    mission = service.create("find the blue barrel")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    report = service.run_agent(mission.id, agent_world(tmp_path), tmp_path / "reports")
    assert report.status in ("asked", "budget")
    assert mission.state is State.PAUSED
    journal = service.journal.read(mission.id)
    rejected = [entry for entry in journal if entry["decision"] == "rejected"]
    assert rejected and rejected[-1]["reason"] == "TASK_TARGET_NOT_FOUND"


def test_an_agent_goal_cannot_run_before_approval(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    with pytest.raises(RejectedInput):
        service.run_agent(mission.id, agent_world(tmp_path), tmp_path / "reports")


def test_gateway_creates_and_runs_an_agent_mission(tmp_path):
    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.settings import Settings
    from pathlib import Path

    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    app = create_app(
        service,
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        list(ZONES.items()),
        report_dir=tmp_path / "r",
        web_root=web,
        enforce_lan=False,
        background=False,
        agent_executor=agent_world(tmp_path),
    )
    client = app.test_client()
    assert client.post("/api/login", json={"pin": "000111"}).status_code == 200
    created = client.post("/api/agent/missions", json={"text": "find the red chair"})
    assert created.status_code == 201
    body = created.get_json()
    assert body["state"] == "approving" and body["targets"] == ["red chair"]
    assert client.post(f"/api/missions/{body['id']}/agent/run").status_code == 409  # not approved yet
    service.approve(body["id"])
    run = client.post(f"/api/missions/{body['id']}/agent/run")
    assert run.status_code == 202 and run.get_json()["state"] == "done"
    assert "red chair" in run.get_json()["landmarks"]


def test_a_goal_with_end_actions_is_planned_and_shown(tmp_path):
    class ReturnHome(GoalPlanner):
        def plan(self, prompt):
            if prompt.startswith("Read this robot mission"):
                return json.dumps(
                    {"targets": [{"label": "red chair"}], "end_actions": [{"action": "goto_zone", "zone": "home dock"}]}
                )
            return super().plan(prompt)

    service = MissionService(tmp_path, ReturnHome(list(ZONES)))
    mission = service.create("find the red chair and return home")
    service.plan_agent(mission.id, list(ZONES))
    handoff = [e for e in mission.log.since() if e.type == "handoff.request"][-1]
    assert handoff.payload["end_actions"] == ['goto_zone with zone "home dock"']


def test_debug_bundle_has_mission_events_journal_and_photo_hashes(tmp_path):
    import io
    import zipfile
    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.mission import Stop
    from vlm_nav.settings import Settings
    from pathlib import Path

    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    app = create_app(
        service,
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        list(ZONES.items()),
        report_dir=tmp_path / "r",
        web_root=web,
        enforce_lan=False,
        background=False,
        agent_executor=agent_world(tmp_path),
    )
    client = app.test_client()
    client.post("/api/login", json={"pin": "000111"})
    mission = service.create("find the red chair")
    photo = tmp_path / "stop1.jpg"
    photo.write_bytes(b"jpeg-bytes")
    mission.stops.append(Stop(id=1, x=1.0, y=2.0, photo=str(photo)))
    response = client.get(f"/api/missions/{mission.id}/debug")
    assert response.status_code == 200 and response.mimetype == "application/zip"
    names = set(zipfile.ZipFile(io.BytesIO(response.data)).namelist())
    assert names == {"mission.json", "events.ndjson", "journal.ndjson", "photos.json"}
    photos = json.loads(zipfile.ZipFile(io.BytesIO(response.data)).read("photos.json"))
    assert photos[0]["exists"] is True and len(photos[0]["sha256_now"]) == 64
    assert client.get(f"/api/missions/{mission.id}/debug").status_code == 200
    anonymous = create_app(
        service,
        Settings(tmp_path / "s2.json"),
        hash_pin("000111"),
        list(ZONES.items()),
        report_dir=tmp_path / "r",
        web_root=web,
        enforce_lan=False,
        background=False,
    ).test_client()
    assert anonymous.get(f"/api/missions/{mission.id}/debug").status_code == 401


def test_rejections_are_counted_by_reason(tmp_path):
    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.settings import Settings
    from pathlib import Path

    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    app = create_app(
        service,
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        list(ZONES.items()),
        report_dir=tmp_path / "r",
        web_root=web,
        enforce_lan=False,
        background=False,
    )
    client = app.test_client()
    client.post("/api/login", json={"pin": "000111"})
    mission = service.create("find the red chair")
    service.journal.record(mission.id, "route", "rejected", reason="TOOL_ARG_INVALID")
    service.journal.record(mission.id, "route", "rejected", reason="TOOL_ARG_INVALID")
    service.journal.record(mission.id, "route", "accepted")
    body = client.get(f"/api/missions/{mission.id}/rejections").get_json()
    assert body["counts"] == {"TOOL_ARG_INVALID": 2}
    assert len(body["rejections"]) == 2


def test_gateway_stop_reports_whether_the_agent_was_reached(tmp_path):
    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.settings import Settings
    from pathlib import Path

    class Agent:
        def __init__(self, reachable):
            self.reachable, self.calls = reachable, 0

        def request_stop(self):
            self.calls += 1
            if not self.reachable:
                raise OSError("bridge down")

    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
    for reachable, expected in ((True, "sent"), (False, "unreachable")):
        service = MissionService(tmp_path / str(reachable), GoalPlanner(list(ZONES)))
        agent = Agent(reachable)
        app = create_app(
            service,
            Settings(tmp_path / f"s{reachable}.json"),
            hash_pin("000111"),
            list(ZONES.items()),
            report_dir=tmp_path / "r",
            web_root=web,
            enforce_lan=False,
            background=False,
            agent_executor=agent,
        )
        client = app.test_client()
        client.post("/api/login", json={"pin": "000111"})
        mission = service.create("find the red chair")
        service.plan_agent(mission.id, list(ZONES))
        service.approve(mission.id)
        body = client.post(f"/api/missions/{mission.id}/stop").get_json()
        assert body["agent_stop"] == expected
        assert agent.calls == 1


def _journal_reasons(service, mission):
    return [entry["reason"] for entry in service.journal.read(mission.id) if entry["decision"] == "rejected"]


def _run_mission(tmp_path, executor, text="find the red chair"):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create(text)
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    service.run_agent(mission.id, executor, tmp_path / "reports")
    return service, mission


def test_failed_moves_are_journaled_as_navigation_failures(tmp_path):
    class Stuck(WorldExecutor):
        def navigate(self, target):
            return False

    world = MockWorld(
        zones=ZONES,
        viewpoints=GRID,
        objects=[WorldObject("red chair", 9.0, 9.0)],
        home=(0.0, 0.0),
    )
    executor = Stuck(
        world, (0.0, 0.0), lambda prompt: json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})
    )
    service, mission = _run_mission(tmp_path, executor)
    assert "TASK_NAVIGATION_FAILED" in _journal_reasons(service, mission)


def test_failed_turns_are_journaled_as_rotation_failures(tmp_path):
    class NoTurn(WorldExecutor):
        def rotate(self, degrees):
            return False

    world = MockWorld(zones=ZONES, viewpoints=GRID, objects=[WorldObject("red chair", 9.0, 9.0)], home=(0.0, 0.0))
    executor = NoTurn(world, (0.0, 0.0), lambda prompt: json.dumps({"action": "rotate", "args": {"degrees": 90}}))
    service, mission = _run_mission(tmp_path, executor)
    assert "TASK_ROTATION_FAILED" in _journal_reasons(service, mission)


@pytest.mark.parametrize("code", ["DEPTH_INVALID", "IMAGE_STALE"])
def test_sensor_reasons_from_the_robot_reach_the_journal(tmp_path, code):
    from vlm_nav.perception import SensorReason

    class BadSensor(WorldExecutor):
        def look(self, label, attributes):
            raise SensorReason(code, f"{code} from the camera.")

    world = MockWorld(zones=ZONES, viewpoints=GRID, objects=[WorldObject("red chair", 3.0, 0.0)], home=(0.0, 0.0))
    executor = BadSensor(world, (0.0, 0.0), lambda prompt: json.dumps({"action": "look", "args": {}}))
    service, mission = _run_mission(tmp_path, executor)
    assert code in _journal_reasons(service, mission)


def test_two_candidates_for_a_relation_are_journaled_as_ambiguous(tmp_path):
    class RelationPlanner(MockExecutor):
        def plan(self, prompt):
            if prompt.startswith("Read this robot mission"):
                return json.dumps(
                    {
                        "targets": [
                            {"label": "red chair"},
                            {"label": "green crate", "relation": "near", "relation_to": "red chair"},
                        ],
                        "end_actions": [],
                    }
                )
            return super().plan(prompt)

    def model(prompt):
        known = next((l for l in prompt.splitlines() if l.startswith("Known landmarks:")), "")
        obs = next((l for l in prompt.splitlines() if l.startswith("Last observation:")), "")
        if "candidates for" in obs:
            return json.dumps({"action": "ask_user", "args": {"message": "Which green crate?"}})
        if "red chair" not in known:
            if " in view at" in obs:
                return json.dumps({"action": "remember", "args": {"name": "red chair"}})
            if "no target in view" in obs:
                return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})
        return json.dumps({"action": "look", "args": {}})

    world = MockWorld(
        zones=ZONES,
        viewpoints=GRID,
        objects=[
            WorldObject("red chair", 3.0, 0.0),
            WorldObject("green crate", 3.5, 0.5),
            WorldObject("green crate", 3.6, -0.4),
        ],
        home=(0.0, 0.0),
    )
    executor = WorldExecutor(world, (0.0, 0.0), model)
    service = MissionService(tmp_path, RelationPlanner(list(ZONES)))
    mission = service.create("find the green crate near the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    service.run_agent(mission.id, executor, tmp_path / "reports")
    assert "TASK_RELATION_AMBIGUOUS" in _journal_reasons(service, mission)


def test_a_finished_agent_mission_releases_the_lock_for_the_next_one(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    first = service.create("find the red chair")
    service.plan_agent(first.id, list(ZONES))
    service.approve(first.id)
    service.run_agent(first.id, agent_world(tmp_path), tmp_path / "reports")
    assert first.state is State.DONE
    second = service.create("find the red chair")
    service.plan_agent(second.id, list(ZONES))
    service.approve(second.id)  # would raise "Another mission is running" before the fix
    assert second.state is State.RUNNING


def test_a_far_sighting_on_the_robot_is_checked_from_closer_before_it_is_stored():
    import math

    class LongSightWorld(MockWorld):
        def visible(self, pose, label, attributes):
            # A longer sight than the mock's 2.5 m, so the far (2 to 4 m) case can happen.
            return [
                {"label": o.label, "x": o.x, "y": o.y, "attributes": sorted(o.attributes)}
                for o in self.objects
                if o.label == label and math.hypot(o.x - pose[0], o.y - pose[1]) <= 4.0
            ]

    class RealRobot(WorldExecutor):
        confirm_sightings = True  # the real-robot rule: store only from close range

    world = LongSightWorld(zones=ZONES, viewpoints=GRID, objects=[WorldObject("red chair", 3.0, 0.0)], home=(0.0, 0.0))
    executor = RealRobot(world, (0.0, 0.0), lambda prompt: json.dumps({"action": "look", "args": {}}))
    from vlm_nav.agent_loop import AgentLoop, CLOSE_RANGE_M
    from vlm_nav.agent_goal import parse_goal

    goal = parse_goal('{"targets":[{"label":"red chair"}],"end_actions":[]}', list(ZONES))
    report = AgentLoop(executor, goal, max_steps=2).run("find the red chair")
    moved = [e for e in report.log if e.get("outcome", "").startswith("moved closer")]
    assert moved, report.log
    assert math.hypot(executor.pose[0] - 3.0, executor.pose[1]) <= CLOSE_RANGE_M


def test_a_sighting_beyond_the_landmark_range_is_approached_not_ignored():
    import math

    class LongSightWorld(MockWorld):
        def visible(self, pose, label, attributes):
            return [
                {"label": o.label, "x": o.x, "y": o.y, "attributes": sorted(o.attributes)}
                for o in self.objects
                if o.label == label and math.hypot(o.x - pose[0], o.y - pose[1]) <= 7.0
            ]

    class RealRobot(WorldExecutor):
        confirm_sightings = False  # an executor without the two-sighting rule

    world = LongSightWorld(zones=ZONES, viewpoints=GRID, objects=[WorldObject("red chair", 6.0, 0.0)], home=(0.0, 0.0))
    executor = RealRobot(world, (0.0, 0.0), lambda prompt: json.dumps({"action": "look", "args": {}}))
    from vlm_nav.agent_loop import AgentLoop
    from vlm_nav.agent_goal import parse_goal

    goal = parse_goal('{"targets":[{"label":"red chair"}],"end_actions":[]}', list(ZONES))
    report = AgentLoop(executor, goal, max_steps=2).run("find the red chair")
    assert [e for e in report.log if e.get("outcome", "").startswith("moved closer")], report.log
    assert math.hypot(executor.pose[0] - 6.0, executor.pose[1]) <= 4.0


def test_a_finished_agent_mission_writes_a_pdf_with_a_page_per_landmark(tmp_path):
    from pypdf import PdfReader

    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    service.run_agent(mission.id, agent_world(tmp_path), tmp_path / "reports")
    assert mission.state is State.DONE
    assert mission.report_path and Path(mission.report_path).is_file()
    pages = PdfReader(mission.report_path).pages
    assert len(pages) >= 1 + len(mission.landmarks)  # title page, then one page per landmark


def test_each_agent_run_resets_the_robot_side_before_it_starts(tmp_path):
    """The gateway path never called clear_stop, so per-mission allowances lasted until the app restarted."""
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    world = agent_world(tmp_path)
    world.request_stop()  # left over from an earlier mission
    report = service.run_agent(mission.id, world, tmp_path / "reports")
    assert report.status == "done"


# --- sighting policy: flag (default) or ask before storing a sighting whose identity was not named -------------


def _unnamed_sighting_loop(tmp_path, answer):
    """A loop holding one pending sighting whose photo record says the identity was not named."""
    import json as _json

    from vlm_nav.agent_loop import AgentLoop

    photo = tmp_path / "chair.png"
    photo.write_bytes(b"png")
    photo.with_suffix(".json").write_text(_json.dumps({"identity_named": False}), encoding="utf-8")
    asked = []

    def ask(text, opened):
        asked.append(text)
        return answer

    loop = AgentLoop(agent_world(tmp_path), ["red chair"], ask_sighting=ask)
    loop.pending["red chair"] = {"label": "red chair", "x": 1.0, "y": 2.0, "photo": str(photo)}
    return loop, asked


def test_with_the_ask_policy_an_unnamed_sighting_is_stored_only_when_the_operator_allows_it(tmp_path):
    loop, asked = _unnamed_sighting_loop(tmp_path, "approve")
    assert loop._remember("red chair").startswith("red chair stored")
    assert len(asked) == 1 and "did not name" in asked[0] and "red chair" in loop.landmarks


def test_with_the_ask_policy_a_denied_sighting_is_dropped(tmp_path):
    loop, asked = _unnamed_sighting_loop(tmp_path, "deny")
    assert "not stored" in loop._remember("red chair")
    assert asked and "red chair" not in loop.landmarks and "red chair" not in loop.pending


def test_a_named_identity_is_never_asked_about(tmp_path):
    loop, asked = _unnamed_sighting_loop(tmp_path, "deny")
    photo = loop.pending["red chair"]["photo"]
    Path(photo).with_suffix(".json").write_text(json.dumps({"identity_named": True}), encoding="utf-8")
    assert loop._remember("red chair").startswith("red chair stored") and asked == []


def test_without_the_ask_policy_an_unnamed_sighting_is_stored_without_asking(tmp_path):
    loop, asked = _unnamed_sighting_loop(tmp_path, "deny")
    loop.ask_sighting = None
    assert loop._remember("red chair").startswith("red chair stored") and asked == []


def test_the_policy_is_chosen_when_the_mission_is_made_and_must_be_flag_or_ask(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    assert service.create("find the red chair").sighting_policy == "flag"
    assert service.create("find the red chair", sighting_policy="ask").sighting_policy == "ask"
    with pytest.raises(RejectedInput) as refused:
        service.create("find the red chair", sighting_policy="sometimes")
    assert refused.value.code == "TOOL_ARG_INVALID"


def test_a_sighting_question_has_its_own_kind_and_does_not_set_approve_all(tmp_path):
    import threading

    from vlm_nav.action_approval import ApprovalGate

    gate = ApprovalGate(seconds=0.3)
    result = []
    thread = threading.Thread(target=lambda: result.append(gate.ask("store?", sighting=True, poll=0.02)))
    thread.start()
    while gate.pending is None:
        pass
    assert gate.pending.sighting is True
    gate.answer(gate.pending.id, "approve_all")
    thread.join()
    assert result == ["approve_all"]
    assert gate.ask("an action", poll=0.02) == "timeout"  # "approve all" from a sighting did not cover actions
