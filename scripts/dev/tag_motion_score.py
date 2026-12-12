"""Score the tag sightings of a driving run against the true pose (plan 33-K, docs/tag_localization.md).

Input: artifacts/tag_motion_truth.json (scripts/dev/tag_motion_probe.py) and artifacts/tag_motion_decisions.jsonl (the
tag_localizer started with log_all). Prints, by how fast the robot was moving at the image time, the mean and worst
position error of the tag-derived pose and of the AMCL pose, both against the true pose.
"""
import bisect
import json
import math
import statistics
from pathlib import Path

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts"
HALF_WINDOW_S = 0.25  # the speed is the true pose change over this much either side of the image time
BINS = [("still", 0.0, 0.02), ("slow", 0.02, 0.1), ("moving", 0.1, 9.0)]
TURN_BINS = [("not turning", 0.0, 0.05), ("turning slowly", 0.05, 0.15), ("turning", 0.15, 9.0)]


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def truth_at(rows, stamps, t):
    i = bisect.bisect_left(stamps, t)
    if i <= 0 or i >= len(rows):
        return None
    a, b = rows[i - 1], rows[i]
    f = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
    return a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2]), a[3] + f * wrap(b[3] - a[3])


def main():
    rows = json.loads((ARTIFACTS / "tag_motion_truth.json").read_text())["truth"]
    stamps = [r[0] for r in rows]
    scored = []
    for line in (ARTIFACTS / "tag_motion_decisions.jsonl").read_text().splitlines():
        d = json.loads(line)
        if "tag_pose" not in d:
            continue
        t = d["stamp_s"]
        truth, before, after = (truth_at(rows, stamps, t), truth_at(rows, stamps, t - HALF_WINDOW_S),
                                truth_at(rows, stamps, t + HALF_WINDOW_S))
        if not (truth and before and after):
            continue
        span = 2 * HALF_WINDOW_S
        speed = math.dist(before[:2], after[:2]) / span
        turn = abs(wrap(after[2] - before[2])) / span
        scored.append((speed, turn, math.dist(d["tag_pose"][:2], truth[:2]), math.dist(d["amcl_pose"][:2], truth[:2])))
    print(f"{len(scored)} sightings")
    for name, lo, hi in BINS:
        for turn_name, turn_lo, turn_hi in TURN_BINS:
            group = [s for s in scored if lo <= s[0] < hi and turn_lo <= s[1] < turn_hi]
            if group:
                print(f"{name:6s} {turn_name:14s} n={len(group):3d} tag error mean "
                      f"{statistics.mean(s[2] for s in group):.3f} max {max(s[2] for s in group):.3f} m | AMCL error "
                      f"mean {statistics.mean(s[3] for s in group):.3f} max {max(s[3] for s in group):.3f} m")


if __name__ == "__main__":
    main()
