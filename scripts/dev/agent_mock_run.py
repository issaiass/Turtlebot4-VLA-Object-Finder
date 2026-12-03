#!/usr/bin/env python3
"""Run the dynamic agent on the mock warehouse with the real model (no robot, no ROS).

The model chooses each action from the prompt. The loop validates, acts on the simulated world,
and records every decision. Output: artifacts/agent_mock_run.json.
Run with: ./.venv/bin/python scripts/dev/agent_mock_run.py --url http://127.0.0.1:8081
"""

import argparse
import json
import pathlib
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src" / "vlm_nav"))

from vlm_nav.agent_loop import AgentLoop  # noqa: E402
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject  # noqa: E402

GRID = [(x, y) for x in (3.0, 6.0, 9.0, 12.0) for y in (0.0, 3.0, 6.0)]
ZONES = {"home dock": (0.0, 0.0), "central crossing": (6.0, 3.0)}
SCENARIOS = {
    "red chair near start": ([("red chair", (3.0, 0.0))], ["red chair"]),
    "two objects": ([("red chair", (3.0, 3.0)), ("blue barrel", (9.0, 3.0))], ["red chair", "blue barrel"]),
    "absent object": ([], ["red chair"]),
}


def make_decider(url, instruction_text):
    def decide(prompt):
        body = {
            "model": "qwen3-vl:4b-instruct",
            "temperature": 0,
            "max_tokens": 96,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}]}],
        }
        request = urllib.request.Request(
            url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)["choices"][0]["message"].get("content") or ""

    return decide


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--out", default="artifacts/agent_mock_run.json")
    args = parser.parse_args(argv)
    results = {}
    for name, (placements, required) in SCENARIOS.items():
        world = MockWorld(
            zones=ZONES,
            viewpoints=GRID,
            objects=[WorldObject(label, x, y) for label, (x, y) in placements],
            home=(0.0, 0.0),
        )
        instruction = f'find {" and the ".join(required)}'
        executor = WorldExecutor(world, start=(0.0, 0.0), decide=make_decider(args.url, instruction))
        loop = AgentLoop(executor, required, max_steps=40, clock=time.monotonic)
        started = time.monotonic()
        report = loop.run(instruction)
        rejected = sum(1 for entry in report.log if entry["kind"] == "rejected")
        results[name] = {
            "status": report.status,
            "reason": report.reason,
            "steps": report.steps,
            "seconds": round(time.monotonic() - started, 1),
            "rejected_answers": rejected,
            "landmarks": report.landmarks,
            "log": report.log,
        }
        print(f"{name}: {report.status} in {report.steps} steps, {rejected} rejected answers")
    pathlib.Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
