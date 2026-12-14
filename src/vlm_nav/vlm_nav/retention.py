"""Delete old records, photos and reports after `RETENTION_DAYS` days (plan task 27-P.1; no ROS imports).

The job only looks at the file's modification time and only inside the folders it is given, so it cannot reach
anything else. Files in the audit log, the settings and the run index are not in the list: the audit trail is not
personal camera data and the index is rebuilt from what is left.
"""

import shutil
import threading
import time
from pathlib import Path

DAY = 86400
# Folder under the mission store -> file suffixes that may be deleted. The audit log and settings are not listed.
DIRECTORIES = "directories"  # the entries of this folder are folders (one MCAP recording each), deleted whole
STORE_FOLDERS = {"photos": (".png", ".json"), "reports": (".pdf",), "journal": (".jsonl",), "records": (".json",),
                 "events": (".ndjson",), "traces": (".jsonl",), "mcap": DIRECTORIES, "recordings": (".json",)}
ROBOT_FOLDERS = {".": (".png", ".json"), "diagnostics": (".png", ".json", ".jsonl")}


def purge(root, folders, days, now=None, dry_run=False):
    """Delete files older than `days` days in `root/<folder>` (one level, plus nothing deeper).

    `folders` maps a folder name to the suffixes that may go. Returns the list of paths removed (or that would be
    removed with `dry_run`). A `days` of 0 or less deletes nothing: retention is off.
    """
    if not days or days <= 0:
        return []
    cutoff = (time.time() if now is None else now) - days * DAY
    gone = []
    for name, suffixes in folders.items():
        folder = Path(root) / name
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            try:
                if suffixes == DIRECTORIES:
                    if path.is_dir() and not path.is_symlink() and path.stat().st_mtime < cutoff:
                        if not dry_run:
                            shutil.rmtree(path)
                        gone.append(str(path))
                    continue
                if path.is_file() and not path.is_symlink() and path.suffix in suffixes \
                        and path.stat().st_mtime < cutoff:
                    if not dry_run:
                        path.unlink()
                    gone.append(str(path))
            except OSError:
                continue  # a file that vanished or cannot be removed is left for the next run
    return gone


def start_daily(jobs, days, log=print, interval=DAY / 4):
    """Run `purge` for each (root, folders) pair now and then every `interval` seconds, in a daemon thread."""
    if not days or days <= 0:
        return None

    def loop():
        while True:
            for root, folders in jobs:
                try:
                    removed = purge(root, folders, days)
                    if removed:
                        log(f"retention: removed {len(removed)} files older than {days} days from {root}")
                except Exception as error:  # the job must never take the server down
                    log(f"retention: failed for {root}: {error}")
            time.sleep(interval)

    thread = threading.Thread(target=loop, name="retention", daemon=True)
    thread.start()
    return thread


def main(argv=None):
    """`python3 -m vlm_nav.retention <root> [--days N] [--robot] [--apply]`: show, or with --apply delete, old files."""
    import argparse
    import os

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("root")
    parser.add_argument("--days", type=int, default=int(os.environ.get("RETENTION_DAYS", "30")))
    parser.add_argument("--robot", action="store_true", help="the root is the robot photo folder")
    parser.add_argument("--apply", action="store_true", help="delete; without it nothing is deleted")
    args = parser.parse_args(argv)
    found = purge(args.root, ROBOT_FOLDERS if args.robot else STORE_FOLDERS, args.days, dry_run=not args.apply)
    print(f"{'removed' if args.apply else 'would remove'} {len(found)} files older than {args.days} days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
