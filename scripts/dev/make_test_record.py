#!/usr/bin/env python3
"""Plan 29-V: the "Test record" table in docs/validation.md.

Rows for the live and mock benchmark runs are read from the result files in artifacts/benchmark (run id = the file's
path, so each row can be opened); rows for other measurements are in MEASUREMENTS below, each with the file that holds
its numbers. The table is rewritten between the two markers in docs/validation.md; nothing else in that file changes.

  python3 scripts/dev/make_test_record.py            # rewrite the table
  python3 scripts/dev/make_test_record.py --check    # exit 1 when the table is out of date
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "artifacts" / "benchmark"
TARGET = ROOT / "docs" / "validation.md"
START, END = "<!-- test-record:start (made by scripts/dev/make_test_record.py) -->", "<!-- test-record:end -->"
NOTE_CHARS = 110

# date, test, environment, run id (a file or folder under the repo that holds the numbers), result
MEASUREMENTS = [
    ("2026-12-15", "SLAM with and without loop closing, 3 double-loop drives, plus map error", "simulation",
     "artifacts/benchmark/loop-closing-2026-12-15/slam_amcl.md",
     "SLAM ATE 0.017 m with loop closing, 0.024 m without"),
    ("2026-12-12", "EKF fusion against AMCL and odometry (normal drive, 3 AMCL freezes)", "simulation",
     "artifacts/benchmark/ekf-fusion-2026-12-12/ekf_fusion.md",
     "EKF 0.060 m mean on the normal drive, AMCL 0.066 m"),
    ("2026-12-12", "AprilTag pose correction (6 injected drifts)", "simulation",
     "artifacts/benchmark/tag-correction-2026-12-12/tag_correction.md",
     "6 of 6 corrected, median 1.24 s, within 0.124 m"),
    ("2026-12-12", "Navigation parameter sweep (63 drives, two routes)", "simulation",
     "artifacts/benchmark/nav-sweep-2026-12-12/nav_sweep.md", "baseline 8 of 8; inflation 0.3 m 3 of 7"),
    ("2026-12-12", "Camera and mount check, transform perturbed (6 cases)", "simulation",
     "artifacts/benchmark/camera-check-2026-12-12/camera_check.md",
     "6 of 6 outcomes as expected (4 refused, 2 passed)"),
    ("2026-12-12", "Model confidence against truth (26 frames, 78 answers)", "simulation",
     "artifacts/benchmark/confidence-2026-12-12/confidence.md", "0.98 right 66%, 0.85 right 0%; threshold 0.75 kept"),
    ("2026-12-12", "OWLv2 against the VLM (26 frames)", "simulation",
     "artifacts/benchmark/owl-2026-12-12/owl.json", "0.14 s against about 0.24 s, AUC 0.73; not adopted"),
    ("2026-12-13", "Partly hidden chairs, real and synthetic reported apart", "simulation",
     "artifacts/benchmark/occlusion-2026-12-13/occlusion.md",
     "real: precision 1.00, recall 0.55; synthetic 110 right, 1 wrong"),
    ("2026-12-13", "Model latency and memory on the development machine (RTX 5070)", "simulation",
     "artifacts/benchmark/model-latency-2026-12-13/model_latency.json",
     "detect 0.33 s, identity check 0.18 s, similarity 0.04 s (medians); GPU 4.3 GiB for the model"),
    ("2026-12-13", "Depth error against known distances (panel, 10 distances, 3 angles)", "simulation",
     "artifacts/benchmark/depth-accuracy-2026-12-13/depth_accuracy.md",
     "square-on within 2 mm to 7 m; no frame noise; slanted surfaces read short"),
    ("2026-12-13", "Depth tools against known distances (2 objects, 7 distances, 4 lengths)", "simulation",
     "artifacts/benchmark/depth-tools-2026-12-13/depth_tools.md",
     "56 of 56 clearance answers right; distance within 2 mm"),
    ("2026-12-13", "MCAP recording of one agent run (blue barrel)", "simulation",
     "mission 88cd82561999 (docs/run_recording.md)", "done in 33 s; 17.4 MiB, 2404 messages, hash verified"),
    ("2026-12-14", "Depth error from a recorded rosbag alone (9 distances, 2 angles), and camera check", "simulation",
     "artifacts/benchmark/depth-bag-2026-12-14/depth_bag.json",
     "square-on within 2 mm to 7 m, the same as live; camera check passed"),
    ("2026-12-14", "Relation accuracy of the vision model (60 scenes, 4 questions)", "simulation",
     "artifacts/benchmark/relation-accuracy-2026-12-14/relation_accuracy.json",
     "left or right 101 of 120, nearer or farther 92 of 120; geometry 57 and 59 of 60"),
    ("2026-12-14", "Second look at a refused partly hidden chair (26 real frames)", "simulation",
     "artifacts/benchmark/second-look-2026-12-14/real_infer.json",
     "recall unchanged 0.55, one decoy accepted (precision 0.86); not adopted"),
    ("2026-12-14", "Voice end to end, Spanish and English (40 clips, gateway route, browser capture)", "simulation",
     "artifacts/benchmark/voice-e2e-2026-12-14/voice_e2e.json",
     "language right 40 of 40; word error 0 to 5.4%; browser capture exact"),
    ("2026-12-14", "GPU memory and latency, vision model and speech engine loaded together", "simulation",
     "artifacts/benchmark/voice-e2e-2026-12-14/voice_vram.json",
     "5.5 GiB of 12 in use; vision 0.22 to 0.37 s, speech 0.12 to 0.20 s when both run"),
    ("2026-12-14", "Trajectory error, ATE and RPE, on the EKF recordings of 2026-12-12 (no SLAM pose)", "simulation",
     "artifacts/benchmark/trajectory-error-2026-12-14/trajectory_error.md",
     "normal drive ATE RMSE: AMCL 0.072 m, EKF 0.066 m"),
    ("2026-12-14", "SLAM and AMCL against the true pose (6 drives of 25 and 50 m), and SLAM map error", "simulation",
     "artifacts/benchmark/slam-amcl-2026-12-14/slam_amcl.md",
     "ATE RMSE SLAM 0.014 to 0.022 m, AMCL 0.058 to 0.086 m"),
]
HARDWARE = [("Depth error on real OAK-D frames", "hardware", "-", "not run: needs the camera (plan 10.5)"),
            ("Any benchmark scenario on the physical TurtleBot 4", "hardware", "-", "not run")]


def benchmark_rows():
    rows = []
    for path in sorted(BENCH.rglob("benchmark*.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            meta, scenarios = report["meta"], report["scenarios"]
            statuses = [status for s in scenarios for status in s["statuses"]]
            trials = sum(1 for status in statuses if status != "not_started")
            skipped = len(statuses) - trials  # a session that stopped early: the rest ran in another file
            passed = sum(s["successes"] for s in scenarios)
        except (OSError, ValueError, KeyError, TypeError):
            continue  # not a benchmark result
        note = " ".join(str(meta.get("note", "")).split())
        note = note.split(". ", maxsplit=1)[0][:NOTE_CHARS]
        kind = "live (gateway path)" if "live" in str(meta.get("runner", "")) else "mock warehouse"
        scenario_file = meta.get("scenarios_file", "scenarios.yaml")
        what = "Agent benchmark" if scenario_file == "scenarios.yaml" else f"Benchmark {scenario_file}"
        result = f"{passed} of {trials} trials passed" + (f" ({skipped} not started)" if skipped else "")
        rows.append((meta["started_utc"][:10], f"{what}, spec v{meta.get('spec_version', '?')}, {kind}",
                     "simulation" if "live" in kind else "mock", str(path.relative_to(ROOT)),
                     result + (f"; {note}" if note else "")))
    return rows


def table():
    rows = sorted(benchmark_rows() + MEASUREMENTS, key=lambda row: (row[0], row[3]))
    lines = ["| Date | Test | Environment | Run id (file or mission) | Result |", "|---|---|---|---|---|"]
    for date, test, environment, run, result in rows:
        lines.append(f"| {date} | {test} | {environment} | `{run}` | {result.replace('|', '/')} |")
    for test, environment, run, result in HARDWARE:
        lines.append(f"| - | {test} | {environment} | {run} | {result} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = TARGET.read_text(encoding="utf-8")
    if START not in text or END not in text:
        sys.exit(f"{TARGET.name} has no test-record markers")
    head, rest = text.split(START, maxsplit=1)
    _, tail = rest.split(END, maxsplit=1)
    new = head + START + "\n" + table() + "\n" + END + tail
    if args.check:
        sys.exit(0 if new == text else 1)
    TARGET.write_text(new, encoding="utf-8")
    print(f"test record: {table().count(chr(10)) - 1} rows")


if __name__ == "__main__":
    main()
