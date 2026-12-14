"""The pure parts of scripts/runtime/benchmark_live.py: reading the stored position and classifying a trial."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path = [str(Path(__file__).resolve().parents[3] / "scripts" / "runtime")] + sys.path

import benchmark_live  # noqa: E402


def _decision(text):
    return json.dumps({"type": "agent.decision", "payload": {"text": text}})


def test_the_last_stored_position_of_the_target_is_returned():
    lines = [
        _decision("looking"),
        json.dumps({"type": "other", "payload": {}}),
        _decision("red chair in view at (1.5, -2.0)"),
        _decision("red chair in view at (-1.0, 4.4)"),
    ]
    position, decisions = benchmark_live.stored_position(event_lines=lines, name="red chair")
    assert position == (-1.0, 4.4)
    assert decisions == 3


def test_no_stored_position_when_the_target_was_never_stored():
    position, decisions = benchmark_live.stored_position(event_lines=[_decision("looking")], name="red chair")
    assert position is None
    assert decisions == 1


def test_a_close_stored_position_is_a_success():
    assert benchmark_live.classify(state="done", error_m=0.3, start_home_ok=True) == ("done", "")


def test_a_far_stored_position_is_wrong_position():
    status, _reason = benchmark_live.classify(state="done", error_m=2.0, start_home_ok=True)
    assert status == "wrong_position"


def test_a_trial_that_did_not_start_at_home_is_not_a_miss():
    status, _reason = benchmark_live.classify(state=None, error_m=None, start_home_ok=False)
    assert status == "not_started"


def test_a_paused_mission_keeps_its_state_as_the_status():
    status, _reason = benchmark_live.classify(state="paused", error_m=None, start_home_ok=True)
    assert status == "paused"


def test_latency_is_the_mean_per_request_between_two_readings():
    result = benchmark_live.latency(before={"calls": 10, "seconds": 20.0}, after={"calls": 14, "seconds": 26.0})
    assert result == {"vlm_calls": 4, "vlm_mean_s": 1.5}


def test_latency_is_unknown_without_readings_or_after_a_restart():
    unknown = {"vlm_calls": None, "vlm_mean_s": None}
    assert benchmark_live.latency(before=None, after={"calls": 1, "seconds": 1.0}) == unknown
    assert benchmark_live.latency(before={"calls": 5, "seconds": 5.0}, after={"calls": 1, "seconds": 1.0}) == unknown


class HomeGateway(benchmark_live.Gateway):
    """No network: the bridge and the compose calls are recorded."""

    def __init__(self, failures=0):
        self.calls, self.failures = [], failures

    def bridge(self, path, body=None, timeout=400):
        self.calls.append(path)
        if path == "/navigate" and self.failures:
            self.failures -= 1
            raise OSError("timed out")
        return {"ok": True, "x": -3.0, "y": -1.0}


def test_the_stop_flag_is_cleared_before_driving_home():
    gateway = HomeGateway()
    assert gateway.drive_home(home=(-3.0, -1.0))[0]
    assert gateway.calls[:2] == ["/clear_stop", "/navigate"]


def test_the_start_heading_is_turned_to_the_short_way_round_and_left_alone_when_not_asked():
    class Heading(HomeGateway):
        yaw = 170.0

        def bridge(self, path, body=None, timeout=400):
            self.calls.append((path, body))
            if path == "/rotate":
                self.yaw = (self.yaw + body["degrees"] + 180.0) % 360.0 - 180.0
            return {"ok": True, "x": -3.0, "y": -1.0, "yaw_deg": self.yaw}

    gateway = Heading()
    _ok, pose = gateway.go_home(home=(-3.0, -1.0), heading_deg=-170.0)
    assert [c for c in gateway.calls if c[0] == "/rotate"] == [("/rotate", {"degrees": 20.0})]  # 20, not -340
    assert pose["yaw_deg"] == -170.0
    untouched = Heading()
    untouched.go_home(home=(-3.0, -1.0))
    assert all(call[0] != "/rotate" for call in untouched.calls)


def test_a_drive_home_that_times_out_is_retried_and_then_reported():
    assert HomeGateway(failures=1).drive_home(home=(-3.0, -1.0))[0]
    stuck = HomeGateway(failures=benchmark_live.HOME_ATTEMPTS)
    assert stuck.drive_home(home=(-3.0, -1.0)) == (False, {})


def test_a_robot_that_cannot_get_home_gets_one_simulation_reset_which_is_recorded(tmp_path):
    class Stuck(HomeGateway):
        resets = 0

        def restart(self):
            pass

        def login(self):
            pass

        def model_stats(self):
            return None

        def reset_simulation(self):
            self.resets += 1

        def drive_home(self, home, heading_deg=None):
            return False, {}

    gateway = Stuck()
    scenario = {"instruction": "find it", "truth": {"name": "it", "x": 0.0, "y": 0.0}}
    trial = benchmark_live.run_trial(gateway=gateway, scenario=scenario, home=(-3.0, -1.0), debug_dir=tmp_path)
    assert (gateway.resets, trial["sim_reset"], trial["status"]) == (1, True, "not_started")


def test_the_result_file_is_given_to_the_run_index_in_the_gateway(tmp_path, monkeypatch):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        return subprocess.CompletedProcess(command, returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(benchmark_live.subprocess, "run", run)
    path = tmp_path / "benchmark-live-x.json"
    path.write_text("{}", encoding="utf-8")
    assert benchmark_live.publish_to_index(compose=str(tmp_path), path=path)
    ((command, options),) = calls
    assert command[-6:-2] == ["gateway", "bash", "-c", benchmark_live.INDEX_SCRIPT]
    assert command[-2:] == ["benchmark-live-x.json", ""] and options["input"] == b"{}"


@pytest.mark.parametrize("failure", [OSError("no docker"), subprocess.TimeoutExpired(cmd="docker", timeout=1), None])
def test_a_failure_of_the_index_does_not_stop_the_benchmark(tmp_path, monkeypatch, capsys, failure):
    def run(command, **options):
        if failure is not None:
            raise failure
        return subprocess.CompletedProcess(command, returncode=1, stdout=b"", stderr=b"gateway is not running")

    monkeypatch.setattr(benchmark_live.subprocess, "run", run)
    path = tmp_path / "r.json"
    path.write_text("{}", encoding="utf-8")
    assert not benchmark_live.publish_to_index(compose=str(tmp_path), path=path)
    assert "not in the run index" in capsys.readouterr().out

