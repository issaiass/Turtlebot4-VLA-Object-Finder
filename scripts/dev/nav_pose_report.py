"""Put two recordings of scripts/dev/ekf_nav_probe.py side by side (plan 37-F.2). Reads files, moves nothing.

  nav_pose_report.py AMCL.jsonl EKF.jsonl [--kind routes|freeze]
"""
import argparse
import os
import sys

sys.path = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../src/vlm_nav"), *sys.path]
from vlm_nav import nav_pose_report as report  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("amcl", help="recording with Nav2 on AMCL (the default)")
    parser.add_argument("ekf", help="recording with Nav2 on the EKF (nav_pose:=ekf)")
    parser.add_argument("--kind", default="routes", choices=["routes", "freeze"])
    args = parser.parse_args()
    off = report.summarize(report.load(args.amcl), kind=args.kind)
    on = report.summarize(report.load(args.ekf), kind=args.kind)
    print(report.table(off, on))
    for label, summary in (("AMCL", off), ("EKF", on)):
        if summary["failed"]:
            print(f"\nDrives that did not report arrival with Nav2 on {label}: {summary['failed']}")


if __name__ == "__main__":
    main()
