"""The scoring of the AMCL-against-EKF route drives (plan 37-F.2) must pool samples, not average averages, and must not
let a drive that never ran change a number."""
import json

from vlm_nav import nav_pose_report as report


def drive(goal, arrived=True, distance=0.1, tf=(0.05, 0.1, 0.2, 100), settled=2.0, seconds=30.0):
    mean, p95, worst, n = tf
    block = {"mean": mean, "p95": p95, "max": worst, "n": n}
    return {"set": "routes", "goal": list(goal), "arrived": arrived, "within_tolerance": distance <= 0.25,
            "true_distance_to_goal_m": distance, "settled_s": settled, "seconds": seconds,
            "errors": {e: {"position_m": block, "heading_rad": block} for e in report.ESTIMATES}}


def test_counts_and_goal_error():
    summary = report.summarize([drive((1, 0)), drive((2, 0), arrived=False, distance=0.9, settled=None)])
    assert summary["drives"] == 2 and summary["arrived"] == 1 and summary["within_tolerance"] == 1
    assert summary["failed"] == [[2, 0]] and summary["settled_never"] == 1
    assert summary["goal_error_m"] == {"mean": 0.5, "max": 0.9}
    assert summary["settled_s_mean"] == 2.0  # a pose that never settled has no time to average


def test_error_is_pooled_over_samples_not_over_drives():
    short = drive((1, 0), tf=(1.0, 1.0, 1.0, 10))
    long = drive((2, 0), tf=(0.0, 0.0, 0.0, 90))
    pooled = report.summarize([short, long])["position"]["tf"]
    assert abs(pooled["mean"] - 0.1) < 1e-9 and pooled["samples"] == 100  # not 0.5
    assert pooled["max"] == 1.0


def test_the_two_kinds_of_drive_are_scored_apart():
    frozen = dict(drive((3, 0), arrived=False, distance=2.0), set="freeze", froze=True)
    records = [drive((1, 0)), frozen]
    assert report.summarize(records)["drives"] == 1 and report.summarize(records)["failed"] == []
    summary = report.summarize(records, kind="freeze")
    assert summary["drives"] == 1 and summary["failed"] == [[3, 0]] and summary["froze"] == 1


def test_invalid_drives_are_counted_and_change_nothing():
    summary = report.summarize([drive((1, 0)), {"invalid": "RuntimeError: x"}, {"set": "startup"}])
    assert summary["drives"] == 1 and summary["invalid"] == 1


def test_nothing_recorded_gives_empty_numbers_not_a_crash():
    summary = report.summarize([])
    assert summary["drives"] == 0 and summary["goal_error_m"] is None and summary["position"]["tf"] is None
    assert "| Drives run" in report.table(summary, summary)


def test_the_table_puts_the_two_modes_side_by_side(tmp_path):
    path = tmp_path / "off.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in [drive((1, 0)), drive((2, 0), distance=0.4)]))
    off, on = report.summarize(report.load(path)), report.summarize([drive((1, 0), distance=0.05)])
    text = report.table(off, on)
    assert "| Nav2 on AMCL | Nav2 on the EKF |" in text
    assert "| Robot within 0.25 m of the goal | 1 of 2 | 1 of 1 |" in text


def tag_drive(offset, localizer, *, before, after, corrected=0, refused=0, note=""):
    return {"set": "tagdrive", "offset_m": offset, "localizer": localizer, "error_before_m": before,
            "error_after_m": after, "right_at_end": after < 0.25, "corrected": corrected, "refused": refused,
            "note": note}


def test_tag_drives_are_grouped_by_offset_and_localizer():
    records = [tag_drive(offset=0.6, localizer="on", before=0.6, after=0.04, corrected=1, refused=2,
                         note="AMCL jumped 0.6 m while the odometry moved"),
               tag_drive(offset=0.6, localizer="on", before=0.6, after=0.06, corrected=1),
               tag_drive(offset=0.6, localizer="off", before=0.6, after=0.5),
               tag_drive(offset=2.0, localizer="on", before=2.0, after=2.1, refused=3), {"invalid": "x"}, drive((1, 0))]
    summary = report.tag_summary(records)
    assert summary["invalid"] == 1
    by_key = {(g["offset_m"], g["localizer"]): g for g in summary["groups"]}
    on, off, far = by_key[(0.6, "on")], by_key[(0.6, "off")], by_key[(2.0, "on")]
    assert (on["drives"], on["right_at_end"], on["corrected_drives"], on["monitor_jump"]) == (2, 2, 2, 1)
    assert (on["corrections"], on["refusals"]) == (2, 2)
    assert abs(on["error_after_m"] - 0.05) < 1e-9
    assert (off["right_at_end"], off["corrected_drives"]) == (0, 0)
    assert (far["right_at_end"], far["corrections"], far["refusals"]) == (0, 0, 3)  # refused, not corrected
    assert "| 0.6 | on | 2 | 2 | 2 | 2 / 2 | 1 | 0.60, 0.05 |" in report.tag_table(summary)
