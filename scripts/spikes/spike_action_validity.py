#!/usr/bin/env python3
"""Spike A (plan epic 0, story 0.2): how reliably does the model pick a valid next action?

50 fixed situations. Each gives an instruction, the known landmarks and zones, the last result,
and the set of ACCEPTABLE actions. The model answers one JSON action. The script records:
- validity: parses as JSON, uses a known action, has the right arguments, and is legal in the state;
- acceptance: the valid action is one of the acceptable actions for the situation;
- latency per answer.

Draft action set (to be finalised in epic 1): look, search_step, goto_zone, goto_landmark,
rotate, remember, ask_user, finish, stop.
Run: python3 scripts/spikes/spike_action_validity.py --url http://127.0.0.1:8081 --out artifacts/spike_a.json
"""

import argparse
import json
import sys
import time
import urllib.request

ACTIONS = {
    "look": {},
    "search_step": {"strategy": ("greedy", "random")},
    "goto_zone": {"zone": str},
    "goto_landmark": {"landmark": str},
    "rotate": {"degrees": float},
    "remember": {"name": str},
    "ask_user": {"message": str},
    "finish": {},
    "stop": {},
}
ZONES = ["aisle a", "aisle b", "dock"]
INSTRUCTIONS = [
    "find the standing person, then the red chair, then return home",
    "find the girl sitting on the green chair",
    "go to the dock and turn 360 degrees",
    "search the warehouse for the blue barrel",
    "bring me the red chair",
]


def situations():
    """50 deterministic situations: instruction x landmark state x last result."""
    results = [
        ("nothing found yet", "no landmarks yet"),
        ("target not found in this view", "no landmarks yet"),
        ("target found at the last look", "landmark standing person saved"),
        ("navigation failed: no path", "landmark standing person saved"),
    ]
    landmarks = [[], ["standing person"], ["standing person", "green chair"]]
    cases = []
    i = 0
    for instruction in INSTRUCTIONS:
        for landmark_set in landmarks:
            for result, _ in results:
                i += 1
                if len(cases) == 50:
                    return cases
                cases.append(build_case(i, instruction, landmark_set, result))
    return cases


def build_case(index, instruction, landmarks, result):
    acceptable = {"look", "search_step", "ask_user"}
    if "target found" in result:
        acceptable = {"remember", "look", "goto_landmark"}
    if "navigation failed" in result:
        acceptable = {"search_step", "goto_zone", "ask_user"}
    if "return home" in instruction and landmarks:
        acceptable |= {"goto_zone"}
    return {
        "id": index,
        "instruction": instruction,
        "landmarks": landmarks,
        "result": result,
        "zones": ZONES,
        "acceptable": sorted(acceptable),
    }


def prompt(case):
    return (
        "You control a robot in a warehouse. Choose the next single action.\n"
        f'Instruction: {case["instruction"]}\n'
        f'Known landmarks: {case["landmarks"] or "none"}\n'
        f'Zones: {", ".join(case["zones"])}\n'
        f'Last result: {case["result"]}\n'
        "Actions: look; search_step(strategy: greedy|random); goto_zone(zone); "
        "goto_landmark(landmark); rotate(degrees); remember(name); ask_user(message); finish; stop.\n"
        'Return only JSON: {"action": "<name>", "args": {...}}.'
    )


def ask(url, text):
    body = {
        "model": "qwen3-vl:4b-instruct",
        "temperature": 0,
        "max_tokens": 128,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}],
    }
    request = urllib.request.Request(
        url + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=180) as response:
        message = json.load(response)["choices"][0]["message"]
    return message.get("content") or "", time.monotonic() - started


def check(answer, case):
    """Return (valid, accepted, reason) for one answer."""
    try:
        data = json.loads(answer)
    except (TypeError, ValueError):
        return False, False, "not JSON"
    if not isinstance(data, dict) or set(data) - {"action", "args"}:
        return False, False, "bad envelope"
    name = data.get("action")
    if name not in ACTIONS:
        return False, False, f"unknown action {name!r}"
    args = data.get("args", {}) or {}
    spec = ACTIONS[name]
    if set(args) != set(spec):
        return False, False, "wrong argument names"
    for key, kind in spec.items():
        value = args[key]
        if isinstance(kind, tuple):
            if value not in kind:
                return False, False, f"bad value for {key}"
        elif kind is str:
            if not isinstance(value, str) or not value.strip():
                return False, False, f"bad {key}"
        elif kind is float:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False, False, f"bad {key}"
    if name == "goto_zone" and args["zone"] not in case["zones"]:
        return False, False, "unknown zone"
    if name == "goto_landmark" and args["landmark"] not in case["landmarks"]:
        return False, False, "unknown landmark"
    return True, name in case["acceptable"], "ok"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--out", default="artifacts/spike_a.json")
    args = parser.parse_args(argv)
    cases = situations()
    rows, failures = [], {}
    for case in cases:
        try:
            answer, latency = ask(args.url, prompt(case))
        except OSError:
            answer, latency = "", 0.0
            failures.setdefault("request error", 0)
            failures["request error"] += 1
        valid, accepted, reason = check(answer, case)
        if not valid:
            failures[reason] = failures.get(reason, 0) + 1
        rows.append(
            {
                "id": case["id"],
                "valid": valid,
                "accepted": accepted,
                "reason": reason,
                "latency_s": round(latency, 2),
                "answer": answer[:200],
            }
        )
    n = len(rows)
    summary = {
        "cases": n,
        "valid": sum(r["valid"] for r in rows),
        "valid_rate": round(sum(r["valid"] for r in rows) / n, 3),
        "accepted": sum(r["accepted"] for r in rows),
        "accepted_rate": round(sum(r["accepted"] for r in rows) / n, 3),
        "median_latency_s": sorted(r["latency_s"] for r in rows)[n // 2],
        "failure_reasons": failures,
        "model": "qwen3-vl:4b-instruct",
        "rows": rows,
    }
    import pathlib

    pathlib.Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(args.out).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
