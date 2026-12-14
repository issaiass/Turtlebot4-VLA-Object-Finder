#!/usr/bin/env python3
"""Ask the detector for the yellow box from the start pose, at several headings, many times (plan 10.4 follow-up).

No mission and no model decision: only the agent bridge's /look, the same call the agent's first look makes. It shows
whether the first sighting depends on the heading or only on chance. The robot turns in place; run it on the simulator
only, after the operator has confirmed.

  first_look_probe.py --repeat 10 --headings 0,90,180,270 --out first_look_probe.json
"""
import argparse
import json
import math
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = (-3.0, -1.0)


def bridge(token, path, body=None, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        "http://127.0.0.1:8091" + path, data=data, method="POST" if body is not None else "GET",
        headers={"Content-Type": "application/json", "X-Agent-Token": token})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read())


def token_from_env():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("AGENT_TOKEN="):
            return line.partition("=")[2].strip()
    raise SystemExit("AGENT_TOKEN is not in .env")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeat", type=int, default=10)
    parser.add_argument("--headings", default="0,90,180,270", help="degrees, turned to from the current heading")
    parser.add_argument("--label", default="box")
    parser.add_argument("--attributes", default="yellow")
    parser.add_argument("--out", default="first_look_probe.json")
    args = parser.parse_args()
    token = token_from_env()
    attributes = [a for a in args.attributes.split(",") if a]
    bridge(token, "/clear_stop", {})
    bridge(token, "/navigate", {"x": HOME[0], "y": HOME[1]}, timeout=400)
    rows = []
    for heading in (float(h) for h in args.headings.split(",")):
        bridge(token, "/rotate", {"degrees": heading})
        time.sleep(2.0)
        pose = bridge(token, "/pose")
        seen = []
        for _ in range(args.repeat):
            seen.append(bridge(token, "/look", {"label": args.label, "attributes": attributes})["sightings"])
            time.sleep(0.5)
        hits = [s for s in seen if s]
        rows.append({"turned_deg": heading, "pose": pose, "looks": args.repeat, "sightings": len(hits),
                     "positions": [[round(p.get("x", math.nan), ndigits=2), round(p.get("y", math.nan), ndigits=2)]
                                   for s in hits for p in s if isinstance(p, dict)]})
        print(f"turned {heading:+.0f} deg: yaw {pose.get('yaw')}, {len(hits)} of {args.repeat} looks saw "
              f"a {args.attributes} {args.label}", flush=True)
        bridge(token, "/rotate", {"degrees": -heading})
    Path(args.out).write_text(json.dumps({"rows": rows}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
