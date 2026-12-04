#!/usr/bin/env python3
"""Run whole missions through the gateway on the mock warehouse: the CI scenario check (plan task 11.5).

Real parts: the gateway with its PIN login, the HTTP agent bridge, the gateway's bridge client, the agent
loop, the mission states, and the PDF report. Stand-ins: the warehouse and robot (mock_world) and the model,
which here is a script that follows the loop's state hint. So this proves the parts work together; it says
nothing about perception, navigation, or how well the real model chooses. No ROS, GPU, or network beyond
127.0.0.1. Exit code 0 only when every scenario ends as expected.

Run with: ./.venv/bin/python scripts/dev/mock_mission_smoke.py
"""

import json
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path = [str(ROOT / "src" / "vlm_nav")] + sys.path

from werkzeug.serving import WSGIRequestHandler, make_server  # noqa: E402

from vlm_nav.agent_bridge import create_bridge  # noqa: E402
from vlm_nav.agent_client import RemoteAgentExecutor  # noqa: E402
from vlm_nav.auth import hash_pin  # noqa: E402
from vlm_nav.gateway import create_app  # noqa: E402
from vlm_nav.mission_service import MissionService, MockExecutor  # noqa: E402
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject  # noqa: E402
from vlm_nav.settings import Settings  # noqa: E402

HOME = (0.0, 0.0)
ZONES = {"home dock": HOME, "central crossing": (6.0, 3.0)}
GRID = [(x, y) for x in (3.0, 6.0, 9.0, 12.0) for y in (0.0, 3.0, 6.0)]
RUN_TIMEOUT_S = 60

SCENARIOS = [
    {
        "id": "two-objects-and-home",
        "text": "find the red chair and the blue barrel and come home",
        "targets": ["red chair", "blue barrel"],
        "objects": [("red chair", 3.0, 3.0), ("blue barrel", 9.0, 3.0)],
        "state": "done",
    },
    {
        "id": "absent-object",
        "text": "find the green crate and come home",
        "targets": ["green crate"],
        "objects": [],
        "state": "paused",  # the agent asks the operator; it must not claim success
    },
]


class Goals(MockExecutor):
    """Stands in for the model that reads a sentence into a goal."""

    def __init__(self, targets):
        super().__init__(list(ZONES))
        self.targets = targets

    def plan(self, prompt):
        return json.dumps({
            "targets": [{"label": name} for name in self.targets],
            "end_actions": [{"action": "goto_zone", "zone": "home dock"}],
        })


def scripted_decision(prompt):
    """Stands in for the model that picks the next action: it follows the loop's state hint."""
    hint = next(line for line in prompt.splitlines() if line.startswith("State hint:"))
    action, args = "look", {}
    if "choose remember" in hint:
        action, args = "remember", {"name": re.search(r'with name "([^"]+)"', hint).group(1)}
    elif "choose search_step" in hint:
        action, args = "search_step", {"strategy": "greedy"}
    elif "Next required step: goto_zone" in hint:
        action, args = "goto_zone", {"zone": "home dock"}
    elif "choose finish" in hint:
        action = "finish"
    elif "choose ask_user" in hint:
        action, args = "ask_user", {"message": "Some objects were not found."}
    return json.dumps({"action": action, "args": args})


class Quiet(WSGIRequestHandler):
    def log_request(self, *args, **kwargs):
        pass


def serve(app):
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True, request_handler=Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class Client:
    """The operator: talks to the gateway over HTTP, as the web page does."""

    def __init__(self, base):
        self.base = base
        self.cookie = ""

    def call(self, method, path, body=None):
        request = urllib.request.Request(
            self.base + path,
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={"Content-Type": "application/json", "Cookie": self.cookie},
        )
        with urllib.request.urlopen(request, timeout=30) as reply:
            # The session cookie is marked Secure; on this loopback test it is passed back by hand.
            self.cookie = reply.headers.get("Set-Cookie", self.cookie).split(";")[0]
            data = reply.read()
        return data.decode() if path.split("?")[0].endswith("/events") else json.loads(data)


def run_scenario(scenario, folder):
    """Create, approve, and run one mission. Returns a list of what went wrong (empty when it passed)."""
    world = MockWorld(
        zones=ZONES, viewpoints=GRID, objects=[WorldObject(label, x, y) for label, x, y in scenario["objects"]],
        home=HOME,
    )
    robot = WorldExecutor(world, start=HOME, decide=scripted_decision)
    token, pin = secrets.token_hex(16), str(secrets.randbelow(900000) + 100000)
    bridge, bridge_url = serve(create_bridge(robot, token, zones=ZONES))
    service = MissionService(folder, Goals(scenario["targets"]))
    app = create_app(
        service, Settings(folder / "settings.json"), hash_pin(pin), list(ZONES.items()), report_dir=folder / "reports",
        web_root=ROOT / "src" / "vlm_nav_web" / "web", enforce_lan=False,
        agent_executor=RemoteAgentExecutor(bridge_url, token),
    )
    gateway, gateway_url = serve(app)
    try:
        client = Client(gateway_url)
        client.call(method="POST", path="/api/login", body={"pin": pin})
        if client.call(method="GET", path="/api/status")["agent"] is not True:
            return ["the gateway does not report an agent"]
        mission = client.call(method="POST", path="/api/agent/missions", body={"text": scenario["text"]})
        mid = mission["id"]
        client.call(method="POST", path=f"/api/missions/{mid}/approve")
        client.call(method="POST", path=f"/api/missions/{mid}/agent/run")
        deadline = time.time() + RUN_TIMEOUT_S
        while time.time() < deadline:
            mission = client.call(method="GET", path=f"/api/missions/{mid}")
            if not mission["executing"]:
                break
            time.sleep(0.2)
        events = client.call(method="GET", path=f"/api/missions/{mid}/events?since=0")
        return check(scenario, mission, events, robot, report=folder / "reports" / f"{mid}.pdf")
    finally:
        gateway.shutdown()
        bridge.shutdown()


def check(scenario, mission, events, robot, report):
    problems = []
    if mission["executing"]:
        return [f"still running after {RUN_TIMEOUT_S} s"]
    if mission["state"] != scenario["state"]:
        problems.append(f"state {mission['state']}, expected {scenario['state']}")
    steps = sum(1 for line in events.splitlines() if '"agent.decision"' in line)
    if steps < 3:
        problems.append(f"only {steps} agent steps in the event log")
    for label, x, y in scenario["objects"]:
        found = mission["landmarks"].get(label)
        if not found or abs(found["x"] - x) > 0.1 or abs(found["y"] - y) > 0.1:
            problems.append(f"{label} stored as {found}, expected ({x}, {y})")
    if scenario["state"] == "done":
        if tuple(robot.pose) != HOME:
            problems.append(f"the robot ended at {robot.pose}, not home")
        if not (report.is_file() and report.read_bytes().startswith(b"%PDF")):
            problems.append("no PDF report")
    elif mission["landmarks"]:
        problems.append(f"claimed to find {sorted(mission['landmarks'])} in an empty warehouse")
    return problems


def main():
    failed = 0
    for scenario in SCENARIOS:
        with tempfile.TemporaryDirectory() as folder:
            problems = run_scenario(scenario, folder=Path(folder))
        failed += bool(problems)
        print("MOCK_MISSION", scenario["id"], "FAIL: " + "; ".join(problems) if problems else "ok", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
