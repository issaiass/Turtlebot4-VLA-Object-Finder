#!/usr/bin/env python3
"""Why a benchmark trial failed (plan task 28-G.7), from the trial result and the mission's debug bundle.

Categories, checked in this order; the first that fits wins:

  infrastructure      the runner or a service call broke; says nothing about the robot
  stuck               the robot could not return home before the trial, or its last STUCK_DRIVES drives all failed
  stop_during_motion  Stop was pressed and cancelled a drive, a turn, or a back-out
  stopped             Stop was pressed; no motion was running, or the log does not say
  wrong_detection     a position was stored more than the pass distance from the truth, or nothing was stored
                      by a mission that reported success
  unreachable_target  the last drive to a named zone or landmark failed
  sensor_or_model     the last action failed on a sensor, model, or service error
  out_of_time         the step, mission-time, or trial-time budget ran out
  not_found           none of the above: the mission ended without finding the target

Run on an earlier result to categorise its failed trials from the saved debug bundles (no robot needed):
  python3 scripts/runtime/failure_category.py artifacts/benchmark/<folder>/benchmark-live-<time>.json
"""

import argparse
import json
import sys
import zipfile
from pathlib import Path

CATEGORIES = (
    "infrastructure", "stuck", "stop_during_motion", "stopped", "wrong_detection", "unreachable_target",
    "sensor_or_model", "out_of_time", "not_found",
)
STUCK_DRIVES = 3
DEFAULT_PASS_ERROR_M = 0.5  # for a result file that does not record its own
DRIVE_ACTIONS = ("search_step", "goto_zone", "goto_landmark", "rotate")
NAMED_DRIVES = ("goto_zone", "goto_landmark")
FAILED_DRIVES = ("navigation failed", "viewpoint unreachable", "rotation failed")
DRIVE_OUTCOMES = FAILED_DRIVES + ("moved to a new viewpoint", "arrived", "turned")


def _decisions(events):
    return [e.get("payload", {}) for e in events if e.get("type") == "agent.decision"]


def _actions(events):
    """(action, outcome) of every action in the log, in order."""
    found = []
    for payload in _decisions(events):
        if payload.get("kind") == "act":
            action, _, outcome = payload.get("text", "").partition(": ")
            found.append((action, outcome))
    return found


def _stop_category(events):
    """None without an operator stop; otherwise whether the stop cancelled a motion."""
    stopped = any(
        e.get("type") == "mission.state" and e.get("payload", {}).get("cause") == "operator stop" for e in events
    )
    if not stopped:
        return None
    moving = any(p.get("kind") == "stop_sent" and p.get("motion") is True for p in _decisions(events))
    return "stop_during_motion" if moving else "stopped"


def _budget_reached(journal):
    return any((entry.get("detail") or {}).get("status") == "budget" for entry in journal)


def categorize(status, error_m, pass_error_m, events=(), journal=()):
    """The category of a trial, or None for a successful one.

    `status` is the trial status of benchmark_live.classify; `events` and `journal` are the debug bundle's lines.
    """
    if status == "done":
        return None
    if status == "runner_error":
        return "infrastructure"
    if status == "not_started":
        return "stuck"
    stop = _stop_category(events)
    if stop:
        return stop
    if status == "wrong_position" or (error_m is not None and error_m > pass_error_m):
        return "wrong_detection"
    actions = _actions(events)
    drives = [(a, o) for a, o in actions if a in DRIVE_ACTIONS and o in DRIVE_OUTCOMES]
    if len(drives) >= STUCK_DRIVES and all(o in FAILED_DRIVES for _a, o in drives[-STUCK_DRIVES:]):
        return "stuck"
    named = [o for a, o in drives if a in NAMED_DRIVES]
    if named and named[-1] in FAILED_DRIVES:
        return "unreachable_target"
    broke = any(p.get("kind") == "error" for p in _decisions(events))
    if broke or (actions and " failed: " in actions[-1][1]):
        return "sensor_or_model"
    if status not in ("paused", "failed") or _budget_reached(journal):
        return "out_of_time"
    return "not_found"


def read_bundle(path):
    """(events, journal) from a debug bundle; empty lists when there is none."""
    if not Path(path).is_file():
        return [], []
    with zipfile.ZipFile(path) as archive:
        return tuple(
            [json.loads(line) for line in archive.read(name).decode().splitlines() if line.strip()]
            for name in ("events.ndjson", "journal.ndjson")
        )


def categorize_report(report, debug_dir):
    """One row per failed trial of a result file: (scenario, trial number, category or "unknown", mission)."""
    rows = []
    pass_error_m = report["meta"].get("pass_error_m", DEFAULT_PASS_ERROR_M)
    for scenario in report["scenarios"]:
        missions = scenario.get("missions", [])
        reasons = list(scenario.get("reasons", []))
        for number, status in enumerate(scenario["statuses"]):
            if status == "done":
                continue
            mission = missions[number] if number < len(missions) else None
            reason = reasons.pop(0) if reasons else ""
            events, journal = read_bundle(Path(debug_dir) / f"{mission}.zip") if mission else ([], [])
            error_m = None
            if status == "wrong_position" and reason.startswith("stored position "):
                error_m = float(reason.split()[2])
            if mission and not events:
                category = "unknown"  # the mission ran, but its log is not here to read
            else:
                category = categorize(
                    status=status, error_m=error_m, pass_error_m=pass_error_m, events=events, journal=journal
                )
            rows.append((scenario["id"], number + 1, category, mission))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", help="benchmark JSON file")
    parser.add_argument("--debug", help="folder with the debug bundles (default: debug/ beside the result)")
    args = parser.parse_args(argv)
    report = json.loads(Path(args.result).read_text(encoding="utf-8"))
    rows = categorize_report(report=report, debug_dir=args.debug or Path(args.result).parent / "debug")
    for scenario, number, category, mission in rows:
        print(f"{scenario} trial {number}: {category} ({mission or 'no mission'})")
    print(f"{len(rows)} failed trial(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
