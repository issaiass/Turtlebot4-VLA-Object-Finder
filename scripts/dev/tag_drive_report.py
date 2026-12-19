"""Score the tag drives of scripts/dev/ekf_nav_probe.py (set tagdrive; plan 37-F.3). Reads files, moves nothing.

  tag_drive_report.py RECORDING.jsonl [MORE.jsonl ...]
"""
import os
import sys

sys.path = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../src/vlm_nav"), *sys.path]
from vlm_nav import nav_pose_report as report  # noqa: E402


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for path in sys.argv[1:]:
        summary = report.tag_summary(report.load(path))
        print(f"{path} ({summary['invalid']} drives did not run)\n")
        print(report.tag_table(summary), end="\n\n")


if __name__ == "__main__":
    main()
