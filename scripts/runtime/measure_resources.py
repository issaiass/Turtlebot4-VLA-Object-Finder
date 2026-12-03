#!/usr/bin/env python3
"""Record host memory, Docker stats, and cgroup peaks as JSONL.

Values are written as observed. This script does not infer a pass or fail result.
"""

import argparse
import datetime
import json
import subprocess
import time
from pathlib import Path

MEMINFO = Path("/proc/meminfo")
CGROUP_PEAK = "/sys/fs/cgroup/memory.peak"
GIB = 2**30


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seconds", type=int, default=180, help="Sampling duration.")
    parser.add_argument("--output", default="artifacts/resources.jsonl", help="JSONL file to write.")
    parser.add_argument("--containers", nargs="*", default=[], help="Container names or IDs to sample.")
    return parser.parse_args(argv)


def read_meminfo(path=MEMINFO):
    """Return /proc/meminfo values in bytes, keyed by field name."""
    values = {}
    for line in path.read_text().splitlines():
        name, _, rest = line.partition(":")
        fields = rest.split()
        if fields and fields[0].isdigit():
            values[name] = int(fields[0]) * 1024
    return values


def host_memory():
    values = read_meminfo()
    total = values["MemTotal"]
    available = values["MemAvailable"]
    return {
        "total_bytes": total,
        "available_bytes": available,
        "used_bytes": total - available,
        "swap_used_bytes": values["SwapTotal"] - values["SwapFree"],
    }


def docker_stats(containers):
    """Return (rows, error) from one `docker stats` snapshot."""
    result = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}", *containers],
        capture_output=True,
        text=True,
        check=False,
    )
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    return rows, result.stderr.strip() or None


def container_peak(name):
    """Return the cgroup peak memory of a container in bytes, or None if unavailable."""
    result = subprocess.run(["docker", "exec", name, "cat", CGROUP_PEAK], capture_output=True, text=True, check=False)
    return int(result.stdout.strip()) if result.returncode == 0 else None


def sample(containers):
    rows, error = docker_stats(containers)
    return {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "host": host_memory(),
        "docker_stats_error": error,
        "containers": rows,
    }


def main(argv=None):
    args = parse_args(argv)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    initial_swap = host_memory()["swap_used_bytes"]
    peak_used = 0
    deadline = time.monotonic() + args.seconds
    with output.open("w") as stream:
        while time.monotonic() < deadline:
            record = sample(args.containers)
            peak_used = max(peak_used, record["host"]["used_bytes"])
            stream.write(json.dumps(record) + "\n")
            stream.flush()
            time.sleep(1)

        summary = {
            "host_peak_used_bytes": peak_used,
            "container_cgroup_peaks_bytes": {name: container_peak(name) for name in args.containers},
            "initial_swap_used_bytes": initial_swap,
            "final_swap_used_bytes": host_memory()["swap_used_bytes"],
        }
        stream.write(json.dumps(summary) + "\n")

    print("Resource measurements:", output)
    print("Host peak used GiB:", round(peak_used / GIB, 3))


if __name__ == "__main__":
    main()
