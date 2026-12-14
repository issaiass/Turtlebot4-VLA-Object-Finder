"""Plan 10.3: the depth error table is made from the measured readings, with no value invented."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "runtime" / "depth_accuracy_report.py"
spec = importlib.util.spec_from_file_location("depth_accuracy_report", SCRIPT)
report_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report_module)


def test_error_is_the_median_reading_minus_the_truth_in_millimetres():
    error, spread = report_module.error_mm([2.002, 1.998, 2.004], truth_m=2.0)
    assert abs(error - 2.0) < 1e-6 and abs(spread - 6.0) < 1e-6


def test_missing_readings_are_left_out_and_all_missing_gives_none():
    assert report_module.error_mm([None, 1.5, None], truth_m=1.5) == (0.0, 0.0)
    assert report_module.error_mm([None, None], truth_m=1.5) == (None, None)


def test_the_table_shows_none_and_the_refusal_reason_when_the_agent_value_is_missing():
    rows = [{"distance_m": 3.0, "angle_deg": 60, "patch_m": [2.8, 2.8], "project_box_m": [None, None],
             "project_box_reason": ["UnusableDetection: Object partly hidden by a nearer surface (75% ...)"]},
            {"distance_m": 1.0, "angle_deg": 0, "patch_m": [0.998], "project_box_m": [0.999], "project_box_reason": []}]
    lines = report_module.table({"rows": rows}).splitlines()
    assert lines[2] == "| 60° | 3 | -200.0 | 0.0 | none | UnusableDetection |"
    assert lines[3] == "| 0° | 1 | -2.0 | 0.0 | -1.0 |  |"
