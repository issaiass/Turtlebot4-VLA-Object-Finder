#!/usr/bin/env python3
"""Render a benchmark JSON (scripts/runtime/benchmark.py) as a Markdown table (plan section 18, task 11.4).

Example:
  python3 scripts/runtime/render_benchmark.py artifacts/benchmark/benchmark-20261201T120000Z.json
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


def fmt(value, unit=""):
    if value is None:
        return "-"
    return f"{value}{unit}"


def render(report):
    meta = report["meta"]
    lines = [
        f"Scenarios: `{meta['scenarios_file']}` (version {meta['spec_version']}, "
        f"sha256 `{meta['scenarios_sha256'][:12]}`)",
        f"Started: {meta['started_utc']} UTC · trials per scenario: {meta['trials_per_scenario']} "
        + (f" · seed: {meta['seed']}" if "seed" in meta else ""),
        "",
        "| Scenario | Trials | Success rate | Median time | Median steps | Position error (m) | Model reply (mean) |",
        "|---|---|---|---|---|---|---|",
    ]
    total_ok = 0
    total_run = 0
    for row in report["scenarios"]:
        errors = row["position_error_m"]
        error_text = ", ".join(f"{e:.2f}" for e in errors) if errors else "-"
        lines.append(
            f"| {row['id']} | {row['trials_run']} | {fmt(row['success_rate'])} "
            f"| {fmt(row['median_seconds'], ' s')} | {fmt(row['median_steps'])} | {error_text} "
            f"| {fmt(row.get('vlm_mean_s'), ' s')} |"
        )
        total_ok += row["successes"]
        total_run += row["trials_run"]
    overall = round(total_ok / total_run, ndigits=3) if total_run else None
    lines.append("")
    lines.append(f"Overall: {total_ok} of {total_run} trials succeeded (rate {fmt(overall)}).")
    failures = Counter()
    for row in report["scenarios"]:
        failures.update(row.get("failures", {}))
    if failures:
        counts = ", ".join(f"{name} {count}" for name, count in sorted(failures.items()))
        lines.append(f"Failures by category: {counts}.")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", help="benchmark JSON file")
    parser.add_argument("--out", help="write the table to this file instead of printing it")
    args = parser.parse_args(argv)
    report = json.loads(Path(args.result).read_text(encoding="utf-8"))
    text = render(report)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
