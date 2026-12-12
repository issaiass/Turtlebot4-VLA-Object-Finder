"""33-K.3: scoring of the marker correction runs. No ROS needed."""
import pytest

from vlm_nav import tag_report


def run(injected=0.58, control=0.58, seconds=1.6, final=(0.02, 0.01), stop="dock"):
    return {"stop": stop, "drift": [0.5, 0.3, 0.2], "error_injected_m_rad": [injected, 0.2],
            "control_end_m_rad": [control, 0.2], "live_seconds_to_goal_tolerance": seconds,
            "live_final_m_rad": list(final)}


def test_a_run_that_ends_under_the_tolerance_counts_as_corrected():
    s = tag_report.summarize([run(), run(seconds=2.4, final=(0.05, 0.02))])
    assert s["runs"] == 2 and s["corrected_within_tolerance"] == 2
    assert s["median_seconds"] == pytest.approx(expected=2.0) and s["max_seconds"] == 2.4


def test_a_run_that_never_got_under_the_tolerance_is_not_corrected_whatever_its_final_error():
    s = tag_report.summarize([run(seconds=None, final=(0.05, 0.0)), run()])
    assert s["corrected_within_tolerance"] == 1 and s["median_seconds"] == pytest.approx(expected=1.6)


def test_a_final_error_over_the_tolerance_is_not_corrected_even_if_it_was_under_once():
    assert tag_report.summarize([run(final=(0.3, 0.0))])["corrected_within_tolerance"] == 0


def test_the_control_counts_the_runs_where_the_drift_stayed():
    s = tag_report.summarize([run(control=0.58), run(control=0.1)])
    assert s["control_kept_drift"] == 1


def test_the_worst_final_errors_are_reported():
    s = tag_report.summarize([run(final=(0.02, 0.01)), run(final=(0.035, 0.07))])
    assert s["max_final_m"] == 0.035 and s["max_final_rad"] == 0.07


def test_the_report_has_a_row_per_run_and_says_when_the_time_was_not_reached():
    text = tag_report.render([run(), run(seconds=None, stop="aisle A")], generated="2026-12-12T00:00:00 UTC")
    assert text.count("| dock |") == 1 and "not reached" in text and "1 of 2" in text
    assert "(0.5, 0.3, 0.2)" in text
