import json

import pytest
from pypdf import PdfReader

from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.reasons import RejectedInput

ZONES = {"aisle A": (1.0, 0.0, 0.0), "dock": (-3.0, -1.0, 0.0)}


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        FakeSMTP.sent.append(message)


@pytest.fixture
def service(tmp_path):
    executor = MockExecutor(list(ZONES), scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "photos")
    return MissionService(tmp_path, executor)


def run_to_report(service, tmp_path, text="check aisle A and the dock"):
    mission = service.create(text)
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    service.report(mission.id, tmp_path / "reports")
    return mission


def test_full_mission_produces_a_pdf_with_one_page_per_photographed_stop(service, tmp_path):
    (tmp_path / "reports").mkdir()
    mission = run_to_report(service, tmp_path)
    assert mission.state is State.DONE
    pages = PdfReader(mission.report_path).pages
    assert len(pages) == 2 + 2  # title, two stops, summary
    kinds = {event.type for event in mission.log.since()}
    assert {
        "mission.created",
        "mission.state",
        "agent.decision",
        "handoff.request",
        "tool.call",
        "tool.result",
    } <= kinds
    classify = [e for e in mission.log.since() if e.type == "tool.result" and e.payload.get("tool") == "classify"]
    assert classify[0].payload["findings"][0]["verdict"] == "confirmed"


def test_plan_outside_the_known_zones_is_rejected_before_any_motion(service):
    class BadPlanner(MockExecutor):
        def plan(self, prompt):
            return json.dumps({"stops": [{"zone": "mars"}]})

    service.executor = BadPlanner(list(ZONES))
    mission = service.create("go to mars")
    with pytest.raises(RejectedInput):
        service.plan(mission.id, list(ZONES), ZONES)
    assert mission.state is State.FAILED
    assert all(e.type != "tool.call" for e in mission.log.since())


def test_operator_stop_pauses_mid_route_and_resume_needs_confirmation(service, tmp_path):
    class StopAfterFirst(MockExecutor):
        def navigate(self, stop):
            if stop.id == 1:
                service_ref.stop(mission.id)
            return True

    service_ref = service
    service.executor = StopAfterFirst(list(ZONES), scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "photos")
    mission = service.create("check aisle A and the dock")
    mission_id = mission.id
    service.plan(mission_id, list(ZONES), ZONES)
    service.approve(mission_id)
    service.run(mission_id)
    assert mission.state is State.PAUSED
    assert mission.stops[1].status == "pending"  # second stop was not visited
    with pytest.raises(RejectedInput):
        service.resume(mission_id, confirmed=False)
    service.resume(mission_id, confirmed=True)
    assert mission.state is State.RUNNING


def test_unreachable_stop_is_recorded_with_reason(service, tmp_path):
    class Unreachable(MockExecutor):
        def navigate(self, stop):
            return stop.id != 2

    service.executor = Unreachable(list(ZONES), scene={}, photo_dir=tmp_path / "photos")
    mission = service.create("check aisle A and the dock")
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    assert mission.stops[1].status == "unreachable"
    assert mission.state is State.PAUSED  # 31-RP.2: the operator decides, the route does not go on silently


def test_an_unreachable_stop_waits_for_the_operator_and_resume_skips_finished_stops(service, tmp_path):
    class Recording(MockExecutor):
        visited = []

        def navigate(self, stop):
            Recording.visited.append(stop.id)
            return stop.id != 2

    service.executor = Recording(list(ZONES), scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "photos")
    mission = service.create("check aisle A and the dock")
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    assert mission.state is State.PAUSED
    assert [stop.status for stop in mission.stops[:2]] == ["done", "unreachable"]
    assert all(stop.status == "pending" for stop in mission.stops[2:])
    service.resume(mission.id, confirmed=True)
    service.run(mission.id)
    assert Recording.visited == [1, 2] + [stop.id for stop in mission.stops[2:]]  # nothing done is visited again
    assert mission.stops[1].status == "unreachable"  # not retried
    assert mission.state is State.REPORTING


def test_second_mission_cannot_start_while_one_is_running(service):
    first = service.create("check aisle A")
    service.plan(first.id, list(ZONES), ZONES)
    service.approve(first.id)
    second = service.create("check the dock")
    service.plan(second.id, list(ZONES), ZONES)
    with pytest.raises(RejectedInput):
        service.approve(second.id)


def test_report_needs_a_finished_route(service):
    mission = service.create("check aisle A")
    with pytest.raises(RejectedInput):
        service.report(mission.id, "/tmp")


def test_send_is_refused_without_confirmation_and_logged(service, tmp_path):
    (tmp_path / "reports").mkdir()
    mission = run_to_report(service, tmp_path)
    log = tmp_path / "send.log"
    with pytest.raises(RejectedInput):
        service.send(mission.id, "client@example.com", False, "me@gmail.com", "pw", log, smtp_factory=FakeSMTP)
    assert FakeSMTP.sent == []
    assert (
        service.send(mission.id, "client@example.com", True, "me@gmail.com", "pw", log, smtp_factory=FakeSMTP) is True
    )
    assert len(FakeSMTP.sent) == 1


def test_mission_naming_no_object_navigates_without_detection(tmp_path):
    executor = MockExecutor(list(ZONES), scene={}, photo_dir=tmp_path / "photos", labels=())
    service = MissionService(tmp_path, executor)
    mission = service.create("check aisle A and the dock")
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    assert mission.labels == []
    assert all(e.payload.get("tool") != "detect" for e in mission.log.since() if e.type == "tool.call")
    assert all(s.status == "done" and s.findings == [] for s in mission.stops)


def test_zone_names_are_never_treated_as_objects(tmp_path):
    executor = MockExecutor(list(ZONES), scene={}, photo_dir=tmp_path / "photos", labels=("dock", "red chair"))
    service = MissionService(tmp_path, executor)
    mission = service.create("find the red chair and check the dock")
    service.plan(mission.id, list(ZONES), ZONES)
    assert mission.labels == ["red chair"]


def test_the_route_approval_carries_the_order_length_and_a_suggestion(service):
    """31-R.2: the approval step shows the order that runs, its length, and any shorter order (nothing is reordered)."""
    mission = service.create("check aisle A and the dock")
    service.plan(mission.id, list(ZONES), ZONES)
    handoff = [e for e in mission.log.since() if e.type == "handoff.request"][-1]
    route = handoff.payload["route"]
    assert route == mission.route_summary
    assert route["planned"] == [s.id for s in mission.stops]  # the order that runs is the order shown
    assert route["suggested_length_m"] <= route["length_m"] + 1e-6
    assert route["exact"] is True


def test_a_stop_the_robot_is_not_at_is_not_done(tmp_path):
    """31-RP.2: when the robot is not at the stop, the stop is unreachable: not done, and no photo is taken."""

    class NotArrived(MockExecutor):
        last_navigate_note = "Nav2 reported the goal reached, but the robot is 1.10 m from the stop"

        def navigate(self, stop):
            return False

    executor = NotArrived(list(ZONES), scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "photos")
    service = MissionService(tmp_path, executor)
    mission = service.create("check aisle A")
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    assert mission.stops[0].status == "unreachable"
    assert mission.state is State.PAUSED  # waits for the operator; the stops after it stay pending
    results = [e for e in mission.log.since() if e.type == "tool.result" and e.payload.get("tool") == "navigate_to"]
    assert results and "1.10 m" in results[0].payload["note"]


def test_a_localization_fault_pauses_the_mission_and_resume_visits_the_stop_again(service, tmp_path):
    """30-L.4: a forced localization fault stops the mission before the stop, records the reason, and keeps the stop
    pending; Resume visits it again."""
    class Lost(MockExecutor):
        visits = []
        fault_once = True

        def navigate(self, stop):
            Lost.visits.append(stop.id)
            if stop.id == 2 and Lost.fault_once:
                Lost.fault_once = False
                self.last_navigate_fault = "LOCALIZATION_LOST"
                self.last_navigate_note = "AMCL has not updated for 3.0 s while the robot moved 0.30 m"
                return False
            return True

    service.executor = Lost(list(ZONES), scene={}, photo_dir=tmp_path / "photos")
    mission = service.create("check aisle A and the dock")
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    assert mission.state is State.PAUSED
    assert [stop.status for stop in mission.stops[:2]] == ["done", "pending"]  # the stop is not failed
    results = [e for e in mission.log.since() if e.type == "tool.result" and e.payload.get("tool") == "navigate_to"]
    assert results[-1].payload["fault"] == "LOCALIZATION_LOST" and "3.0 s" in results[-1].payload["note"]
    service.resume(mission.id, confirmed=True)
    service.run(mission.id)
    assert Lost.visits == [1, 2, 2] + [stop.id for stop in mission.stops[2:]]
    assert mission.stops[1].status == "done"
    assert mission.state is State.REPORTING


# --- the start check of the camera (34-C.2) ---------------------------------------------------------------------

def check_report(passed=True, stamp="2026-12-12T20:00:00Z"):
    return {"checked_at": stamp, "passed": passed, "code": "" if passed else "CAMERA_FLOOR_MISMATCH",
            "floor_verified": True, "floor": None, "problems": []}


def test_a_robot_without_a_camera_check_reports_none(service):
    assert service.camera_check() is None


def test_the_camera_check_is_kept_in_the_store_once(service, tmp_path):
    from vlm_nav import runindex
    service.executor.camera_check_report = lambda: check_report()
    assert service.camera_check()["passed"] is True
    service.camera_check()
    service.camera_check()
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        assert len(runindex.camera_checks(conn)) == 1


def test_a_new_camera_check_after_a_restart_is_kept_too(service, tmp_path):
    from vlm_nav import runindex
    reports = [check_report(stamp="2026-12-12T20:00:00Z"), check_report(passed=False, stamp="2026-12-12T21:00:00Z")]
    service.executor.camera_check_report = lambda: reports[0]
    service.camera_check()
    service.executor.camera_check_report = lambda: reports[1]
    service.camera_check()
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        assert [r["passed"] for r in runindex.camera_checks(conn)] == [False, True]


def test_a_camera_check_that_cannot_be_kept_never_stops_the_request(service):
    service.executor.camera_check_report = lambda: {"passed": True}  # no checked_at: the index refuses it
    assert service.camera_check() == {"passed": True}


def test_a_camera_check_not_known_yet_is_none(service):
    service.executor.camera_check_report = lambda: None
    assert service.camera_check() is None
