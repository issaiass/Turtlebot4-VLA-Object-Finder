#!/usr/bin/env python3
"""Benchmark runner (plan section 18, task 11.2). Runs the scenarios in benchmark/scenarios.yaml and writes JSON.

Run inside the application container, with the simulation and inference services up. Each trial starts at
the home dock (the fair-start rule in docs/validation.md). The agent code is the same code that the trial
runner in vlm_nav.robot_agent uses; this script only repeats it and writes the results.

Example:
  python3 scripts/runtime/benchmark.py --zones /ws/src/vlm_nav_bringup/config/zones.yaml --trials 3
"""

import argparse
import datetime
import hashlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

import yaml

HERE = Path(__file__).resolve()
# In the repository this file is scripts/runtime/benchmark.py; in the image it is /ws/scripts/benchmark.py.
SCENARIO_CANDIDATES = [
    HERE.parents[2] / "benchmark" / "scenarios.yaml",
    HERE.parents[1] / "benchmark" / "scenarios.yaml",
]
DEFAULT_SCENARIOS = next((c for c in SCENARIO_CANDIDATES if c.exists()), SCENARIO_CANDIDATES[0])

# Preflight (2026-12-01 review): a benchmark must have the robot to itself and a confident localization.
ACTIVE_GOAL_STATES = (1, 2, 3)  # action_msgs/GoalStatus: accepted, executing, canceling
MAX_POSE_VARIANCE_M2 = 0.25  # AMCL x plus y variance; above this the start pose is not trusted
PREFLIGHT_LISTEN_S = 3.0


def preflight_problems(active_goals, pose_variance_m2, max_variance=MAX_POSE_VARIANCE_M2):
    """Reasons the benchmark must not start. Empty when it may start.

    `active_goals`: number of Nav2 navigate_to_pose goals that another client has accepted or is executing.
    `pose_variance_m2`: AMCL x plus y variance, or None when no AMCL pose was received (a warning only,
    because AMCL publishes only when it updates).
    """
    problems = []
    if active_goals:
        problems.append(f"NAV2_BUSY: {active_goals} navigate_to_pose goal(s) active from another client")
    if pose_variance_m2 is not None and pose_variance_m2 > max_variance:
        problems.append(f"LOCALIZATION_UNCERTAIN: AMCL variance {pose_variance_m2:.3f} m2 > {max_variance} m2")
    return problems


def read_preflight(rclpy):
    """Listen briefly to the Nav2 action status and the AMCL pose. Returns (active_goals, variance or None)."""
    import time

    from action_msgs.msg import GoalStatusArray
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

    latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node = rclpy.create_node("benchmark_preflight")
    seen = {"active": 0, "variance": None}

    def on_status(msg):
        seen["active"] = sum(1 for s in msg.status_list if s.status in ACTIVE_GOAL_STATES)

    def on_pose(msg):
        cov = msg.pose.covariance
        seen["variance"] = float(cov[0] + cov[7])

    node.create_subscription(GoalStatusArray, "/navigate_to_pose/_action/status", on_status, latched)
    node.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", on_pose, latched)
    end = time.monotonic() + PREFLIGHT_LISTEN_S
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    node.destroy_node()
    return seen["active"], seen["variance"]


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def summarize(scenario, trials):
    """One scenario's result: success rate, time and steps of successful trials, and position errors."""
    done = [t for t in trials if t["status"] == "done"]
    errors = [t["position_error_m"] for t in done if t["position_error_m"] is not None]
    rate = round(len(done) / len(trials), ndigits=3) if trials else None
    return {
        "id": scenario["id"],
        "instruction": scenario["instruction"],
        "trials_run": len(trials),
        "successes": len(done),
        "success_rate": rate,
        "median_seconds": round(statistics.median([t["seconds"] for t in done]), ndigits=1) if done else None,
        "median_steps": statistics.median([t["steps"] for t in done]) if done else None,
        "position_error_m": errors,
        "statuses": [t["status"] for t in trials],
        "reasons": [t.get("reason", "") for t in trials if t["status"] != "done"],
        "failures": dict(Counter(t["category"] for t in trials if t.get("category"))),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenarios", default=str(DEFAULT_SCENARIOS))
    parser.add_argument("--zones", required=True, help="zones.yaml of the bringup package")
    parser.add_argument("--envelope", required=True, help="envelope.yaml of the bringup package")
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--trials", type=int, default=3, help="trials per scenario")
    parser.add_argument("--only", action="append", default=[], help="run only this scenario id (repeatable)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default="/ws/artifacts/benchmark", help="folder for the JSON result")
    args = parser.parse_args(argv)

    spec = yaml.safe_load(Path(args.scenarios).read_text(encoding="utf-8"))
    scenarios = [s for s in spec["scenarios"] if not args.only or s["id"] in args.only]
    if not scenarios:
        print("BENCHMARK no scenario matches", args.only, flush=True)
        return 1
    home = (float(spec["home"]["x"]), float(spec["home"]["y"]))

    # Imported here so that the lint and the tests can read this file without ROS installed.
    import rclpy
    from vlm_nav.envelope import load_checked
    from vlm_nav.robot_agent import RobotExecutor, load_zones, run_trials

    rclpy.init()
    active, variance = read_preflight(rclpy)
    problems = preflight_problems(active, variance)
    if variance is None:
        print("BENCHMARK_PREFLIGHT warning: no /amcl_pose received; localization not checked", flush=True)
    if problems:
        for problem in problems:
            print("BENCHMARK_PREFLIGHT refused:", problem, flush=True)
        rclpy.shutdown()
        return 3
    print(f"BENCHMARK_PREFLIGHT ok: active goals {active}, AMCL variance {variance}", flush=True)
    zones = load_zones(args.zones)
    executor = RobotExecutor(zones, args.url, seed=args.seed, envelope=load_checked(args.envelope, zones))
    results = []
    logs = {}  # scenario id -> the agent decision log of each trial, saved beside the result
    started = datetime.datetime.now(datetime.timezone.utc)
    try:
        executor.wait_ready()
        for scenario in scenarios:
            truth = scenario["truth"]
            print("BENCHMARK scenario", scenario["id"], flush=True)
            trials = run_trials(
                executor,
                scenario["instruction"],
                scenario["require"],
                {truth["name"]: (float(truth["x"]), float(truth["y"]))},
                args.trials,
                home,
                scenario["max_steps"],
            )
            logs[scenario["id"]] = [trial.get("log", []) for trial in trials]
            for trial in trials:
                if "log" in trial:  # kept out of the result file; saved in the .logs.json file beside it
                    del trial["log"]
            results.append(summarize(scenario, trials))
    finally:
        executor.shutdown()
        rclpy.shutdown()

    report = {
        "meta": {
            "scenarios_file": str(Path(args.scenarios).name),
            "scenarios_sha256": sha256_file(args.scenarios),
            "spec_version": spec["version"],
            "started_utc": started.isoformat(timespec="seconds"),
            "trials_per_scenario": args.trials,
            "seed": args.seed,
            "inference_url": args.url,
        },
        "scenarios": results,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    path = out / f"benchmark-{stamp}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    path.with_suffix(".logs.json").write_text(json.dumps(logs, indent=2), encoding="utf-8")
    total = sum(r["successes"] for r in results)
    runs = sum(r["trials_run"] for r in results)
    print("BENCHMARK_RESULT", path, "successes", total, "of", runs, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
