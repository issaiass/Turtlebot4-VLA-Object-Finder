"""Why a benchmark trial failed (plan task 28-G.7): scripts/runtime/failure_category.py."""
import sys
from pathlib import Path

import pytest

sys.path = [str(Path(__file__).resolve().parents[3] / "scripts" / "runtime")] + sys.path

import benchmark  # noqa: E402
import failure_category  # noqa: E402
import render_benchmark  # noqa: E402


def act(action, outcome):
    return {"type": "agent.decision", "payload": {"kind": "act", "text": f"{action}: {outcome}"}}


STOP = {"type": "mission.state", "payload": {"from": "running", "to": "paused", "cause": "operator stop"}}


def stop_sent(motion):
    return {"type": "agent.decision", "payload": {"kind": "stop_sent", "motion": motion, "text": "stop"}}


MOVED = act("search_step", "moved to a new viewpoint")
BLOCKED = act("search_step", "viewpoint unreachable")
LOOK = act("look", "no target in view")
BROKE = {"type": "agent.decision", "payload": {"kind": "error", "text": "Agent stopped with an error"}}


@pytest.mark.parametrize(
    "status, error_m, events, journal, expected",
    [
        ("done", 0.1, [], [], None),
        ("runner_error", None, [], [], "infrastructure"),
        ("not_started", None, [], [], "stuck"),
        ("paused", None, [MOVED, BLOCKED, LOOK, BLOCKED, act("rotate", "rotation failed")], [], "stuck"),
        ("paused", None, [BLOCKED, BLOCKED, MOVED, LOOK], [], "not_found"),
        ("paused", None, [BLOCKED, STOP, stop_sent(True)], [], "stop_during_motion"),
        ("paused", None, [MOVED, STOP, stop_sent(False)], [], "stopped"),
        ("paused", None, [MOVED, STOP], [], "stopped"),
        ("wrong_position", 0.9, [MOVED], [], "wrong_detection"),
        ("wrong_position", None, [MOVED], [], "wrong_detection"),
        ("paused", 2.0, [MOVED], [], "wrong_detection"),
        ("paused", 0.2, [MOVED, act("goto_zone", "navigation failed")], [], "unreachable_target"),
        ("paused", None, [act("goto_landmark", "navigation failed"), act("goto_zone", "arrived")], [], "not_found"),
        ("paused", None, [MOVED, act("look", "look failed: HTTP 500")], [], "sensor_or_model"),
        ("paused", None, [BROKE], [], "sensor_or_model"),
        ("running", None, [MOVED], [], "out_of_time"),
        ("paused", None, [MOVED], [{"detail": {"status": "budget"}}], "out_of_time"),
        ("paused", None, [MOVED, act("search_step", "no unexplored viewpoints left")], [], "not_found"),
    ],
)
def test_each_failure_gets_one_category(status, error_m, events, journal, expected):
    found = failure_category.categorize(
        status=status, error_m=error_m, pass_error_m=0.5, events=events, journal=journal
    )
    assert found == expected
    assert found is None or found in failure_category.CATEGORIES


def test_a_failed_trial_without_its_log_is_unknown_not_guessed(tmp_path):
    report = {
        "meta": {"pass_error_m": 0.5},
        "scenarios": [{
            "id": "a", "statuses": ["done", "paused", "not_started"], "missions": ["m1", "m2", None],
            "reasons": ["mission ended as paused", "the robot could not return home before the trial"],
        }],
    }
    rows = failure_category.categorize_report(report=report, debug_dir=tmp_path)
    assert [(row[1], row[2]) for row in rows] == [(2, "unknown"), (3, "stuck")]


def test_the_summary_counts_the_categories_and_the_table_shows_them():
    trials = [
        {"status": "done", "seconds": 1, "steps": 1, "position_error_m": 0.1, "category": None},
        {"status": "paused", "seconds": 1, "steps": 1, "position_error_m": None, "category": "stuck"},
        {"status": "paused", "seconds": 1, "steps": 1, "position_error_m": None, "category": "stuck"},
    ]
    row = benchmark.summarize({"id": "a", "instruction": "find a"}, trials)
    assert row["failures"] == {"stuck": 2}
    meta = {"scenarios_file": "s", "spec_version": 2, "scenarios_sha256": "0" * 64, "started_utc": "t",
            "trials_per_scenario": 3}
    text = render_benchmark.render({"meta": meta, "scenarios": [row]})
    assert "Failures by category: stuck 2." in text
