"""Put the recordings of scripts/dev/controller_probe.py side by side (plan 32-C.3). Reads files, moves nothing.

  controller_report.py rpp.jsonl dwb.jsonl mppi.jsonl [--out report.md]

The controller of each file is read from its lines. One table for each scenario: routes (six goals, no obstacle),
baseline (the crossing with no obstacle), crossing (the same drive with the box).
"""
import argparse
import json
import os
import sys

sys.path = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../src/vlm_nav"), *sys.path]
from vlm_nav import controller_metrics as metrics  # noqa: E402

SCENARIOS = [("routes", "Six goals from the dock, no obstacle"),
             ("baseline", "Dock to the central crossing, no obstacle"),
             ("crossing", "Dock to the central crossing, a person-sized box walks across the route")]


def load(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def report(paths):
    records = [r for path in paths for r in load(path)]
    controllers = list(dict.fromkeys(r["controller"] for r in records))
    out = []
    for scenario, title in SCENARIOS:
        by = {c: metrics.summarize([r for r in records if r["controller"] == c and r["scenario"] == scenario])
              for c in controllers}
        if any(s["drives"] or s["invalid"] for s in by.values()):
            out += [f"## {title}", "", metrics.table(by), ""]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recordings", nargs="+")
    parser.add_argument("--out", help="also write the tables to this file")
    args = parser.parse_args()
    text = report(args.recordings)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")


if __name__ == "__main__":
    main()
