"""The measures of the controller comparison (plan 32-C.3): each is checked against a case worked out by hand."""
import math

import pytest

from vlm_nav import controller_metrics as m


def test_distance_to_a_path_is_to_the_nearest_segment_not_the_nearest_vertex():
    path = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0)]
    assert m.distance_to_path((2.0, 1.0), path) == pytest.approx(1.0)  # above the middle of the first segment
    assert m.distance_to_path((5.0, 2.0), path) == pytest.approx(1.0)  # beside the second
    assert m.distance_to_path((-1.0, 0.0), path) == pytest.approx(1.0)  # before the start: to the first point
    assert m.distance_to_path((1.0, 1.0), [(0.0, 0.0)]) == pytest.approx(math.sqrt(2))
    assert m.distance_to_path((1.0, 1.0), []) is None


def test_tracking_error_summarizes_the_true_positions():
    path = [(0.0, 0.0), (10.0, 0.0)]
    result = m.tracking_error(path, [(1.0, 0.0), (2.0, 0.2), (3.0, -0.4), (4.0, 0.0)])
    assert result["mean"] == pytest.approx(0.15) and result["max"] == pytest.approx(0.4) and result["n"] == 4
    assert m.tracking_error(path, []) is None and m.tracking_error([], [(0.0, 0.0)]) is None


def test_constant_speed_has_no_acceleration_or_jerk():
    times = [i * 0.1 for i in range(20)]
    result = m.smoothness(times, [0.2] * 20, [0.0] * 20)
    assert result["linear_accel_rms"] == pytest.approx(0.0) and result["linear_jerk_rms"] == pytest.approx(0.0)
    assert result["turn_reversals"] == 0


def test_a_steady_ramp_has_acceleration_but_no_jerk():
    times = [i * 0.1 for i in range(20)]
    result = m.smoothness(times, [0.4 * t for t in times], [0.0] * 20)
    assert result["linear_accel_rms"] == pytest.approx(0.4)
    assert abs(result["linear_jerk_rms"]) < 1e-9


def test_a_speed_that_jumps_has_jerk():
    times = [0.0, 0.1, 0.2, 0.3, 0.4]
    result = m.smoothness(times, [0.0, 0.0, 0.2, 0.2, 0.2], [0.0] * 5)
    assert result["linear_jerk_rms"] > 10 and result["linear_accel_rms"] > 0.5


def test_turn_reversals_count_sign_changes_and_ignore_noise_around_zero():
    assert m.turn_reversals([0.3, 0.3, -0.3, -0.3, 0.3]) == 2
    assert m.turn_reversals([0.3, 0.01, -0.02, 0.3, 0.3]) == 0  # the small values are not turns
    assert m.turn_reversals([]) == 0


def test_too_few_or_mismatched_samples_give_none():
    assert m.smoothness([0.0, 0.1], [0.0, 0.1], [0.0, 0.0]) is None
    assert m.smoothness([0.0, 0.1, 0.2], [0.0, 0.1], [0.0, 0.0, 0.0]) is None


def test_clearance_is_the_smallest_real_range():
    assert m.clearance([2.0, 0.8, float("inf"), 0.0, None, 1.1]) == pytest.approx(0.8)  # inf, 0 and None are no return
    assert m.clearance([]) is None


def drive(ok=True, seconds=30.0, mean=0.05, close=1.0, reversals=2, within=None):
    return {"succeeded": ok, "within_tolerance": ok if within is None else within, "seconds": seconds,
            "tracking": {"mean": mean, "max": mean * 3}, "clearance_m": close,
            "smoothness": {"linear_accel_rms": 0.1, "angular_accel_rms": 0.2, "linear_jerk_rms": 0.5,
                           "turn_reversals": reversals}}


def test_the_summary_times_only_the_successes_and_counts_the_rest():
    summary = m.summarize([drive(seconds=20.0), drive(seconds=40.0), drive(ok=False, seconds=5.0, within=True),
                           {"invalid": "RuntimeError: x"}])
    assert (summary["drives"], summary["invalid"], summary["succeeded"], summary["within_tolerance"]) == (3, 1, 2, 3)
    assert summary["seconds_mean"] == pytest.approx(30.0)  # not 21.7: the give-up at 5 s is not a fast drive
    assert summary["tracking_max_m"] == pytest.approx(0.15) and summary["clearance_min_m"] == pytest.approx(1.0)


def test_an_empty_summary_does_not_crash_and_the_table_shows_dashes():
    empty = m.summarize([])
    assert empty["drives"] == 0 and empty["seconds_mean"] is None
    text = m.table({"rpp": empty, "dwb": m.summarize([drive()])})
    assert "| | rpp | dwb |" in text and "| Nav2 reported success | 0 of 0 | 1 of 1 |" in text
    assert "| Time, mean of the successes (s) | - | 30.0 |" in text
