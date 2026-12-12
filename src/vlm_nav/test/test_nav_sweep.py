"""30-P.1: the navigation parameter sweep: spec, per-drive numbers, summary and table (nav_sweep.py)."""
from pathlib import Path

import pytest
import yaml

from vlm_nav.nav_sweep import SweepError, configurations, drive_metrics, drives, load_spec, render, summarize

SPEC_FILE = Path(__file__).resolve().parents[3] / "benchmark" / "navigation_sweep.yaml"
ENVELOPE_FILE = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "envelope.yaml"
NAV2_FILE = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "nav2.yaml"


def spec():
    return load_spec(yaml.safe_load(SPEC_FILE.read_text()))


def test_the_spec_in_the_repo_is_valid_and_its_baseline_is_what_nav2_holds():
    found = spec()
    nav2 = yaml.safe_load(NAV2_FILE.read_text())
    controller = nav2["controller_server"]["ros__parameters"]
    assert found["baseline"]["speed_mps"] == controller["FollowPath"]["desired_linear_vel"]
    assert found["baseline"]["goal_tolerance_m"] == controller["general_goal_checker"]["xy_goal_tolerance"]
    for costmap in ("local_costmap", "global_costmap"):
        inflation = nav2[costmap][costmap]["ros__parameters"]["inflation_layer"]["inflation_radius"]
        assert found["baseline"]["inflation_m"] == inflation


def test_no_swept_speed_passes_the_envelope():
    limit = yaml.safe_load(ENVELOPE_FILE.read_text())["speed"]["max_linear_mps"]
    assert max(spec()["sweeps"]["speed_mps"]) <= limit


def test_configurations_are_the_baseline_then_one_factor_at_a_time():
    found = dict(configurations(spec()))
    assert list(found)[0] == "baseline" and len(found) == 1 + 3 + 2 + 2
    assert found["speed_mps=0.1"] == {"speed_mps": 0.1, "inflation_m": 0.5, "goal_tolerance_m": 0.25}
    assert found["inflation_m=0.7"]["speed_mps"] == 0.2 and found["inflation_m=0.7"]["inflation_m"] == 0.7


def test_every_route_is_driven_there_and_back_for_each_repeat():
    plan = drives(spec())
    assert len(plan) == 2 * 2 * spec()["repeats"]
    assert plan[0][0] == "open-floor out" and plan[1][0] == "open-floor back" and plan[1][1] == plan[0][2]


@pytest.mark.parametrize("change", [
    {"sweeps": {"speed_mps": [0.1, 0.2, 0.4], "inflation_m": [0.5], "goal_tolerance_m": [0.25]}},
    {"baseline": {"speed_mps": 0.3, "inflation_m": 0.5, "goal_tolerance_m": 0.25}},
    {"repeats": 0},
    {"extra": 1},
])
def test_a_wrong_spec_is_refused(change):
    data = yaml.safe_load(SPEC_FILE.read_text())
    data.update(change)
    with pytest.raises(SweepError):
        load_spec(data)


def straight_drive(*, speed, seconds=20.0, scan=1.0, monitor="do_nothing"):
    steps = int(seconds * 10)
    return [{"t": i / 10, "x": i / 10 * speed, "y": 0.0, "v": speed, "scan_min": scan, "monitor": monitor}
            for i in range(steps + 1)]


def test_drive_metrics_of_a_clean_drive():
    metrics = drive_metrics(straight_drive(speed=0.2), goal=(4.0, 0.0), status=4, end=(4.1, 0.0))
    assert metrics["success"] and metrics["seconds"] == 20.0 and metrics["path_m"] == 4.0
    assert metrics["mean_mps"] == 0.2 and metrics["peak_mps"] == 0.2 and metrics["end_error_m"] == 0.1
    assert metrics["closest_m"] == 1.0 and metrics["monitor_s"] == 0.0


def test_a_failed_drive_and_the_collision_monitor_are_counted():
    drive = straight_drive(speed=0.1, seconds=10.0, scan=0.4, monitor="approach")
    metrics = drive_metrics(drive, goal=(1.0, 0.0), status=6, end=None)
    assert not metrics["success"] and metrics["end_error_m"] is None
    assert metrics["closest_m"] == 0.4 and metrics["monitor_s"] == pytest.approx(expected=10.1, abs=0.2)


def test_the_speed_up_is_not_in_the_peak_speed():
    samples = straight_drive(speed=0.2)
    samples[2]["v"] = 0.9  # an odometry spike while starting
    assert drive_metrics(samples, goal=(4.0, 0.0), status=4, end=(4.0, 0.0))["peak_mps"] == 0.2


def result(config, *, seconds, success=True, recoveries=0):
    metrics = {"success": success, "seconds": seconds, "path_m": 4.0, "mean_mps": 0.2, "peak_mps": 0.2,
               "end_error_m": 0.1, "closest_m": 0.8, "monitor_s": 0.0}
    return {"config": config, "params": {"speed_mps": 0.2, "inflation_m": 0.5, "goal_tolerance_m": 0.25},
            "route": "open-floor out", "metrics": metrics, "recoveries": recoveries}


def test_the_summary_takes_medians_of_the_successes_and_sums_recoveries():
    failed = result("baseline", seconds=99.0, success=False, recoveries=2)
    rows = summarize([result("baseline", seconds=20.0), result("baseline", seconds=30.0), failed])
    assert len(rows) == 1 and rows[0]["drives"] == 3 and rows[0]["successes"] == 2
    assert rows[0]["median_seconds"] == 25.0 and rows[0]["recoveries"] == 2


def test_the_table_has_one_row_per_configuration():
    report = {"meta": {"spec_file": "benchmark/navigation_sweep.yaml", "spec_version": 1, "spec_sha256": "ab" * 32,
                       "started_utc": "2026-12-12T10:00:00", "drives_per_config": 8},
              "results": [result("baseline", seconds=20.0), result("speed_mps=0.1", seconds=40.0)]}
    table = render(report)
    assert "| baseline |" in table and "| speed_mps=0.1 |" in table and "1 of 1" in table
