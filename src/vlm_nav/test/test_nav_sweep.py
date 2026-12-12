"""30-P.1: the navigation parameter sweep: spec, per-drive numbers, summary and table (nav_sweep.py)."""
from pathlib import Path

import pytest
import yaml

from vlm_nav.nav_sweep import (SweepError, configurations, drive_metrics, drives, load_spec, render, run_sweep,
                              summarize)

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


# ---- edge cases of the numbers ----

def test_a_drive_with_no_samples_is_a_failure_with_zeros():
    metrics = drive_metrics([], goal=(1.0, 0.0), status=4, end=(1.0, 0.0))
    assert metrics["success"] is False and metrics["seconds"] == 0.0 and metrics["closest_m"] is None


def test_a_drive_with_one_sample_does_not_divide_by_zero():
    sample = straight_drive(speed=0.2, seconds=0.0)
    metrics = drive_metrics(sample, goal=(0.0, 0.0), status=4, end=(0.0, 0.0))
    assert metrics["seconds"] == 0.0 and metrics["mean_mps"] == 0.0 and metrics["monitor_s"] == 0.0


def test_a_scan_that_saw_nothing_gives_no_closest_distance():
    samples = straight_drive(speed=0.2, seconds=2.0)
    for sample in samples:
        sample["scan_min"] = None
    assert drive_metrics(samples, goal=(0.4, 0.0), status=4, end=(0.4, 0.0))["closest_m"] is None


def test_a_configuration_where_every_drive_failed_has_no_medians_and_shows_dashes():
    results = [result("baseline", seconds=9.0, success=False), result("baseline", seconds=9.0, success=False)]
    row = summarize(results)[0]
    assert row["successes"] == 0 and row["median_seconds"] is None and row["median_end_error_m"] is None
    report = {"meta": {"spec_file": "f", "spec_version": 1, "spec_sha256": "ab" * 32, "started_utc": "t",
                       "drives_per_config": 2}, "results": results}
    assert "| 0 of 2 | - | - | - |" in render(report)


def test_skipped_drives_are_listed_under_the_table():
    report = {"meta": {"spec_file": "f", "spec_version": 1, "spec_sha256": "ab" * 32, "started_utc": "t",
                       "drives_per_config": 2}, "results": [result("baseline", seconds=9.0)],
              "skipped": [{"config": "inflation_m=0.3", "route": "aisle-a out", "why": "could not reach the start"}]}
    assert "Skipped" in render(report) and "inflation_m=0.3, aisle-a out" in render(report)
    report["skipped"] = []
    assert "Skipped" not in render(report)


@pytest.mark.parametrize("change", [
    {"sweeps": {"speed_mps": [0.1, 0.1, 0.2], "inflation_m": [0.5], "goal_tolerance_m": [0.25]}},
    {"sweeps": {"speed_mps": [0.2], "inflation_m": [0.5, -0.1], "goal_tolerance_m": [0.25]}},
    {"sweeps": {"speed_mps": [0.2], "inflation_m": [0.5], "goal_tolerance_m": []}},
    {"routes": []},
    {"repeats": 1.5},
])
def test_more_wrong_specs_are_refused(change):
    data = yaml.safe_load(SPEC_FILE.read_text())
    data.update(change)
    with pytest.raises(SweepError):
        load_spec(data)


def test_two_routes_with_the_same_id_are_refused():
    data = yaml.safe_load(SPEC_FILE.read_text())
    data["routes"] = [data["routes"][0], dict(data["routes"][0])]
    with pytest.raises(SweepError):
        load_spec(data)


# ---- the measuring loop, with a fake robot ----

class FakeRobot:
    """Stands in for the probe's Sweep node. `lost` is a set of start points it cannot be brought to."""

    def __init__(self, *, at_start=True, reposition_works=True, fail_on_drive=None):
        self.at_start, self.reposition_works, self.fail_on_drive = at_start, reposition_works, fail_on_drive
        self.calls, self.drives_made = [], 0

    def near(self, point):
        return self.at_start

    def reposition(self, point):
        self.calls.append(("reposition", point))
        return self.reposition_works

    def set_params(self, params):
        self.calls.append(("params", dict(params)))

    def settle(self):
        self.calls.append(("settle",))

    def drive_measured(self, goal):
        self.drives_made += 1
        if self.fail_on_drive == self.drives_made:
            raise RuntimeError("the node died")
        return 4, straight_drive(speed=0.2, seconds=5.0), (goal[0], goal[1]), 1


def one_config_spec(**change):
    data = yaml.safe_load(SPEC_FILE.read_text())
    data["sweeps"] = {"speed_mps": [0.2], "inflation_m": [0.5], "goal_tolerance_m": [0.25]}
    data["repeats"] = 1
    data.update(change)
    return load_spec(data)


def test_every_drive_is_measured_with_its_configurations_parameters_and_the_baseline_comes_back():
    spec = load_spec(yaml.safe_load(SPEC_FILE.read_text()))
    robot = FakeRobot()
    results, skipped = run_sweep(spec, robot)
    assert len(results) == 8 * 8 and skipped == []
    assert robot.calls[-1] == ("params", spec["baseline"])
    assert results[0]["recoveries"] == 1 and results[0]["metrics"]["success"] is True
    slow = [r for r in results if r["config"] == "speed_mps=0.1"]
    assert len(slow) == 8 and all(r["params"]["speed_mps"] == 0.1 for r in slow)


def test_only_runs_one_configuration():
    spec = load_spec(yaml.safe_load(SPEC_FILE.read_text()))
    results, _ = run_sweep(spec, FakeRobot(), only="inflation_m=0.7")
    assert {r["config"] for r in results} == {"inflation_m=0.7"} and len(results) == 8


def test_a_robot_that_is_not_at_the_start_is_repositioned_with_the_baseline_before_the_drive():
    spec = one_config_spec()
    robot = FakeRobot(at_start=False)
    results, _ = run_sweep(spec, robot)
    kinds = [c[0] for c in robot.calls]
    assert kinds[0] == "reposition" and len(results) == 4  # 2 routes, out and back


def test_a_start_that_cannot_be_reached_is_skipped_not_measured_and_the_sweep_goes_on():
    spec = one_config_spec()
    robot = FakeRobot(at_start=False, reposition_works=False)
    results, skipped = run_sweep(spec, robot)
    assert results == [] and len(skipped) == 4 and robot.drives_made == 0
    assert skipped[0]["why"] == "could not reach the start" and skipped[0]["route"] == "open-floor out"
    assert robot.calls[-1] == ("params", spec["baseline"])


def test_the_results_are_saved_after_every_drive_and_every_skip():
    spec = one_config_spec()
    saved = []
    run_sweep(spec, FakeRobot(), save=lambda results, skipped: saved.append((len(results), len(skipped))))
    assert saved == [(1, 0), (2, 0), (3, 0), (4, 0)]
    saved.clear()
    run_sweep(spec, FakeRobot(at_start=False, reposition_works=False),
              save=lambda results, skipped: saved.append((len(results), len(skipped))))
    assert saved == [(0, 1), (0, 2), (0, 3), (0, 4)]


def test_when_a_drive_raises_the_baseline_is_restored_and_the_error_still_surfaces():
    spec = load_spec(yaml.safe_load(SPEC_FILE.read_text()))
    robot = FakeRobot(fail_on_drive=10)
    saved = []
    with pytest.raises(RuntimeError, match="the node died"):
        run_sweep(spec, robot, save=lambda results, skipped: saved.append(len(results)))
    assert robot.calls[-1] == ("params", spec["baseline"])
    assert saved[-1] == 9  # the nine finished drives were already written
