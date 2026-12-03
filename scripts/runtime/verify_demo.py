#!/usr/bin/env python3
"""Verify the running demo through its HTTP API: HTTP → VLM → ROS action → navigation.

Simulation mode checks one real goal. Mock mode also checks search, concurrent
rejection, and cancellation. Exits 0 on success and 1 on the first failed check.
"""

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request

REQUEST_TIMEOUT_S = 310
READY_TIMEOUT_S = 180
CANCELED = 5  # action_msgs/GoalStatus value for a canceled goal.
MOCK_PROMPT = "go to the red chair"
SIMULATION_PROMPT = "go to the blue barrel"


class VerificationError(Exception):
    """A check failed; the message says what was observed."""


def check(condition, message):
    if not condition:
        raise VerificationError(message)


def request(url, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    http_request = urllib.request.Request(url + path, data, {"Content-Type": "application/json"})
    return urllib.request.urlopen(http_request, timeout=REQUEST_TIMEOUT_S)


def get_json(url, path):
    with request(url, path) as response:
        return json.load(response)


def post_cancel(url):
    with request(url, "/cancel", {}) as response:
        check(json.load(response).get("cancellation_requested") is True, "Cancellation was not accepted.")


def stream_goal(url, prompt, navigating=None, motion_state="navigating"):
    """Submit an instruction and return (terminal_event, all_events) from the NDJSON stream."""
    events = []
    with request(url, "/infer", {"prompt": prompt}) as response:
        for line in response:
            if not line.strip():
                continue
            event = json.loads(line)
            events.append(event)
            if navigating is not None and event.get("status") == motion_state:
                navigating.set()
    terminal = [event for event in events if event["type"] in ("done", "error")]
    check(len(terminal) == 1, f"Expected exactly one terminal event: {events}")
    return terminal[0], events


def start_goal(url, prompt, navigating=None, motion_state="navigating"):
    """Run stream_goal on a thread. Returns the thread and a list that receives its result."""
    results = []
    thread = threading.Thread(target=lambda: results.append(stream_goal(url, prompt, navigating, motion_state)))
    thread.start()
    return thread, results


def has_status(events, status):
    return any(event.get("status") == status for event in events)


def count_status(events, status):
    return sum(event.get("status") == status for event in events)


def wait_ready(url):
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            status = get_json(url, "/status")
            if status["ready"] and not status.get("busy") and status.get("stationary"):
                return status
        except OSError:
            pass
        time.sleep(1)
    raise VerificationError("Application did not become ready.")


def wait_until_busy(url, attempts=100):
    for _ in range(attempts):
        if get_json(url, "/status").get("busy"):
            return
        time.sleep(0.05)
    raise VerificationError("Cancellation test never observed an active goal.")


def check_video_feed(url):
    with request(url, "/video_feed") as response:
        check(b"Content-Type: image/jpeg" in response.read(64), "Camera stream did not start.")


def check_direct_goal(url, prompt, expect_search):
    result, events = stream_goal(url, prompt)
    check(result.get("success") is True, f"Goal did not succeed: {result}")
    check(has_status(events, "thinking"), f"No thinking status: {events}")
    check(has_status(events, "navigating"), f"No navigating status: {events}")
    if expect_search:
        check(has_status(events, "searching_navigation"), f"No search motion: {events}")
        check(count_status(events, "thinking") >= 2, f"Expected several camera checks: {events}")
    print("Pipeline result:", json.dumps(result), flush=True)


def check_mock_search(url):
    result, events = stream_goal(url, "go to the hidden chair")
    check(result.get("success") is True, f"Hidden target was not found: {result}")
    check(has_status(events, "searching_navigation"), f"No search motion: {events}")
    check(count_status(events, "thinking") >= 2, f"Expected several camera checks: {events}")
    print("Previously unseen target found after a turn.", flush=True)


def check_missing_object(url):
    result, events = stream_goal(url, "go to the missing object")
    check(any("Viewpoint 2/" in event.get("text", "") for event in events), f"No second viewpoint: {events}")
    check(not result.get("success"), f"Missing object was reported found: {result}")
    check("not found" in result["message"].lower(), f"Unexpected failure message: {result}")


def check_concurrent_rejection(url):
    try:
        request(url, "/infer", {"prompt": "home"})
    except urllib.error.HTTPError as error:
        check(error.code == 409, f"Expected HTTP 409 for a concurrent goal, got {error.code}")
        return
    raise VerificationError("Concurrent goal unexpectedly accepted.")


def check_cancel_during_approach(url, prompt):
    navigating = threading.Event()
    thread, results = start_goal(url, prompt, navigating)
    try:
        wait_until_busy(url)
        check_concurrent_rejection(url)
        check(navigating.wait(30), "No live Nav2 feedback before cancellation.")
        post_cancel(url)
    finally:
        thread.join(timeout=150)
    check(results and results[0][0].get("action_status") == CANCELED, f"Goal was not canceled: {results}")


def check_cancel_during_search(url):
    searching = threading.Event()
    thread, results = start_goal(url, "go to the missing object", searching, "searching_navigation")
    check(searching.wait(30), "Search motion never started.")
    post_cancel(url)
    thread.join(timeout=30)
    check(results and results[0][0].get("action_status") == CANCELED, f"Search was not canceled: {results}")


def run_checks(args):
    print("Readiness:", json.dumps(wait_ready(args.url)), flush=True)
    check_video_feed(args.url)
    check_direct_goal(args.url, args.prompt, args.expect_search)
    if args.mode == "mock":
        check_mock_search(args.url)
        check_missing_object(args.url)
        check_cancel_during_approach(args.url, args.prompt)
        check_cancel_during_search(args.url)
        print("Bounded map search, busy rejection, approach cancellation, and search cancellation passed.", flush=True)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Web bridge base URL.")
    parser.add_argument("--mode", choices=["mock", "simulation"], default="mock")
    parser.add_argument(
        "--expect-search", action="store_true", help="Require search motion and multiple camera checks before success."
    )
    parser.add_argument("--prompt", help="Visible target. Defaults: simulation person, mock red chair.")
    args = parser.parse_args(argv)
    if args.prompt is None:
        args.prompt = SIMULATION_PROMPT if args.mode == "simulation" else MOCK_PROMPT
    return args


def main(argv=None):
    args = parse_args(argv)
    try:
        run_checks(args)
    except (VerificationError, urllib.error.URLError) as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 1
    print("Verification passed. Mode:", args.mode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
