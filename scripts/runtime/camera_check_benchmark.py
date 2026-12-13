#!/usr/bin/env python3
"""The camera check with a perturbed transform in the simulator (plan 34-C.3): run it on the stack, write the report.

For each case the simulation and the application are recreated with CAMERA_TF_OFFSET set (the transform tree then claims
a camera mount the camera does not have), the check made by the navigation launch is read, and so are the things it
decides: whether the depth layer of both costmaps is enabled, and what the gateway status and the run index hold.
The robot is respawned at the dock each time. Needs the simulation profile and a built image.

  VLM_PIN=... python3 scripts/runtime/camera_check_benchmark.py --out artifacts/benchmark/camera-check-2026-12-12

Offsets are dx,dy,dz (m) and droll,dpitch,dyaw (degrees) added to the camera joint in the transform tree only.
"""
import argparse
import datetime
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.gpu.yaml", "--profile", "simulation",
           "--profile", "search"]
# name, offset, expected outcome
CASES = [
    ("no fault", "0,0,0,0,0,0", True),
    ("mount 1.5 cm too high (inside the tolerance)", "0,0,0.015,0,0,0", True),
    ("mount 5 cm too high", "0,0,0.05,0,0,0", False),
    ("mount 5 cm too far forward", "0.05,0,0,0,0,0", False),
    ("mount tilted 3 degrees (pitch)", "0,0,0,0,3,0", False),
    ("mount tilted 3 degrees (roll)", "0,0,0,3,0,0", False),
]
GATEWAY = f"https://{os.environ.get('LAN_HOST', '192.168.1.185')}:{os.environ.get('GATEWAY_PORT', '8443')}"  # .env


def run(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, **kwargs)


def exec_in(service, command, timeout=60):
    return run(COMPOSE + ["exec", "-T", service, "bash", "-lc", command], timeout=timeout).stdout.strip()


def healthy(*services):
    out = run(["docker", "ps", "--format", "{{.Names}} {{.Status}}"]).stdout
    return all(any(f"{s}-1 Up" in line and "healthy" in line for line in out.splitlines()) for s in services)


def wait_until(test, *, seconds, what):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return
        time.sleep(3)
    sys.exit(f"timed out waiting for {what}")


def start(offset):
    env = dict(os.environ, CAMERA_TF_OFFSET=offset)
    subprocess.run(COMPOSE + ["up", "-d", "--force-recreate", "--no-deps", "simulation", "application", "gateway"],
                   cwd=ROOT, env=env, capture_output=True, check=True)
    wait_until(lambda: healthy("simulation", "application"), seconds=240, what="the stack to be healthy")
    wait_until(lambda: "camera check" in run(COMPOSE + ["logs", "application"]).stdout, seconds=180,
               what="the camera check")


def depth_layers():
    found = {}
    for costmap in ("local_costmap", "global_costmap"):
        for _ in range(20):
            text = exec_in("application", "source /opt/ros/jazzy/setup.bash; timeout 10 ros2 param get "
                           f"/{costmap}/{costmap} depth_layer.enabled")
            if "Boolean value is" in text:
                found[costmap] = text.endswith("True")
                break
            time.sleep(3)
    return found


def gateway(pin):
    """The status the gateway shows, and the run index rows, as the operator would see them."""
    if not pin:
        return None
    context = ssl._create_unverified_context()  # the gateway's own certificate, on this machine
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(),
                                         urllib.request.HTTPSHandler(context=context))
    login = urllib.request.Request(GATEWAY + "/api/login", data=json.dumps({"pin": pin}).encode(),
                                   headers={"Content-Type": "application/json"})
    for _ in range(40):
        try:
            opener.open(login, timeout=10)
            break
        except OSError:
            time.sleep(3)
    status = {}
    for _ in range(20):  # the executor needs a moment to receive the latched result
        try:
            status = json.loads(opener.open(GATEWAY + "/api/status", timeout=10).read())
        except OSError:
            status = {}
        if status.get("camera_check"):
            break
        time.sleep(3)
    return {"status_camera_check": status.get("camera_check"), "robot": status.get("robot"), "index": index_rows()}


def index_rows():
    """What `runindex camera-checks` lists in the gateway container (the run index of the mission store)."""
    rows = exec_in("gateway", "source /opt/ros/jazzy/setup.bash; source /ws/install/setup.bash; "
                   "python3 -m vlm_nav.runindex camera-checks --store /data")
    return json.loads(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="artifacts/benchmark/camera-check")
    parser.add_argument("--rescore", action="store_true",
                        help="read the last run's cases again and look the run index up again; nothing is restarted")
    args = parser.parse_args()
    pin = os.environ.get("VLM_PIN")
    results = []
    if args.rescore:
        results = json.loads((ROOT / args.out / "camera_check.json").read_text())["cases"]
        rows = index_rows()
        for r in results:
            if r["gateway"]:
                r["gateway"]["index"] = rows
    for name, offset, expect_pass in [] if args.rescore else CASES:
        start(offset)
        result = json.loads(exec_in("application", "cat /tmp/vlm_camera_check.json"))
        layers = depth_layers()
        seen = gateway(pin)
        results.append({"case": name, "offset": offset, "expect_pass": expect_pass, "result": result,
                        "depth_layer_enabled": layers, "gateway": seen})
        print(f"{name}: passed={result['passed']} code={result['code'] or '-'} depth layers={layers}", flush=True)
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    generated = now.isoformat(timespec="seconds") + " UTC"
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "camera_check.json").write_text(json.dumps({"generated": generated, "cases": results}, indent=1) + "\n")
    header = ["Case (transform tree only)", "Check", "Reason code", "First problem", "Floor height (m)",
              "Floor pitch / roll (deg)", "Depth layer on", "In the run index"]
    lines = [f"Run: {generated}", "", "| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in results:
        c, floor = r["result"], r["result"]["floor"] or {}
        first = c["problems"][0] if c["problems"] else None
        problem = "-"
        if first:
            problem = f"{first['what']} {first['measured']} (tolerance {first['tolerance']} {first['unit']})"
        rows = r["gateway"]["index"] if r["gateway"] else []
        indexed = any(row["checked_at"] == c["checked_at"] for row in rows) if r["gateway"] else "-"
        layers = r["depth_layer_enabled"]
        cells = [r["case"], "passed" if c["passed"] else "refused", c["code"] or "-", problem,
                 floor.get("height_m", "-"), f"{floor.get('pitch_deg', '-')} / {floor.get('roll_deg', '-')}",
                 "yes" if layers and all(layers.values()) else "no", indexed]
        lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")
    (out / "camera_check.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    bad = [r["case"] for r in results if r["result"]["passed"] != r["expect_pass"]]
    if bad:
        sys.exit(f"unexpected outcome: {bad}")


if __name__ == "__main__":
    main()
