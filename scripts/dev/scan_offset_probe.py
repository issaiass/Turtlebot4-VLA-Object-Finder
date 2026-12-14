#!/usr/bin/env python3
"""Run the agent's eight-heading scan for the yellow box from the start pose, at several start headings.

The agent's first look is /scan: eight looks, 45 degrees apart, starting at the robot's heading. The benchmark sends the
robot home by position only, so the start heading differs between trials. This turns the robot by an offset first and
reports whether the scan places a yellow box (the real one is 9 m due east, at (6, -1)). Simulator only.

  scan_offset_probe.py --offsets 0,10,20,30,40 --repeat 3 --out scan_offset_probe.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from first_look_probe import HOME, bridge, token_from_env  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--offsets", default="0,10,20,30,40")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", default="scan_offset_probe.json")
    args = parser.parse_args()
    token = token_from_env()
    bridge(token, "/clear_stop", {})
    bridge(token, "/navigate", {"x": HOME[0], "y": HOME[1]}, timeout=400)
    query = {"queries": [{"label": "box", "attributes": ["yellow"]}]}
    rows = []
    for offset in (float(o) for o in args.offsets.split(",")):
        bridge(token, "/rotate", {"degrees": offset})
        counts, places = 0, []
        for _ in range(args.repeat):
            reply = bridge(token, "/scan", query, timeout=300)
            found = [p for r in reply["results"] for p in r["sightings"]]
            counts += bool(found)
            places.append([[round(p["x"], ndigits=1), round(p["y"], ndigits=1)] for p in found])
        rows.append({"offset_deg": offset, "scans": args.repeat, "scans_with_sighting": counts, "places": places})
        print(f"offset {offset:+.0f}: {counts} of {args.repeat} scans placed a yellow box {places}", flush=True)
        bridge(token, "/rotate", {"degrees": -offset})
    Path(args.out).write_text(json.dumps({"rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
