"""33-F.2 and 33-F.3: scoring the position estimates against the truth (vlm_nav/fusion_compare.py)."""
import math

import pytest

from vlm_nav.fusion_compare import aligner, errors, render, render_freeze_runs, summarize, wrap


def moving(frame_rotation=0.0, offset=(0.0, 0.0), *, steps=21, bias=(0.0, 0.0), yaw_bias=0.0):
    """A straight walk along x, seen in a frame that is rotated and shifted. `bias` grows with distance."""
    rows = []
    for i in range(steps):
        x = i * 0.1
        c, s = math.cos(frame_rotation), math.sin(frame_rotation)
        rows.append(((c * x - s * 0.0 + offset[0] + bias[0] * x, s * x + c * 0.0 + offset[1] + bias[1] * x,
                      wrap(frame_rotation + yaw_bias * x)), (x, 0.0, 0.0)))
    return rows


def rows_from(estimates):
    """estimates: {"amcl": rows, "ekf": rows, "odom": rows, "truth": rows} of (pose, _) pairs, same length."""
    n = len(estimates["amcl"])
    return [{"t": i * 0.1, "phase": "drive", **{k: estimates[k][i][0] for k in estimates}} for i in range(n)]


def test_aligning_two_frames_at_one_instant_maps_later_poses_correctly():
    reference, other = (1.0, 2.0, 0.3), (-4.0, 5.0, 1.0)
    to_ref = aligner(reference, other)
    x, y, yaw = to_ref(other)
    assert (x, y) == pytest.approx(expected=(1.0, 2.0), abs=1e-9) and yaw == pytest.approx(expected=0.3, abs=1e-9)


def test_estimates_in_different_frames_with_no_drift_have_zero_error():
    base = moving()
    rows = rows_from({"amcl": base, "ekf": moving(),
                      "odom": moving(frame_rotation=-0.7, offset=(1.0, 9.0)),
                      "truth": moving(frame_rotation=2.5, offset=(-8.0, 4.0))})
    for entry in errors(rows):
        assert all(entry[name][0] == pytest.approx(expected=0.0, abs=1e-9) for name in ("amcl", "ekf", "odom"))


def test_a_drifting_estimate_shows_its_drift_and_the_others_do_not():
    rows = rows_from({"amcl": moving(), "ekf": moving(), "odom": moving(bias=(0.0, 0.1)), "truth": moving()})
    scored = summarize(errors(rows))
    assert scored["amcl"]["max_m"] == 0.0 and scored["ekf"]["max_m"] == 0.0
    assert scored["odom"]["end_m"] == pytest.approx(expected=0.2, abs=1e-3)  # 0.1 m per metre over 2 m


def test_a_heading_drift_is_reported_in_radians():
    rows = rows_from({"amcl": moving(), "ekf": moving(yaw_bias=0.1), "odom": moving(), "truth": moving()})
    assert summarize(errors(rows))["ekf"]["max_rad"] == pytest.approx(expected=0.2, abs=1e-3)


def test_rows_with_a_missing_pose_are_skipped_and_the_first_complete_row_anchors():
    rows = rows_from({"amcl": moving(), "ekf": moving(), "odom": moving(), "truth": moving()})
    rows[0]["ekf"] = None
    scored = errors(rows)
    assert len(scored) == len(rows) - 1 and scored[0]["t"] == rows[1]["t"]


def test_no_rows_gives_no_errors_and_no_summary():
    assert errors([]) == [] and summarize([]) == {}


def test_summaries_can_be_taken_per_phase():
    rows = rows_from({"amcl": moving(), "ekf": moving(), "odom": moving(bias=(0.0, 0.1)), "truth": moving()})
    for row in rows[10:]:
        row["phase"] = "frozen"
    scored = errors(rows)
    assert summarize(scored, phase="drive")["odom"]["n"] == 10 and summarize(scored, phase="frozen")["odom"]["n"] == 11
    assert summarize(scored, phase="frozen")["odom"]["mean_m"] > summarize(scored, phase="drive")["odom"]["mean_m"]
    assert summarize(scored, phase="nothing") == {}


def test_the_stale_pose_during_a_freeze_grows_with_distance_and_a_dead_reckoning_estimate_does_not():
    """The 33-F.3 shape: AMCL stops (its pose stays), the other estimates keep following the robot."""
    truth = moving()
    stale = [(truth[i if i < 8 else 8][0], None) for i in range(len(truth))]  # AMCL frozen after 0.8 m
    rows = rows_from({"amcl": stale, "ekf": moving(), "odom": moving(), "truth": truth})
    scored = summarize(errors(rows))
    assert scored["amcl"]["end_m"] == pytest.approx(expected=1.2, abs=1e-3)
    assert scored["ekf"]["end_m"] == 0.0


def test_the_table_has_a_row_per_estimator_and_a_section_per_phase():
    rows = rows_from({"amcl": moving(), "ekf": moving(), "odom": moving(), "truth": moving()})
    scored = errors(rows)
    report = {"meta": {"started_utc": "t", "rows": len(rows), "rate_hz": 10},
              "phases": {"drive": summarize(scored), "frozen": {}}}
    text = render(report)
    assert "### drive" in text and "### frozen" in text and "| ekf |" in text and "| odom |" in text


def test_the_freeze_table_has_a_row_per_run_and_a_dash_for_a_run_with_no_frozen_rows():
    rows = rows_from({"amcl": moving(), "ekf": moving(), "odom": moving(), "truth": moving()})
    for row in rows[5:]:
        row["phase"] = "frozen"
    summary = summarize(errors(rows), phase="frozen")
    text = render_freeze_runs([summary, {}])
    assert "| 1 | 0.0 | 0.0 | 0.0 |" in text and "| 2 | - | - | - |" in text


def test_the_ekf_is_not_aligned_so_a_stale_first_sample_does_not_become_a_constant_error():
    """2026-12-12: the EKF's first sample of a run lagged AMCL by 0.6 m, and aligning at that sample gave the EKF a
    0.6 m error for the whole run. The EKF is in the map frame like AMCL: it is compared as it is."""
    rows = rows_from({"amcl": moving(), "ekf": moving(), "odom": moving(), "truth": moving()})
    rows[0]["ekf"] = (rows[0]["ekf"][0], rows[0]["ekf"][1] - 0.6, rows[0]["ekf"][2])  # stale only at the first sample
    scored = errors(rows)
    assert scored[0]["ekf"][0] == pytest.approx(expected=0.6, abs=1e-9)
    assert all(e["ekf"][0] == pytest.approx(expected=0.0, abs=1e-9) for e in scored[1:])


def test_an_ekf_that_really_is_offset_in_the_map_frame_shows_the_offset():
    rows = rows_from({"amcl": moving(), "ekf": moving(offset=(0.0, 0.3)), "odom": moving(), "truth": moving()})
    assert summarize(errors(rows))["ekf"]["mean_m"] == pytest.approx(expected=0.3, abs=1e-6)
