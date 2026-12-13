"""SQLite index of runs, so that results can be searched and compared (plan section 20; standard library only).

The files stay the record of truth: the mission records (`records/<id>.json`, written by run_record), the journal,
the photos, the benchmark results (`benchmarks/<name>.json`), and a landmark file when there is one. This index is
made from them and can be rebuilt at any time:

    python3 -m vlm_nav.runindex rebuild [--store /data]
    python3 -m vlm_nav.runindex confirmed "blue barrel" [--runs 10] [--store /data]
    python3 -m vlm_nav.runindex add-benchmark <name>.json <file, or - for standard input> [--store /data]
    python3 -m vlm_nav.runindex benchmarks [--store /data]
"""

import argparse
import contextlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from vlm_nav.observability import Journal
from vlm_nav.reasons import CLASSIFY_SCHEMA_INVALID, DEPTH_INVALID, IMAGE_STALE, TASK_RELATION_AMBIGUOUS

DATABASE = "runs.sqlite"
RECORDS = "records"
LANDMARK_FILE = "landmarks.json"  # written by memory.LandmarkStore, where one is used
BENCHMARKS = "benchmarks"
CAMERA_CHECKS = "camera_checks"  # one JSON file per start check (plan 34-C.2)
RECORDINGS = "recordings"  # one JSON file per MCAP recording of a run (plan 29-B.2); the .mcap is in mcap/
BENCHMARK_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.json$")  # a plain file name, no folder
SCHEMA_VERSION = 4  # 2: the benchmark tables; 3: the camera checks; 4: the MCAP recordings
BUSY_SECONDS = 2.0  # a mission waits no longer than this for a locked index
NONE = 0  # fewest runs a query can ask for
# Journal rejections that are about something the robot saw. Other rejections (a bad goal, a refused PIN) are not.
DETECTION_CODES = frozenset({CLASSIFY_SCHEMA_INVALID, DEPTH_INVALID, IMAGE_STALE, TASK_RELATION_AMBIGUOUS})

TABLES = ("missions", "stops", "photos", "detections", "landmarks",
          "benchmarks", "benchmark_scenarios", "benchmark_trials", "camera_checks", "recordings")
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS missions (
        id TEXT PRIMARY KEY, text TEXT NOT NULL, mode TEXT, status TEXT NOT NULL,
        created_at TEXT, started_at TEXT, finished_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS stops (
        id TEXT PRIMARY KEY, mission_id TEXT NOT NULL, number INTEGER NOT NULL, x REAL, y REAL, yaw REAL,
        reason TEXT, outcome TEXT)""",
    """CREATE TABLE IF NOT EXISTS photos (
        id TEXT PRIMARY KEY, mission_id TEXT NOT NULL, stop_id TEXT, path_clean TEXT, path_annotated TEXT,
        sha256 TEXT, taken_at TEXT, pose_x REAL, pose_y REAL)""",
    """CREATE TABLE IF NOT EXISTS detections (
        id TEXT PRIMARY KEY, mission_id TEXT NOT NULL, photo_id TEXT, label TEXT, bbox TEXT, depth_m REAL,
        verdict TEXT NOT NULL CHECK (verdict IN ('confirmed', 'unverified', 'rejected')), reason_code TEXT)""",
    """CREATE TABLE IF NOT EXISTS landmarks (
        name TEXT PRIMARY KEY, label TEXT NOT NULL, x REAL, y REAL, photo_id TEXT, mission_id TEXT,
        found_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS benchmarks (
        id TEXT PRIMARY KEY, runner TEXT, started_at TEXT, scenarios_sha256 TEXT, spec_version INTEGER,
        trials_per_scenario INTEGER, pass_error_m REAL)""",
    """CREATE TABLE IF NOT EXISTS benchmark_scenarios (
        id TEXT PRIMARY KEY, benchmark_id TEXT NOT NULL, scenario TEXT NOT NULL, trials_run INTEGER NOT NULL,
        successes INTEGER NOT NULL, median_seconds REAL, median_steps REAL)""",
    """CREATE TABLE IF NOT EXISTS benchmark_trials (
        id TEXT PRIMARY KEY, benchmark_id TEXT NOT NULL, scenario TEXT NOT NULL, number INTEGER NOT NULL,
        mission_id TEXT, status TEXT NOT NULL, position_error_m REAL, reason TEXT)""",
    """CREATE TABLE IF NOT EXISTS camera_checks (
        id TEXT PRIMARY KEY, checked_at TEXT, passed INTEGER NOT NULL, reason_code TEXT, floor_verified INTEGER,
        floor_height_m REAL, floor_pitch_deg REAL, floor_roll_deg REAL, problems TEXT)""",
    "CREATE INDEX IF NOT EXISTS camera_checks_at ON camera_checks (checked_at)",
    """CREATE TABLE IF NOT EXISTS recordings (
        id TEXT PRIMARY KEY, mission_id TEXT, path TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER,
        started_at TEXT, ended_at TEXT, topics TEXT)""",
    "CREATE INDEX IF NOT EXISTS recordings_mission ON recordings (mission_id)",
    "CREATE INDEX IF NOT EXISTS detections_label ON detections (label, verdict)",
    "CREATE INDEX IF NOT EXISTS detections_mission ON detections (mission_id)",
    "CREATE INDEX IF NOT EXISTS missions_started ON missions (started_at)",
)


@contextlib.contextmanager
def connect(path):
    """A connection with the schema in place (created on first use). Changes are made in explicit transactions."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=BUSY_SECONDS, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        # The index can be made again from the files, so a commit need not wait for the disk. With a write-ahead
        # log a power cut can lose the newest rows but does not damage the file, and readers do not block the writer.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:  # first use only
            for statement in SCHEMA:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        yield conn
    finally:
        conn.close()


@contextlib.contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _insert(conn, table, **row):
    names = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values()))


def _store_landmark(conn, name, label, x, y, photo_id, mission_id, found_at):
    """One row per name: the latest finding wins, whatever order the missions are indexed in."""
    conn.execute(
        """INSERT INTO landmarks (name, label, x, y, photo_id, mission_id, found_at) VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (name) DO UPDATE SET label = excluded.label, x = excluded.x, y = excluded.y,
               photo_id = excluded.photo_id, mission_id = excluded.mission_id, found_at = excluded.found_at
           WHERE excluded.found_at >= landmarks.found_at""",
        (name, label, x, y, photo_id, mission_id, found_at),
    )


def index_mission(conn, record, journal_entries=()):
    """Replace every row of one mission with what its record and journal say. Call inside a transaction."""
    mission = record["id"]
    for table in ("stops", "photos", "detections"):
        conn.execute(f"DELETE FROM {table} WHERE mission_id = ?", (mission,))
    conn.execute("DELETE FROM missions WHERE id = ?", (mission,))
    _insert(conn, "missions", id=mission, text=record["text"], mode=record["mode"], status=record["status"],
            created_at=record["created_at"], started_at=record["started_at"], finished_at=record["finished_at"])
    stop_of_photo = {}
    for stop in record["stops"]:
        stop_id = f"{mission}:{stop['n']}"
        _insert(conn, "stops", id=stop_id, mission_id=mission, number=stop["n"], x=stop["x"], y=stop["y"],
                yaw=stop["yaw"], reason=stop["reason"], outcome=stop["outcome"])
        if stop["photo"]:
            stop_of_photo[stop["photo"]] = stop_id
    photo_ids = {}
    for number, (key, photo) in enumerate(sorted(record["photos"].items()), start=1):
        photo_ids[key] = f"{mission}:p{number}"
        pose = photo["pose"] or (None, None)
        _insert(conn, "photos", id=photo_ids[key], mission_id=mission, stop_id=stop_of_photo.get(key),
                path_clean=photo["path_clean"], path_annotated=photo["path_annotated"], sha256=photo["sha256"],
                taken_at=photo["taken_at"], pose_x=pose[0], pose_y=pose[1])
    detections = []
    for stop in record["stops"]:
        for finding in stop["findings"]:
            detections.append((photo_ids.get(stop["photo"]), finding["label"], None, finding["verdict"], None))
    for landmark in record["landmarks"]:
        photo = record["photos"].get(landmark["photo"]) or {}
        box = None if photo.get("box") is None else json.dumps(photo["box"])
        # The agent stores a landmark only for a sighting that passed its checks.
        detections.append((photo_ids.get(landmark["photo"]), landmark["label"], box, "confirmed", None))
        found_at = photo.get("taken_at") or record["finished_at"] or record["created_at"] or ""
        _store_landmark(conn, landmark["name"], label=landmark["label"], x=landmark["x"], y=landmark["y"],
                        photo_id=photo_ids.get(landmark["photo"]), mission_id=mission, found_at=found_at)
    photo_of_stop = {stop["n"]: photo_ids.get(stop["photo"]) for stop in record["stops"]}
    for entry in journal_entries:
        if entry.get("decision") == "rejected" and entry.get("reason") in DETECTION_CODES:
            stop_number = (entry.get("detail") or {}).get("stop_id")
            detections.append((photo_of_stop.get(stop_number), None, None, "rejected", entry["reason"]))
    for number, (photo_id, label, box, verdict, code) in enumerate(detections, start=1):
        # depth_m stays empty: no file of a run records the depth of a detection yet.
        _insert(conn, "detections", id=f"{mission}:d{number}", mission_id=mission, photo_id=photo_id, label=label,
                bbox=box, depth_m=None, verdict=verdict, reason_code=code)


def index_landmark_file(conn, path):
    """Mirror a LandmarkStore JSON file into `landmarks`. The file stays the source. Call inside a transaction."""
    import datetime

    for item in json.loads(Path(path).read_text(encoding="utf-8")):
        found = datetime.datetime.fromtimestamp(item["found_at"], datetime.timezone.utc).isoformat()
        _store_landmark(conn, item["name"], label=item["label"], x=item["x"], y=item["y"], photo_id=None,
                        mission_id=None, found_at=found)


def index_benchmark(conn, name, report):
    """Replace the rows of one benchmark result (the JSON of benchmark_live.py or benchmark.py).
    Call inside a transaction."""
    conn.execute("DELETE FROM benchmarks WHERE id = ?", (name,))
    for table in ("benchmark_scenarios", "benchmark_trials"):
        conn.execute(f"DELETE FROM {table} WHERE benchmark_id = ?", (name,))
    meta = report["meta"]
    _insert(conn, "benchmarks", id=name, runner=meta.get("runner", "benchmark.py"), started_at=meta["started_utc"],
            scenarios_sha256=meta.get("scenarios_sha256"), spec_version=meta.get("spec_version"),
            trials_per_scenario=meta.get("trials_per_scenario"), pass_error_m=meta.get("pass_error_m"))
    for scenario in report["scenarios"]:
        key = f"{name}:{scenario['id']}"
        _insert(conn, "benchmark_scenarios", id=key, benchmark_id=name, scenario=scenario["id"],
                trials_run=scenario["trials_run"], successes=scenario["successes"],
                median_seconds=scenario.get("median_seconds"), median_steps=scenario.get("median_steps"))
        statuses = scenario["statuses"]
        missions = scenario.get("missions") or [None] * len(statuses)
        # The file lists errors for the trials that passed, and reasons for the others, each in trial order.
        errors, reasons = list(scenario.get("position_error_m") or []), list(scenario.get("reasons") or [])
        if len(errors) != statuses.count("done"):
            errors = []  # not every passed trial has one: which is which cannot be told
        errors.reverse()
        reasons.reverse()
        for number, status in enumerate(statuses, start=1):
            passed = status == "done"
            _insert(conn, "benchmark_trials", id=f"{key}:{number}", benchmark_id=name, scenario=scenario["id"],
                    number=number, mission_id=missions[number - 1], status=status,
                    position_error_m=errors.pop() if passed and errors else None,
                    reason=reasons.pop() if not passed and reasons else None)


def index_camera_check(conn, name, record):
    """Replace the row of one start check of the camera (the dict camera_check.run_check made). Call inside a
    transaction."""
    conn.execute("DELETE FROM camera_checks WHERE id = ?", (name,))
    floor = record.get("floor") or {}
    _insert(conn, "camera_checks", id=name, checked_at=record["checked_at"], passed=int(bool(record["passed"])),
            reason_code=record.get("code") or None, floor_verified=int(bool(record.get("floor_verified"))),
            floor_height_m=floor.get("height_m"), floor_pitch_deg=floor.get("pitch_deg"),
            floor_roll_deg=floor.get("roll_deg"), problems=json.dumps(record.get("problems") or []))


def camera_check_name(record):
    """The file name of a check: its time, so the same check seen twice is one file."""
    stamp = re.sub(r"[^0-9A-Za-z]", "", str(record["checked_at"]))
    return f"check_{stamp}.json"


def add_camera_check(store, record):
    """Keep a start check of the camera in the store and index it. The same check again replaces itself.

    Raises ValueError for something that is not a check result; then nothing is written. Returns the file name."""
    try:
        name = camera_check_name(record)
        with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as trial:
            for statement in SCHEMA:
                trial.execute(statement)
            index_camera_check(trial, name, record)
    except (KeyError, TypeError, AttributeError, sqlite3.Error) as error:
        raise ValueError(f"not a camera check: {type(error).__name__}: {error}") from None
    folder = Path(store) / CAMERA_CHECKS
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (name + ".tmp")
    temp.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    os.replace(temp, folder / name)
    with connect(Path(store) / DATABASE) as conn, transaction(conn):
        index_camera_check(conn, name, record)
    return name


def camera_checks(conn):
    """Every indexed start check, newest first."""
    rows = conn.execute("SELECT * FROM camera_checks ORDER BY checked_at DESC, id DESC")
    found = []
    for row in rows:
        entry = dict(row)
        entry["passed"], entry["floor_verified"] = bool(entry["passed"]), bool(entry["floor_verified"])
        entry["problems"] = json.loads(entry["problems"] or "[]")
        found.append(entry)
    return found


def index_recording(conn, name, record):
    """Replace the row of one MCAP recording (the sidecar dict of run_recording). Call inside a transaction."""
    conn.execute("DELETE FROM recordings WHERE id = ?", (name,))
    _insert(conn, "recordings", id=name, mission_id=record.get("mission_id"), path=record["path"],
            sha256=record["sha256"], bytes=record.get("bytes"), started_at=record.get("started_at"),
            ended_at=record.get("ended_at"), topics=json.dumps(record.get("topics") or []))


def add_recording(store, record):
    """Keep the sidecar of a recording in the store and index it. Raises ValueError for something that is not one."""
    try:
        name = re.sub(r"[^0-9A-Za-z_.-]", "", str(record["name"])) + ".json"
        with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as trial:
            for statement in SCHEMA:
                trial.execute(statement)
            index_recording(trial, name, record)
    except (KeyError, TypeError, AttributeError, sqlite3.Error) as error:
        raise ValueError(f"not a recording: {type(error).__name__}: {error}") from None
    folder = Path(store) / RECORDINGS
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (name + ".tmp")
    temp.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    os.replace(temp, folder / name)
    with connect(Path(store) / DATABASE) as conn, transaction(conn):
        index_recording(conn, name, record)
    return name


def recordings(conn, mission_id=None):
    """Every indexed recording, newest first, or those of one mission."""
    where, args = ("WHERE mission_id = ?", (mission_id,)) if mission_id else ("", ())
    rows = conn.execute(f"SELECT * FROM recordings {where} ORDER BY started_at DESC, id DESC", args)
    found = []
    for row in rows:
        entry = dict(row)
        entry["topics"] = json.loads(entry["topics"] or "[]")
        found.append(entry)
    return found


def verify_recording(store, entry):
    """True when the file the index points at is there and still has the SHA-256 the index holds."""
    path = Path(store) / entry["path"]
    if not path.is_file():
        return False
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest() == entry["sha256"]


def add_benchmark(store, name, text):
    """Keep a benchmark result in the store, then index it. The same name again replaces the earlier result.

    Raises ValueError for a name or a text that is not a benchmark result; then nothing is written.
    """
    if not BENCHMARK_NAME.match(name or ""):
        raise ValueError(f"not a result file name: {name!r}")
    try:
        report = json.loads(text)
        with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as trial:
            for statement in SCHEMA:
                trial.execute(statement)
            index_benchmark(trial, name, report)  # a file that cannot be indexed is not kept
    except (KeyError, TypeError, IndexError, AttributeError, sqlite3.Error) as error:
        raise ValueError(f"not a benchmark result: {type(error).__name__}: {error}") from None
    folder = Path(store) / BENCHMARKS
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / (name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, folder / name)
    with connect(Path(store) / DATABASE) as conn, transaction(conn):
        index_benchmark(conn, name, report)


def benchmark_runs(conn):
    """Every indexed benchmark result, newest first, with its passed and run trials."""
    rows = conn.execute(
        """SELECT b.id, b.runner, b.started_at, b.scenarios_sha256, COUNT(s.id) AS scenarios,
                  SUM(s.successes) AS successes, SUM(s.trials_run) AS trials
           FROM benchmarks AS b LEFT JOIN benchmark_scenarios AS s ON s.benchmark_id = b.id
           GROUP BY b.id ORDER BY b.started_at DESC, b.id DESC"""
    )
    return [dict(row) for row in rows]


def _usable(path):
    try:
        with contextlib.closing(sqlite3.connect(path, timeout=BUSY_SECONDS)) as conn:
            return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except sqlite3.OperationalError:
        raise  # locked or not readable: the file itself may be fine, so it is left alone
    except sqlite3.DatabaseError:
        return False


def rebuild(store):
    """Make the index again from the files. No mission file is changed; running it twice gives the same rows.

    A damaged index file is renamed to `runs.sqlite.damaged`. Returns {"indexed": missions, "benchmarks": results,
    "skipped": [(file, why)]}.
    """
    store = Path(store)
    database = store / DATABASE
    if database.exists() and not _usable(database):
        for suffix in ("", "-wal", "-shm"):  # a log left behind must not be applied to the new file
            part = database.with_name(database.name + suffix)
            if part.exists():
                os.replace(part, database.with_name(database.name + ".damaged" + suffix))
    journal = Journal(store / "journal")
    indexed, benchmarks, checks, recorded, skipped = 0, 0, 0, 0, []

    def attempt(conn, path, work):
        conn.execute("SAVEPOINT one_file")
        try:
            work()
        except (OSError, ValueError, KeyError, TypeError, IndexError, sqlite3.IntegrityError) as error:
            conn.execute("ROLLBACK TO one_file")
            skipped.append((str(path), f"{type(error).__name__}: {error}"))
            return False
        finally:
            conn.execute("RELEASE one_file")
        return True

    def one_record(conn, path):
        record = json.loads(path.read_text(encoding="utf-8"))
        index_mission(conn, record, journal.read(record["id"]))

    with connect(database) as conn, transaction(conn):
        for table in TABLES:
            conn.execute(f"DELETE FROM {table}")
        for path in sorted((store / RECORDS).glob("*.json")):
            indexed += attempt(conn, path, lambda: one_record(conn, path))
        for path in sorted((store / BENCHMARKS).glob("*.json")):
            benchmarks += attempt(
                conn, path, lambda: index_benchmark(conn, path.name, json.loads(path.read_text(encoding="utf-8"))))
        for path in sorted((store / CAMERA_CHECKS).glob("*.json")):
            checks += attempt(
                conn, path, lambda: index_camera_check(conn, path.name, json.loads(path.read_text(encoding="utf-8"))))
        for path in sorted((store / RECORDINGS).glob("*.json")):
            recorded += attempt(
                conn, path, lambda: index_recording(conn, path.name, json.loads(path.read_text(encoding="utf-8"))))
        landmarks = store / LANDMARK_FILE
        if landmarks.exists():
            attempt(conn, landmarks, lambda: index_landmark_file(conn, landmarks))
    return {"indexed": indexed, "benchmarks": benchmarks, "camera_checks": checks, "recordings": recorded,
            "skipped": skipped}


def confirmed_detections(conn, label, runs=10):
    """Confirmed detections of `label` in the last `runs` missions that ran, newest first, with their photos."""
    rows = conn.execute(
        """SELECT m.id AS mission_id, m.started_at, m.status, d.label, p.path_annotated, p.path_clean, p.sha256,
                  p.taken_at, p.pose_x, p.pose_y
           FROM (SELECT * FROM missions WHERE started_at IS NOT NULL ORDER BY started_at DESC, id DESC LIMIT ?) AS m
           JOIN detections AS d ON d.mission_id = m.id
           LEFT JOIN photos AS p ON p.id = d.photo_id
           WHERE d.verdict = 'confirmed' AND d.label = ?
           ORDER BY m.started_at DESC, m.id DESC, d.id""",
        (max(int(runs), NONE), (label or "").strip().lower()),
    )
    return [dict(row) for row in rows]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--store", default=os.environ.get("MISSION_STORE", "data"), help="the mission store folder")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("rebuild", parents=[shared], help="make the index again from the files")
    query = commands.add_parser("confirmed", parents=[shared], help="confirmed detections of a label")
    query.add_argument("label")
    query.add_argument("--runs", type=int, default=10, help="how many of the last missions to search")
    add = commands.add_parser("add-benchmark", parents=[shared], help="keep and index a benchmark result file")
    add.add_argument("name", help="the file name it gets in the store")
    add.add_argument("file", help="the result file, or - to read standard input")
    commands.add_parser("benchmarks", parents=[shared], help="the indexed benchmark results, newest first")
    commands.add_parser("camera-checks", parents=[shared], help="the indexed start checks of the camera, newest first")
    listing = commands.add_parser("recordings", parents=[shared], help="the indexed MCAP recordings, newest first")
    listing.add_argument("--mission", help="only the recordings of this mission")
    args = parser.parse_args(argv)
    if not Path(args.store).is_dir():
        print(f"No mission store at {args.store}", file=sys.stderr)
        return 2
    if args.command == "rebuild":
        result = rebuild(args.store)
        print(f"indexed {result['indexed']} missions, {result['benchmarks']} benchmark results, "
              f"{result['camera_checks']} camera checks and {result['recordings']} recordings, "
              f"skipped {len(result['skipped'])} files")
        for path, why in result["skipped"]:
            print(f"skipped {path}: {why}")
        return 1 if result["skipped"] else 0
    if args.command == "add-benchmark":
        try:
            text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
            add_benchmark(args.store, args.name, text)
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"the benchmark result was not indexed: {error}", file=sys.stderr)
            return 1
        print(f"indexed {args.name}")
        return 0
    with connect(Path(args.store) / DATABASE) as conn:
        if args.command == "benchmarks":
            found = benchmark_runs(conn)
        elif args.command == "camera-checks":
            found = camera_checks(conn)
        elif args.command == "recordings":
            found = recordings(conn, args.mission)
        else:
            found = confirmed_detections(conn, args.label, runs=args.runs)
        print(json.dumps(found, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
