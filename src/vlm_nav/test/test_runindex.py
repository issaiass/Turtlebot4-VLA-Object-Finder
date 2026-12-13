"""The run index (plan section 20): made beside the files, never in the way of a mission, and rebuildable."""

import contextlib
import hashlib
import json
import sqlite3
import time

import pytest
from pypdf import PdfReader

from vlm_nav import runindex
from vlm_nav.agent_goal import MissionGoal
from vlm_nav.memory import Landmark, LandmarkStore
from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.photos import last_photo_number, unused_path, write_photo_record

ZONES = {"aisle A": (1.0, 0.0, 0.0), "dock": (-3.0, -1.0, 0.0)}


class OneRejected(MockExecutor):
    """Two stops: the chair is confirmed at the first; the second reply names an object nobody asked for."""

    def classify(self, stop, labels):
        found = {"label": "red chair", "confidence": 0.9} if stop.id == 1 else {"label": "dog", "confidence": 0.9}
        return json.dumps({"objects": [found]})


def make_service(store, executor=OneRejected):
    return MissionService(store, executor(list(ZONES), photo_dir=store / "photos"))


def run_plan_mission(service, store, text="check aisle A and the dock"):
    mission = service.create(text)
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    service.run(mission.id)
    (store / "reports").mkdir(exist_ok=True)
    service.report(mission.id, store / "reports")
    return mission


def rows(store, query, *values):
    with runindex.connect(store / runindex.DATABASE) as conn:
        return [dict(row) for row in conn.execute(query, values)]


def dump(store):
    return {table: rows(store, f"SELECT * FROM {table} ORDER BY 1") for table in runindex.TABLES}


def test_the_schema_is_created_on_first_start_in_an_empty_store(tmp_path):
    make_service(tmp_path)
    names = {row["name"] for row in rows(tmp_path, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert set(runindex.TABLES) <= names
    assert dump(tmp_path) == {table: [] for table in runindex.TABLES}


def test_an_existing_index_keeps_its_rows_when_the_service_starts_again(tmp_path):
    mission = run_plan_mission(make_service(tmp_path), tmp_path)
    before = dump(tmp_path)
    make_service(tmp_path)
    assert dump(tmp_path) == before
    assert [row["id"] for row in before["missions"]] == [mission.id]


def test_a_two_stop_mission_with_one_rejected_detection(tmp_path):
    mission = run_plan_mission(make_service(tmp_path), tmp_path)
    (row,) = rows(tmp_path, "SELECT * FROM missions")
    assert (row["mode"], row["status"], row["text"]) == ("plan", "done", "check aisle A and the dock")
    assert row["created_at"] <= row["started_at"] <= row["finished_at"]
    stops = rows(tmp_path, "SELECT * FROM stops ORDER BY number")
    assert [(s["number"], s["outcome"], s["x"]) for s in stops] == [(1, "done", 1.0), (2, "done", -3.0)]
    found = rows(tmp_path, "SELECT d.*, p.stop_id FROM detections d JOIN photos p ON p.id = d.photo_id ORDER BY d.id")
    assert [(d["label"], d["verdict"], d["stop_id"]) for d in found] == [
        ("red chair", "confirmed", f"{mission.id}:1"), ("dog", "rejected", f"{mission.id}:2")]


def test_the_photo_hash_equals_the_hash_in_the_report(tmp_path):
    mission = run_plan_mission(make_service(tmp_path), tmp_path)
    printed = "".join(page.extract_text() for page in PdfReader(mission.report_path).pages).replace("\n", "")
    photos = rows(tmp_path, "SELECT * FROM photos")
    assert len(photos) == 2
    for photo in photos:
        with open(photo["path_annotated"], "rb") as stream:
            assert photo["sha256"] == hashlib.sha256(stream.read()).hexdigest()
        assert photo["sha256"] in printed


def test_a_second_mission_does_not_overwrite_the_photos_of_the_first(tmp_path):
    service = make_service(tmp_path)
    first = run_plan_mission(service, tmp_path)
    run_plan_mission(service, tmp_path, text="check both again")
    paths = [row["path_annotated"] for row in rows(tmp_path, "SELECT * FROM photos")]
    assert len(paths) == len(set(paths)) == 4
    for row in rows(tmp_path, "SELECT * FROM photos WHERE mission_id = ?", first.id):
        with open(row["path_annotated"], "rb") as stream:
            assert row["sha256"] == hashlib.sha256(stream.read()).hexdigest()


@pytest.mark.parametrize("broken", ["database", "records"])
def test_a_failure_to_record_does_not_stop_a_run(tmp_path, broken):
    if broken == "database":
        (tmp_path / runindex.DATABASE).mkdir()  # a folder where the database should be
    else:
        (tmp_path / runindex.RECORDS).write_text("a file where the folder should be", encoding="utf-8")
    mission = run_plan_mission(make_service(tmp_path), tmp_path)
    assert mission.state is State.DONE and mission.report_path
    warnings = [e for e in mission.log.since() if e.payload.get("kind") == "warning"]
    assert len(warnings) == 1 and "The mission continues" in warnings[0].payload["text"]


def test_the_record_file_is_written_even_when_the_index_fails(tmp_path):
    (tmp_path / runindex.DATABASE).mkdir()
    mission = run_plan_mission(make_service(tmp_path), tmp_path)
    record = json.loads((tmp_path / runindex.RECORDS / f"{mission.id}.json").read_text(encoding="utf-8"))
    assert record["status"] == "done"
    (tmp_path / runindex.DATABASE).rmdir()
    assert runindex.rebuild(tmp_path) == {"indexed": 1, "benchmarks": 0, "camera_checks": 0,
                                              "recordings": 0, "skipped": []}
    assert [row["status"] for row in rows(tmp_path, "SELECT * FROM missions")] == ["done"]


def test_rebuild_gives_the_same_rows_twice_and_changes_no_mission_file(tmp_path):
    service = make_service(tmp_path)
    run_plan_mission(service, tmp_path)
    run_plan_mission(service, tmp_path, text="check both again")
    live = dump(tmp_path)

    def files():
        kept = (p for p in tmp_path.rglob("*") if p.is_file() and not p.name.startswith(runindex.DATABASE))
        return {str(p): p.read_bytes() for p in kept}

    before = files()
    assert runindex.rebuild(tmp_path) == {"indexed": 2, "benchmarks": 0, "camera_checks": 0,
                                              "recordings": 0, "skipped": []}
    first = dump(tmp_path)
    runindex.rebuild(tmp_path)
    assert first == dump(tmp_path) == live
    assert files() == before


def test_rebuild_lists_a_record_it_cannot_read_and_indexes_the_others(tmp_path):
    mission = run_plan_mission(make_service(tmp_path), tmp_path)
    bad = tmp_path / runindex.RECORDS / "zzz.json"
    bad.write_text('{"id": "zzz", "text": "half a record"}', encoding="utf-8")
    result = runindex.rebuild(tmp_path)
    assert result["indexed"] == 1 and [path for path, _why in result["skipped"]] == [str(bad)]
    assert [row["id"] for row in rows(tmp_path, "SELECT * FROM missions")] == [mission.id]


def test_rebuild_replaces_a_damaged_index_and_keeps_the_damaged_file(tmp_path):
    run_plan_mission(make_service(tmp_path), tmp_path)
    (tmp_path / runindex.DATABASE).write_bytes(b"not a database " * 100)
    assert runindex.rebuild(tmp_path)["indexed"] == 1
    assert (tmp_path / (runindex.DATABASE + ".damaged")).exists()


def test_a_perception_rejection_in_the_journal_becomes_a_detection(tmp_path):
    class BadReply(MockExecutor):
        def classify(self, stop, labels):
            return "not JSON"

    mission = run_plan_mission(make_service(tmp_path, executor=BadReply), tmp_path)
    found = rows(tmp_path, "SELECT * FROM detections ORDER BY id")
    assert [(d["verdict"], d["reason_code"], d["label"]) for d in found] == [
        ("rejected", "CLASSIFY_SCHEMA_INVALID", None)] * 2
    assert all(d["photo_id"].startswith(mission.id) for d in found)


def agent_mission(service, tmp_path, number, x):
    """A finished agent mission that stored one landmark, with the photo as the robot writes it."""
    import numpy as np

    mission = service.create(f"find the blue barrel, run {number}")
    mission.goal = MissionGoal.from_names(["blue barrel"])
    mission.move(State.PLANNING)
    mission.move(State.APPROVING)
    service.approve(mission.id)
    folder = tmp_path / "agent_photos"
    folder.mkdir(exist_ok=True)
    photo = folder / f"blue_barrel_{number:04d}.png"
    frame = np.full((60, 80, 3), number, np.uint8)
    write_photo_record(photo, frame, box=(1, 2, 30, 40), label="blue barrel", identity="yes", pose=[0.5, -0.5])
    digest = hashlib.sha256(photo.read_bytes()).hexdigest()
    mission.landmarks = {"blue barrel": {"label": "blue barrel", "x": x, "y": -1.6, "photo": str(photo),
                                         "sha256": digest, "time": "10:00:00 UTC"}}
    mission.move(State.REPORTING)
    mission.move(State.DONE)
    service.active = None
    service.recorder.save(mission)
    time.sleep(0.01)  # the next mission starts later
    return mission, photo, digest


def test_confirmed_detections_of_a_label_across_the_last_runs_with_photos(tmp_path):
    service = make_service(tmp_path)
    missions = [agent_mission(service, tmp_path, number=n, x=0.1 * n) for n in (1, 2, 3)]
    run_plan_mission(service, tmp_path)  # the newest run saw no barrel
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        found = runindex.confirmed_detections(conn, "Blue Barrel", runs=3)
        assert runindex.confirmed_detections(conn, "yellow box", runs=10) == []
    assert [row["mission_id"] for row in found] == [missions[2][0].id, missions[1][0].id]
    newest = found[0]
    assert (newest["path_annotated"], newest["sha256"]) == (str(missions[2][1]), missions[2][2])
    assert newest["path_clean"].endswith("blue_barrel_0003_clean.png")
    assert (newest["pose_x"], newest["pose_y"]) == (0.5, -0.5)
    (landmark,) = rows(tmp_path, "SELECT * FROM landmarks")
    assert landmark["mission_id"] == missions[2][0].id and landmark["x"] == pytest.approx(0.3)
    (box,) = rows(tmp_path, "SELECT bbox FROM detections WHERE mission_id = ?", missions[0][0].id)
    assert json.loads(box["bbox"]) == [1, 2, 30, 40]


def test_the_latest_landmark_wins_after_a_rebuild_and_an_older_mission_saved_late(tmp_path):
    service = make_service(tmp_path)
    old, _photo, _digest = agent_mission(service, tmp_path, number=1, x=1.0)
    new, _photo, _digest = agent_mission(service, tmp_path, number=2, x=2.0)
    service.recorder.save(old)
    assert [row["mission_id"] for row in rows(tmp_path, "SELECT * FROM landmarks")] == [new.id]
    runindex.rebuild(tmp_path)
    assert [row["mission_id"] for row in rows(tmp_path, "SELECT * FROM landmarks")] == [new.id]


def test_the_landmark_file_is_mirrored_and_not_changed(tmp_path):
    store = LandmarkStore(tmp_path / runindex.LANDMARK_FILE)
    store.add(Landmark(name="dock", label="dock", x=-3.0, y=-1.0, photo="", sha256="", found_at=100.0))
    before = store.path.read_bytes()
    runindex.rebuild(tmp_path)
    assert [(row["name"], row["x"]) for row in rows(tmp_path, "SELECT * FROM landmarks")] == [("dock", -3.0)]
    assert store.path.read_bytes() == before


def test_stop_does_not_wait_for_a_locked_index(tmp_path):
    service = make_service(tmp_path)
    mission = service.create("check aisle A")
    service.plan(mission.id, list(ZONES), ZONES)
    service.approve(mission.id)
    holder = sqlite3.connect(tmp_path / runindex.DATABASE, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        started = time.monotonic()
        service.stop(mission.id)
        assert time.monotonic() - started < runindex.BUSY_SECONDS / 2
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    with service.recorder._lock:  # the background save has finished
        pass


def test_the_command_line_rebuilds_and_queries(tmp_path, capsys):
    agent_mission(make_service(tmp_path), tmp_path, number=1, x=1.0)
    assert runindex.main(["rebuild", "--store", str(tmp_path)]) == 0
    assert "indexed 1 missions" in capsys.readouterr().out
    assert runindex.main(["confirmed", "blue barrel", "--store", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)[0]["label"] == "blue barrel"
    assert runindex.main(["rebuild", "--store", str(tmp_path / "missing")]) == 2


def test_new_photos_never_take_the_name_of_an_old_one(tmp_path):
    assert last_photo_number(tmp_path) == 0
    for name in ("blue_barrel_0007.png", "red_chair_0012_clean.png", "stop1.png", "notes.png"):
        (tmp_path / name).write_bytes(b"x")
    assert last_photo_number(tmp_path) == 12
    assert unused_path(tmp_path, "stop2").name == "stop2.png"
    assert unused_path(tmp_path, "stop1").name == "stop1_2.png"


def benchmark_result(statuses=("done", "wrong_position", "done"), errors=(0.2, 0.3), missions=("m1", "m2", "m3")):
    scenario = {"id": "blue-barrel-near", "trials_run": len(statuses), "successes": list(statuses).count("done"),
                "median_seconds": 60.0, "median_steps": 5, "statuses": list(statuses),
                "position_error_m": list(errors), "reasons": ["stored position 0.9 m from the truth"],
                "missions": list(missions)}
    meta = {"runner": "benchmark_live.py (gateway path)", "started_utc": "2026-12-05T10:00:00+00:00",
            "scenarios_sha256": "a" * 64, "spec_version": 2, "trials_per_scenario": 3, "pass_error_m": 0.5}
    return json.dumps({"meta": meta, "scenarios": [scenario]})


def test_a_benchmark_result_is_kept_as_a_file_and_indexed_by_trial(tmp_path):
    runindex.add_benchmark(tmp_path, "benchmark-live-1.json", benchmark_result())
    assert (tmp_path / runindex.BENCHMARKS / "benchmark-live-1.json").read_text() == benchmark_result()
    trials = rows(tmp_path, "SELECT * FROM benchmark_trials ORDER BY number")
    assert [(t["mission_id"], t["status"], t["position_error_m"]) for t in trials] == [
        ("m1", "done", 0.2), ("m2", "wrong_position", None), ("m3", "done", 0.3)]
    assert trials[1]["reason"] == "stored position 0.9 m from the truth" and trials[0]["reason"] is None
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        (run,) = runindex.benchmark_runs(conn)
    assert (run["successes"], run["trials"], run["scenarios"]) == (2, 3, 1)


def test_the_same_result_written_again_replaces_its_rows_and_a_rebuild_keeps_them(tmp_path):
    runindex.add_benchmark(tmp_path, "b.json", benchmark_result(statuses=("done",), errors=(0.2,), missions=("m1",)))
    runindex.add_benchmark(tmp_path, "b.json", benchmark_result())  # written again after a later trial
    assert len(rows(tmp_path, "SELECT * FROM benchmark_trials")) == 3
    live = dump(tmp_path)
    assert runindex.rebuild(tmp_path) == {"indexed": 0, "benchmarks": 1, "camera_checks": 0,
                                              "recordings": 0, "skipped": []}
    assert dump(tmp_path) == live


def test_a_result_without_missions_or_with_missing_errors_is_indexed_without_them(tmp_path):
    report = json.loads(benchmark_result(errors=(0.2,)))
    del report["scenarios"][0]["missions"]
    runindex.add_benchmark(tmp_path, "benchmark-old.json", json.dumps(report))
    trials = rows(tmp_path, "SELECT * FROM benchmark_trials")
    assert {(t["mission_id"], t["position_error_m"]) for t in trials} == {(None, None)}


@pytest.mark.parametrize("name, text", [
    ("../outside.json", benchmark_result()), (".hidden.json", benchmark_result()), ("b.txt", benchmark_result()),
    ("b.json", "not JSON"), ("b.json", "[1, 2]"), ("b.json", '{"meta": {}, "scenarios": []}'),
])
def test_what_is_not_a_benchmark_result_is_refused_and_not_kept(tmp_path, name, text):
    store = tmp_path / "store"
    store.mkdir()
    with pytest.raises(ValueError):
        runindex.add_benchmark(store, name, text)
    assert list(tmp_path.rglob("*")) == [store]


def test_an_index_of_the_first_version_gets_the_benchmark_tables(tmp_path):
    with contextlib.closing(sqlite3.connect(tmp_path / runindex.DATABASE)) as conn:
        conn.executescript("CREATE TABLE missions (id TEXT PRIMARY KEY, started_at TEXT); PRAGMA user_version = 1")
    runindex.add_benchmark(tmp_path, "b.json", benchmark_result())
    assert len(rows(tmp_path, "SELECT * FROM benchmark_trials")) == 3


def test_the_command_line_adds_and_lists_benchmarks(tmp_path, capsys):
    result = tmp_path / "result.json"
    result.write_text(benchmark_result(), encoding="utf-8")
    assert runindex.main(["add-benchmark", "b.json", str(result), "--store", str(tmp_path)]) == 0
    capsys.readouterr()
    assert runindex.main(["benchmarks", "--store", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "b.json"
    result.write_text("{}", encoding="utf-8")
    assert runindex.main(["add-benchmark", "c.json", str(result), "--store", str(tmp_path)]) == 1


# --- the start check of the camera (34-C.2) ---------------------------------------------------------------------

def camera_record(passed=True, stamp="2026-12-12T20:00:00Z", code=""):
    return {"checked_at": stamp, "passed": passed, "code": code, "floor_verified": True,
            "floor": {"height_m": 0.004, "pitch_deg": 0.01, "roll_deg": -0.02, "inliers": 5000, "points": 9000},
            "problems": [] if passed else [{"code": code, "what": "mount z", "measured": 0.05, "expected": 0.0,
                                            "tolerance": 0.02, "unit": "m off"}]}


def test_a_camera_check_is_kept_and_indexed_with_its_numbers(tmp_path):
    name = runindex.add_camera_check(tmp_path, camera_record())
    assert name == "check_20261212T200000Z.json" and (tmp_path / "camera_checks" / name).is_file()
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        (row,) = runindex.camera_checks(conn)
    assert row["passed"] is True and row["reason_code"] is None and row["floor_verified"] is True
    assert row["floor_height_m"] == 0.004 and row["problems"] == []


def test_a_failed_camera_check_keeps_its_reason_code_and_problems(tmp_path):
    runindex.add_camera_check(tmp_path, camera_record(passed=False, code="CAMERA_EXTRINSICS_MISMATCH"))
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        (row,) = runindex.camera_checks(conn)
    assert row["passed"] is False and row["reason_code"] == "CAMERA_EXTRINSICS_MISMATCH"
    assert row["problems"][0]["measured"] == 0.05


def test_the_same_camera_check_twice_is_one_row_and_newest_comes_first(tmp_path):
    runindex.add_camera_check(tmp_path, camera_record(stamp="2026-12-12T20:00:00Z"))
    runindex.add_camera_check(tmp_path, camera_record(stamp="2026-12-12T20:00:00Z"))
    runindex.add_camera_check(tmp_path, camera_record(stamp="2026-12-13T08:00:00Z"))
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        assert [r["checked_at"] for r in runindex.camera_checks(conn)] == [
            "2026-12-13T08:00:00Z", "2026-12-12T20:00:00Z"]


def test_something_that_is_not_a_camera_check_is_not_kept(tmp_path):
    with pytest.raises(ValueError, match="not a camera check"):
        runindex.add_camera_check(tmp_path, {"passed": True})
    assert not (tmp_path / "camera_checks").exists()


def test_the_index_is_made_again_from_the_camera_check_files(tmp_path):
    runindex.add_camera_check(tmp_path, camera_record())
    (tmp_path / runindex.DATABASE).unlink()
    assert runindex.rebuild(tmp_path) == {"indexed": 0, "benchmarks": 0, "camera_checks": 1,
                                          "recordings": 0, "skipped": []}
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        assert len(runindex.camera_checks(conn)) == 1


def test_a_damaged_camera_check_file_is_skipped_and_the_others_are_indexed(tmp_path):
    runindex.add_camera_check(tmp_path, camera_record())
    (tmp_path / "camera_checks" / "check_bad.json").write_text("{")
    result = runindex.rebuild(tmp_path)
    assert result["camera_checks"] == 1 and len(result["skipped"]) == 1


def test_the_command_line_lists_the_camera_checks(tmp_path, capsys):
    runindex.add_camera_check(tmp_path, camera_record())
    assert runindex.main(["camera-checks", "--store", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)[0]["checked_at"] == "2026-12-12T20:00:00Z"
