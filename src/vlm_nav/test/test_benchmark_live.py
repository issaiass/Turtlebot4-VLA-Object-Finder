"""The pure parts of scripts/runtime/benchmark_live.py: reading the stored position and classifying a trial."""
import json
import sys
from pathlib import Path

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
