"""Plan 29-B: one MCAP recording per agent run, its path and SHA-256 in the run index (no ROS needed)."""
import hashlib
import json
import os
import signal
import subprocess

import pytest

from vlm_nav import retention, runindex
from vlm_nav.mission_service import MissionService
from vlm_nav.run_recording import MCAP_FOLDER, TOPICS, RunRecording, sha256_file

DATA = b"MCAP0\r\n" + bytes(range(256)) * 40


class FakeRecorder:
    """Stands in for `ros2 bag record`: writes the file the real one writes when it is interrupted."""

    def __init__(self, command, writes=True, exits=None, hangs=False):
        self.command = command
        self.writes = writes
        self.returncode = exits
        self.hangs = hangs  # ignores SIGINT
        self.pid = 4242
        self.stopped = False
        self.output = command[command.index("--output") + 1]

    def receive(self, sig):
        if sig == signal.SIGKILL or not self.hangs:
            self.stopped = True

    def wait(self, timeout=None):
        if self.returncode is not None:
            return self.returncode
        if not self.stopped:
            raise subprocess.TimeoutExpired(cmd=self.command, timeout=timeout)
        if self.writes:
            os.makedirs(self.output, exist_ok=True)
            with open(os.path.join(self.output, "run_0.mcap"), "wb") as stream:
                stream.write(DATA)
        self.returncode = 0
        return 0


class Signals:
    def __init__(self, holder):
        self.sent = []
        self.holder = holder

    def __call__(self, pid, sig):
        self.sent.append((pid, sig))
        self.holder[0].receive(sig)


def make(tmp_path, recorder=None, **options):
    holder = []

    def launcher(command, **_):
        holder.append(FakeRecorder(command, **(recorder or {})))
        return holder[0]

    signals = Signals(holder)
    recording = RunRecording(tmp_path, "m-1", launcher=launcher, clock=lambda: 1_800_000_000.0, signal_group=signals,
                             start_seconds=0.01, stop_seconds=1.0, **options)
    return recording, holder, signals


def test_the_command_records_the_chosen_topics_to_mcap_in_the_store(tmp_path):
    recording, holder, _ = make(tmp_path)
    recording.start()
    command = holder[0].command
    assert command[:3] == ["ros2", "bag", "record"] and command[command.index("--storage") + 1] == "mcap"
    assert command[command.index("--topics") + 1:] == list(TOPICS)
    assert command[command.index("--output") + 1].startswith(str(tmp_path / MCAP_FOLDER / "m-1_"))
    for needed in ("/camera/color/image_raw", "/camera/aligned_depth/image_raw", "/odom", "/tf", "/map", "/plan"):
        assert needed in TOPICS  # plan 29-B.1


def test_stopping_hashes_the_file_and_indexes_it(tmp_path):
    recording, holder, signals = make(tmp_path)
    with recording:
        pass
    assert signals.sent == [(4242, signal.SIGINT)]
    record = recording.record
    assert record["sha256"] == hashlib.sha256(DATA).hexdigest() == sha256_file(tmp_path / record["path"])
    assert record["bytes"] == len(DATA) and record["mission_id"] == "m-1" and record["storage"] == "mcap"
    sidecar = json.loads((tmp_path / "recordings" / (record["name"] + ".json")).read_text())
    assert sidecar["sha256"] == record["sha256"]
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        (row,) = runindex.recordings(conn, "m-1")
    assert row["path"] == record["path"] and row["sha256"] == record["sha256"] and row["topics"] == list(TOPICS)
    assert runindex.verify_recording(tmp_path, row) is True


def test_a_changed_file_no_longer_verifies(tmp_path):
    recording, _, _ = make(tmp_path)
    with recording:
        pass
    (tmp_path / recording.record["path"]).write_bytes(DATA + b"x")
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        (row,) = runindex.recordings(conn)
    assert runindex.verify_recording(tmp_path, row) is False


def test_the_index_is_made_again_from_the_sidecar_files(tmp_path):
    recording, _, _ = make(tmp_path)
    with recording:
        pass
    (tmp_path / runindex.DATABASE).unlink()
    assert runindex.rebuild(tmp_path)["recordings"] == 1
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        assert len(runindex.recordings(conn)) == 1


def test_a_recorder_that_exits_at_once_is_reported_and_the_run_goes_on(tmp_path):
    recording, _, signals = make(tmp_path, recorder={"exits": 1})
    recording.start()
    assert "exited at once" in recording.error
    assert recording.stop() is None and signals.sent == []


def test_a_recorder_that_cannot_start_is_reported(tmp_path):
    def broken(command, **_):
        raise FileNotFoundError("ros2")

    recording = RunRecording(tmp_path, "m-1", launcher=broken, start_seconds=0.01)
    recording.start()
    assert "did not start" in recording.error and recording.stop() is None


def test_a_recorder_that_writes_nothing_is_reported_and_not_indexed(tmp_path):
    recording, _, _ = make(tmp_path, recorder={"writes": False})
    with recording:
        pass
    assert recording.record is None and "no MCAP file" in recording.error
    with runindex.connect(tmp_path / runindex.DATABASE) as conn:
        assert runindex.recordings(conn) == []


def test_a_recorder_that_will_not_stop_is_killed(tmp_path):
    recording, holder, signals = make(tmp_path, recorder={"hangs": True})
    recording.start()
    recording.stop()
    assert signals.sent[0][1] == signal.SIGINT and signals.sent[-1][1] == signal.SIGKILL
    assert "killed" in recording.error


def test_a_bad_record_is_refused_and_nothing_is_written(tmp_path):
    with pytest.raises(ValueError):
        runindex.add_recording(tmp_path, {"name": "x"})
    assert not (tmp_path / "recordings").exists()


def test_old_recordings_are_deleted_with_the_other_data(tmp_path):
    folder = tmp_path / MCAP_FOLDER / "m-1_old"
    folder.mkdir(parents=True)
    (folder / "run_0.mcap").write_bytes(DATA)
    (tmp_path / "recordings").mkdir()
    (tmp_path / "recordings" / "m-1_old.json").write_text("{}")
    fresh = tmp_path / MCAP_FOLDER / "m-2_new"
    fresh.mkdir()
    old = 1_000_000.0
    for path in (folder, tmp_path / "recordings" / "m-1_old.json"):
        os.utime(path, (old, old))
    removed = retention.purge(tmp_path, retention.STORE_FOLDERS, days=30, now=old + 40 * 86400)
    assert str(folder) in removed and not folder.exists() and fresh.exists()
    assert not (tmp_path / "recordings" / "m-1_old.json").exists()


class LogRecording:
    """What MissionService asks for: start, stop, error. Does not touch ROS or a file."""

    def __init__(self, fail_start=False, fail_stop=False):
        self.fail_start, self.fail_stop = fail_start, fail_stop
        self.started = self.stopped = False
        self.error = None

    def start(self):
        if self.fail_start:
            raise RuntimeError("no recorder here")
        self.started = True

    def stop(self):
        self.stopped = True
        if self.fail_stop:
            raise OSError("disk full")
        return {"path": "mcap/x/run_0.mcap", "sha256": "ab" * 32, "bytes": 10}


def run_with(tmp_path, recording):
    from test_agent_service import ZONES, GoalPlanner, agent_world
    from vlm_nav.mission import State

    service = MissionService(tmp_path, GoalPlanner(list(ZONES)), recording=lambda mission_id: recording)
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    service.run_agent(mission.id, agent_world(tmp_path), tmp_path / "reports")
    return mission, State


def kinds(mission):
    return [event.type for event in mission.log.since(0)]


def test_an_agent_run_is_recorded_and_the_mission_says_where(tmp_path):
    recording = LogRecording()
    mission, State = run_with(tmp_path, recording)
    assert recording.started and recording.stopped and mission.state is State.DONE
    assert "recording.saved" in kinds(mission) and "recording.failed" not in kinds(mission)


def test_a_recorder_that_fails_does_not_fail_the_mission(tmp_path):
    for recording in (LogRecording(fail_start=True), LogRecording(fail_stop=True)):
        mission, State = run_with(tmp_path, recording)
        assert mission.state is State.DONE
        assert "recording.failed" in kinds(mission)
