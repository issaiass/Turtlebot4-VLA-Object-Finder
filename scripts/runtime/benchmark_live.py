#!/usr/bin/env python3
"""Benchmark through the live path (plan section 18, task 11.2): the gateway, the bridge, and the agent loop.

benchmark.py drives the robot-side executor directly. The product path is different (the gateway runs the
agent loop with the remote executor), and the 2026-12-01 far-sighting bug was visible only there. This runner
repeats the scenarios of benchmark/scenarios.yaml through the HTTPS gateway, one trial after another.

Every trial: restart the gateway (clears a paused mission's lock), clear the robot's stop flag, drive home
(retry twice, fair-start rule; if the robot still is not home, restart the simulation once and record sim_reset),
type the mission, approve it, run it, wait, read the stored position of the target, save the debug zip.
The result file has the same shape as benchmark.py, so render_benchmark.py reads it. After every scenario it is
also given to the run index in the gateway's mission store; if that fails, the run goes on and keeps its file.

Needs the stack up (simulation profile) and these environment variables: BENCH_PIN (gateway PIN). The agent
token is read from the .env file and is never printed. Robot motion: run only after the operator confirms.

Example:
  BENCH_PIN=... .venv/bin/python scripts/runtime/benchmark_live.py --trials 3 --only blue-barrel-near
"""

import argparse
import datetime
import http.cookiejar
import json
import math
import os
import re
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import yaml

from benchmark import sha256_file, summarize
from failure_category import categorize, read_bundle

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = ROOT / "benchmark" / "scenarios.yaml"
PASS_ERROR_M = 0.5  # a stored position within this of the truth counts as found
TRIAL_TIMEOUT_S = 2700
POLL_S = 15
HOME_TOLERANCE_M = 0.5
HOME_ATTEMPTS = 3
START_HEADING_TOLERANCE_DEG = 5.0
COMPOSE = ["docker", "compose", "-f", "compose.yaml", "-f", "compose.gpu.yaml", "--profile", "simulation"]
INDEX_TIMEOUT_S = 120
# $0 is the file name, $1 the store; an empty store means the gateway's own (MISSION_STORE).
INDEX_SCRIPT = ('source /ws/install/setup.bash; '
                'python3 -m vlm_nav.runindex add-benchmark "$0" - --store "${1:-$MISSION_STORE}"')
STATUS_URL = "http://127.0.0.1:8000/status"
READY_TIMEOUT_S = 300
FINISHED = ("done", "paused", "failed")


def sighting_pattern(name):
    """The decision text that stores a target: '<name> in view at (x, y)'."""
    return re.compile(re.escape(name) + r" in view at \(([-\d.]+), ([-\d.]+)\)")


def stored_position(event_lines, name):
    """The last stored (x, y) of the target in the mission events, or None. Also returns the decision count."""
    pattern = sighting_pattern(name)
    found = None
    decisions = 0
    for line in event_lines:
        event = json.loads(line)
        if event.get("type") != "agent.decision":
            continue
        decisions += 1
        match = pattern.search(event.get("payload", {}).get("text", ""))
        if match:
            found = (float(match.group(1)), float(match.group(2)))
    return found, decisions


def latency(before, after):
    """Model requests and mean seconds per request between two readings; None values when unknown."""
    if not before or not after or after["calls"] < before["calls"]:
        return {"vlm_calls": None, "vlm_mean_s": None}  # no reading, or the application restarted in between
    calls = after["calls"] - before["calls"]
    mean = round((after["seconds"] - before["seconds"]) / calls, ndigits=3) if calls else None
    return {"vlm_calls": calls, "vlm_mean_s": mean}


def scenario_latency(trials):
    """Mean seconds per model request over a scenario's trials, weighted by request count."""
    known = [t for t in trials if t.get("vlm_mean_s") is not None]
    calls = sum(t["vlm_calls"] for t in known)
    return round(sum(t["vlm_mean_s"] * t["vlm_calls"] for t in known) / calls, ndigits=3) if calls else None


def classify(state, error_m, start_home_ok):
    """Trial status and reason. A trial that did not start at home is not counted as a miss."""
    if not start_home_ok:
        return "not_started", "the robot could not return home before the trial"
    if state == "done" and error_m is not None and error_m <= PASS_ERROR_M:
        return "done", ""
    if state == "done":
        reason = f"stored position {error_m} m from the truth" if error_m is not None else "nothing stored"
        return "wrong_position", reason
    return state or "timeout", f"mission ended as {state}"


class Gateway:
    def __init__(self, host, pin, token, compose, cafile):
        self.host = host
        self.pin = pin
        self.token = token
        self.compose = compose
        context = ssl.create_default_context(cafile=cafile)  # trust the project's own certificate only
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar), urllib.request.HTTPSHandler(context=context)
        )

    def call(self, method, path, body=None, timeout=120, raw=False):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            self.host + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        with self.opener.open(request, timeout=timeout) as reply:
            payload = reply.read()
        return payload if raw else json.loads(payload)

    def login(self):
        self.call(method="POST", path="/api/login", body={"pin": self.pin})

    def bridge(self, path, body=None, timeout=400):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            "http://127.0.0.1:8091" + path, data=data, method="POST" if body is not None else "GET",
            headers={"Content-Type": "application/json", "X-Agent-Token": self.token},
        )
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.loads(reply.read())

    def model_stats(self):
        """The robot side's model request count and seconds, or None when the bridge cannot say."""
        try:
            return self.bridge(path="/model_stats", timeout=30)
        except (OSError, ValueError):
            return None

    def restart(self):
        self.compose_restart("gateway")
        time.sleep(25)

    def compose_restart(self, *services):
        subprocess.run(
            [*COMPOSE, "restart", *services],
            cwd=self.compose, check=True, capture_output=True,
        )

    def ready(self):
        try:
            with urllib.request.urlopen(STATUS_URL, timeout=10) as reply:
                return bool(json.loads(reply.read()).get("ready"))
        except (OSError, ValueError):
            return False

    def reset_simulation(self):
        """Put the robot back at the spawn pose: restart the simulation and the application, wait until ready."""
        self.compose_restart("simulation", "application")
        deadline = time.time() + READY_TIMEOUT_S
        while time.time() < deadline:
            time.sleep(10)
            if self.ready():
                return
        raise OSError("the robot did not become ready after a simulation restart")

    def go_home(self, home, heading_deg=None):
        ok = self.bridge(path="/navigate", body={"x": home[0], "y": home[1]})["ok"]
        pose = self.bridge(path="/pose", timeout=30)
        if ok and heading_deg is not None and "yaw_deg" in pose:
            turn = (heading_deg - pose["yaw_deg"] + 180.0) % 360.0 - 180.0  # the short way round
            if abs(turn) > START_HEADING_TOLERANCE_DEG:
                self.bridge(path="/rotate", body={"degrees": turn}, timeout=120)
                pose = self.bridge(path="/pose", timeout=30)
        return ok, pose

    def drive_home(self, home, heading_deg=None):
        """Drive home, with two retries (a back-out runs inside navigate). Returns (at home, pose)."""
        pose = {}
        for _attempt in range(HOME_ATTEMPTS):
            try:
                self.bridge(path="/clear_stop", body={}, timeout=30)  # a paused mission leaves the stop flag set
                _ok, pose = self.go_home(home, heading_deg=heading_deg)
            except (OSError, ValueError):
                continue  # a stuck robot can also time out the call itself
            if math.dist((pose["x"], pose["y"]), home) <= HOME_TOLERANCE_M:
                return True, pose
        return False, pose


def run_trial(gateway, scenario, home, debug_dir, heading_deg=None):
    truth = scenario["truth"]
    gateway.restart()
    gateway.login()
    started = time.time()
    model_before = gateway.model_stats()
    at_home, pose = gateway.drive_home(home, heading_deg=heading_deg)
    sim_reset = False
    if not at_home:
        gateway.reset_simulation()
        sim_reset = True
        gateway.restart()
        gateway.login()
        started = time.time()  # the trial's time does not include the recovery
        model_before = gateway.model_stats()
        at_home, pose = gateway.drive_home(home, heading_deg=heading_deg)
    mission = {"id": None}
    events_log, journal = [], []
    state = None
    error_m = None
    decisions = 0
    if at_home:
        mission = gateway.call(method="POST", path="/api/agent/missions", body={"text": scenario["instruction"]})
        mid = mission["id"]
        gateway.call(method="POST", path=f"/api/missions/{mid}/approve")
        gateway.call(method="POST", path=f"/api/missions/{mid}/agent/run")
        while time.time() - started < TRIAL_TIMEOUT_S:
            time.sleep(POLL_S)
            gateway.login()  # the session lasts 30 minutes; renew it while the mission runs
            state = gateway.call(method="GET", path=f"/api/missions/{mid}")["state"]
            if state in FINISHED:
                break
        events = gateway.call(method="GET", path=f"/api/missions/{mid}/events?since=0", raw=True).decode()
        position, decisions = stored_position(events.splitlines(), truth["name"])
        if position is not None:
            error_m = round(math.dist(position, (float(truth["x"]), float(truth["y"]))), ndigits=3)
        debug_dir.mkdir(parents=True, exist_ok=True)
        zipped = gateway.call(method="GET", path=f"/api/missions/{mid}/debug", raw=True)
        (debug_dir / f"{mid}.zip").write_bytes(zipped)
        events_log, journal = read_bundle(debug_dir / f"{mid}.zip")
    status, reason = classify(state, error_m, at_home)
    category = categorize(
        status=status, error_m=error_m, pass_error_m=PASS_ERROR_M, events=events_log, journal=journal
    )
    return {
        "status": status, "category": category, "reason": reason, "mission": mission["id"],
        "seconds": round(time.time() - started),
        "steps": decisions, "position_error_m": error_m, "start_pose": pose, "sim_reset": sim_reset,
    } | latency(before=model_before, after=gateway.model_stats())


def read_token(env_file):
    for line in Path(env_file).read_text(encoding="utf-8").splitlines():
        if line.startswith("AGENT_TOKEN="):
            return line.partition("=")[2].strip()
    raise SystemExit("AGENT_TOKEN is not in " + str(env_file))


def write_report(path, args, spec, started, results):
    report = {
        "meta": {
            "runner": "benchmark_live.py (gateway path)",
            "scenarios_file": Path(args.scenarios).name,
            "scenarios_sha256": sha256_file(args.scenarios),
            "spec_version": spec["version"],
            "started_utc": started.isoformat(timespec="seconds"),
            "trials_per_scenario": args.trials,
            "pass_error_m": PASS_ERROR_M,
        },
        "scenarios": results,
    }
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")


def publish_to_index(compose, path, store=""):
    """Give the result file to the run index in the gateway container. Returns True when it is indexed; never raises
    for a failure of the index, because the result file is already written."""
    try:
        done = subprocess.run(
            [*COMPOSE, "exec", "-T", "gateway", "bash", "-c", INDEX_SCRIPT, path.name, store],
            cwd=compose, input=path.read_bytes(), capture_output=True, timeout=INDEX_TIMEOUT_S,
        )
        problem = "" if done.returncode == 0 else done.stderr.decode(errors="replace").strip()[-300:]
    except (OSError, subprocess.SubprocessError) as error:
        problem = str(error)
    if problem:
        print("BENCHMARK_LIVE warning: the result is not in the run index:", problem, flush=True)
    return not problem


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenarios", default=str(SCENARIOS))
    parser.add_argument("--host", default="https://127.0.0.1:8443")
    parser.add_argument("--cafile", default=str(ROOT / "certs" / "lan.pem"), help="the gateway certificate")
    parser.add_argument("--env-file", default=str(ROOT / ".env"))
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--start-heading", type=float, default=None,
                        help="turn to this heading (degrees, map frame) after going home; default: leave it as it is")
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "benchmark"))
    args = parser.parse_args(argv)

    pin = os.environ.get("BENCH_PIN")
    if not pin:
        print("BENCHMARK_LIVE set BENCH_PIN to the gateway PIN", flush=True)
        return 2
    spec = yaml.safe_load(Path(args.scenarios).read_text(encoding="utf-8"))
    scenarios = [s for s in spec["scenarios"] if not args.only or s["id"] in args.only]
    if not scenarios:
        print("BENCHMARK_LIVE no scenario matches", args.only, flush=True)
        return 1
    home = (float(spec["home"]["x"]), float(spec["home"]["y"]))
    gateway = Gateway(host=args.host, pin=pin, token=read_token(args.env_file), compose=str(ROOT),
                       cafile=args.cafile)
    out = Path(args.out)
    started = datetime.datetime.now(datetime.timezone.utc)
    results = []
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"benchmark-live-{started.strftime('%Y%m%dT%H%M%SZ')}.json"
    for scenario in scenarios:
        print("BENCHMARK_LIVE scenario", scenario["id"], flush=True)
        trials = []
        for number in range(args.trials):
            try:
                trial = run_trial(gateway, scenario, home, out / "debug", heading_deg=args.start_heading)
            except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
                # One broken trial must not lose a run of several hours.
                trial = {"status": "runner_error", "category": "infrastructure", "mission": None,
                         "reason": f"{type(exc).__name__}: {exc}"[:200],
                         "seconds": 0, "steps": 0, "position_error_m": None, "start_pose": {}}
            trials.append(trial)
            print("BENCHMARK_LIVE trial", number + 1, json.dumps(trial), flush=True)
        results.append(summarize(scenario, trials) | {
            "missions": [t["mission"] for t in trials],
            "start_yaw_deg": [t["start_pose"].get("yaw_deg") for t in trials], "vlm_mean_s": scenario_latency(trials),
        })
        write_report(path, args, spec, started, results)  # after every scenario, so a stopped run keeps its results
        publish_to_index(compose=str(ROOT), path=path)
    total = sum(r["successes"] for r in results)
    runs = sum(r["trials_run"] for r in results)
    print("BENCHMARK_LIVE_RESULT", path, "successes", total, "of", runs, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
