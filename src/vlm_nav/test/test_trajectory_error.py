"""37-A.2: ATE and RPE against the true pose (vlm_nav/trajectory_error.py and the script around it)."""
import json
import math
import sys
from pathlib import Path

import pytest

from vlm_nav.trajectory_error import ate, pairs, relative, render, rpe, score, statistics

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "scripts" / "runtime")]
import trajectory_error as script  # noqa: E402


def approx(value):
    return pytest.approx(expected=value, abs=1e-9)


def corner(steps=20, step=0.1):
    """An L-shaped drive: along x, then along y."""
    east = [(i * step, 0.0, 0.0) for i in range(steps + 1)]
    north = [(steps * step, (i + 1) * step, math.pi / 2) for i in range(steps)]
    return east + north


def moved(pose, rotation, dx, dy):
    """The same pose seen in a frame turned and shifted."""
    c, s = math.cos(rotation), math.sin(rotation)
    return (c * pose[0] - s * pose[1] + dx, s * pose[0] + c * pose[1] + dy, pose[2] + rotation)


def rows_of(truth, **estimates):
    return [{"t": i * 0.1, "truth": p, **{k: v[i] for k, v in estimates.items()}} for i, p in enumerate(truth)]


@pytest.mark.parametrize("align", ["fit", "first"])
def test_an_exact_estimate_in_another_frame_has_no_error(align):
    truth = corner()
    rows = rows_of(truth, amcl=[moved(p, rotation=2.5, dx=-8.0, dy=4.0) for p in truth])
    for part in (ate(rows, "amcl", align), rpe(rows, "amcl")):
        assert part["position_m"]["max"] == approx(0.0) and part["heading_rad"]["max"] == approx(0.0)


def test_without_alignment_a_constant_offset_is_the_error_and_the_fit_removes_it():
    truth = corner()
    rows = rows_of(truth, amcl=[(p[0] + 0.3, p[1] + 0.4, p[2]) for p in truth])
    assert ate(rows, "amcl", align="none")["position_m"]["rmse"] == approx(0.5)
    assert ate(rows, "amcl", align="fit")["position_m"]["rmse"] == approx(0.0)
    assert rpe(rows, "amcl")["position_m"]["max"] == approx(0.0)  # a constant offset is no motion error


def test_first_alignment_reports_drift_since_the_start():
    truth = [(i * 0.1, 0.0, 0.0) for i in range(21)]
    rows = rows_of(truth, odom=[(p[0] * 1.1, 0.0, 0.0) for p in truth])  # 10 percent too far over 2 m
    drift = ate(rows, "odom", align="first")["position_m"]
    assert drift["max"] == approx(0.2)
    assert ate(rows, "odom", align="fit")["position_m"]["max"] == approx(0.1)  # the fit shares it between both ends
    assert rpe(rows, "odom", delta=1.0)["position_m"]["rmse"] == approx(0.1)


def test_a_turning_estimate_shows_in_the_heading_error():
    truth = corner()
    rows = rows_of(truth, ekf=[(p[0], p[1], p[2] + 0.01 * i) for i, p in enumerate(truth)])
    assert ate(rows, "ekf", align="none")["heading_rad"]["max"] == approx(0.4)
    assert rpe(rows, "ekf", delta=1.0)["heading_rad"]["mean"] == approx(0.1)  # 10 steps of 0.01


def test_a_robot_that_did_not_move_is_still_aligned_by_its_heading():
    truth = [(1.0, 1.0, 0.5)] * 5
    rows = rows_of(truth, amcl=[(4.0, -2.0, 1.5)] * 5)
    result = ate(rows, "amcl")
    assert result["position_m"]["max"] == approx(0.0) and result["heading_rad"]["max"] == approx(0.0)


def test_relative_pose_is_seen_from_the_first_pose():
    assert relative((1.0, 1.0, math.pi / 2), (1.0, 3.0, math.pi)) == approx((2.0, 0.0, math.pi / 2))


def test_pairs_follow_the_true_path_or_the_clock():
    rows = rows_of([(x, 0.0, 0.0) for x in (0.0, 0.5, 0.5, 0.5, 1.0, 1.5)])
    assert pairs(rows, delta=1.0) == [(0, 4), (1, 5)]  # the standing samples 2 and 3 start no new pair
    assert pairs(rows, delta=0.4, unit="s") == [(0, 4), (1, 5)]
    assert pairs(rows, delta=5.0) == []
    with pytest.raises(ValueError):
        pairs(rows, delta=0.0)
    with pytest.raises(ValueError):
        pairs(rows, delta=1.0, unit="km")


def test_statistics():
    result = statistics([3.0, 4.0, 0.0, 0.0])
    assert result["rmse"] == approx(2.5) and result["mean"] == approx(1.75)
    assert result["median"] == approx(1.5) and result["max"] == 4.0 and result["n"] == 4
    assert statistics([]) == {}


def test_an_unknown_alignment_is_refused():
    with pytest.raises(ValueError):
        ate([], "amcl", align="best")


def test_all_estimates_are_scored_on_the_same_samples_and_missing_ones_are_counted():
    truth = corner()
    rows = rows_of(truth, amcl=list(truth), slam=list(truth))
    rows[0]["slam"] = None
    rows[1]["truth"] = None
    report = score(rows, ["amcl", "slam"])
    assert (report["samples"], report["skipped"]) == (len(truth) - 2, 2)
    assert report["estimates"]["amcl"]["ate"]["position_m"]["n"] == len(truth) - 2


def test_a_path_too_short_for_the_delta_renders_without_an_rpe():
    truth = [(0.0, 0.0, 0.0), (0.1, 0.0, 0.0)]
    text = render(score(rows_of(truth, amcl=truth), ["amcl"]), title="short")
    assert "| amcl | 0.000 | 0.000 | 0.000 | 0.000 | - | - | - | 0 |" in text


def test_the_script_finds_the_estimates_and_writes_both_reports(tmp_path, capsys):
    truth = corner()
    source = tmp_path / "run.json"
    source.write_text(json.dumps({"rows": rows_of(truth, amcl=list(truth), slam=list(truth))}))
    script.main([str(source), "--out", str(tmp_path / "out")])
    saved = json.loads((tmp_path / "out" / "trajectory_error.json").read_text())
    assert list(saved[str(source)]["estimates"]) == ["slam", "amcl"]
    assert "### run.json" in (tmp_path / "out" / "trajectory_error.md").read_text()
    assert "| slam |" in capsys.readouterr().out


def test_the_script_refuses_a_file_without_a_usable_row(tmp_path):
    source = tmp_path / "empty.json"
    source.write_text(json.dumps({"rows": [{"t": 0.0, "truth": None, "amcl": [0, 0, 0]}]}))
    with pytest.raises(SystemExit):
        script.main([str(source)])
