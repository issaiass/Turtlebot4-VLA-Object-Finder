"""Does the agent robot report an arrival where the robot really is? (docs/scan_map_check.md)

Runs inside the container of scripts/dev/kidnapped_robot.sh (simulator and navigation stack, no network). It starts the
two sides of the real thing in one process: the gateway's RosExecutor, which scores every lidar scan and serves
/vlm_nav/arrival_check, and the agent's RobotExecutor, which drives with Nav2 and asks that service after each drive.

  agent_arrival_probe.py run OUT.jsonl SET...    sets: healthy (nobody moves the robot), standing (moved just before
                                                 the drive), driving (moved after MOVE_AFTER_M of the drive)

One JSON line per trial. A false arrival is `arrived` true with `true_distance_to_goal_m` over 0.5.
With VLM_SCAN_CHECK=0 the gateway serves no check, and the agent drives as it did before the check existed: that is
the baseline.
"""
import json
import math
import os
import sys
import threading
import time

sys.path = [os.path.dirname(os.path.abspath(__file__)), *sys.path]
from kidnapped_robot import (HEALTHY_GOALS, MOVE_AFTER_M, MOVES, START, STOP, Truth, place,  # noqa: E402
                             set_robot)

MISSION_LIMIT_S = 180.0
ARRIVED_M = 0.5
KIDNAPS = [move for move in MOVES if move[0] != "none"]


def trial(agent, gateway, truth, kind, label, move, goal):
    place(truth, *START)
    gateway.health.acknowledge(gateway.clock())  # the operator has confirmed the position
    agent.clear_stop()
    time.sleep(2.0)
    if kind == "standing":
        truth.move_by(*move)
        time.sleep(2.0)
    result = []
    worker = threading.Thread(target=lambda: result.append(agent.navigate(goal)))
    t0, path0, moved = time.monotonic(), truth.path_m, kind == "standing"
    worker.start()
    while worker.is_alive():
        if kind == "driving" and not moved and truth.path_m - path0 >= MOVE_AFTER_M:
            truth.move_by(*move)
            moved = True
        if time.monotonic() - t0 > MISSION_LIMIT_S:
            agent.request_stop()
            break
        time.sleep(0.05)
    worker.join(timeout=30)
    seconds = time.monotonic() - t0
    time.sleep(1.0)
    arrived = bool(result and result[0])
    return {
        "set": kind, "move": label, "move_applied": moved or kind == "healthy", "goal": list(goal),
        "arrived": arrived, "note": agent.last_navigate_note, "stop_requested": agent.stop_requested(),
        "gateway_fault": gateway.health.fault, "seconds": round(seconds, ndigits=1),
        "true_distance_to_goal_m": round(math.dist(truth.pose[:2], goal[:2]), ndigits=2),
        "believed_distance_to_goal_m": round(math.dist(truth.amcl[:2], goal[:2]), ndigits=2),
        "false_arrival": arrived and math.dist(truth.pose[:2], goal[:2]) > ARRIVED_M,
    }


def main():
    out, sets = sys.argv[2], sys.argv[3:]
    import rclpy

    from vlm_nav.robot_agent import RobotExecutor
    from vlm_nav.ros_executor import RosExecutor

    repeats = int(os.environ.get("REPEATS", "1"))
    set_robot(*START)
    gateway = RosExecutor({}, "http://127.0.0.1:1", "/tmp/arrival/photos")
    truth = Truth(gateway.node)
    agent = RobotExecutor({}, "http://127.0.0.1:1", photo_dir="/tmp/arrival/agent")
    time.sleep(8.0)
    if truth.pose is None or truth.amcl is None:
        sys.exit(f"missing input: truth {truth.pose}, AMCL {truth.amcl}")
    agent.wait_ready(timeout=60.0)
    print("check served:", os.environ.get("VLM_SCAN_CHECK", "1") != "0", flush=True)
    with open(out, "a") as sink:
        for kind in sets:
            plan = ([("none", (0, 0, 0), goal) for goal in HEALTHY_GOALS] if kind == "healthy"
                    else [(label, move, STOP) for label, move in KIDNAPS])
            for _ in range(repeats):
                for label, move, goal in plan:
                    try:
                        record = trial(agent, gateway, truth, kind, label, move, goal)
                    except Exception as error:  # noqa: BLE001 - one bad trial must not lose the others
                        record = {"set": kind, "move": label, "invalid": f"{type(error).__name__}: {error}"}
                    sink.write(json.dumps(record) + "\n")
                    sink.flush()
                    print(json.dumps(record), flush=True)
    agent.shutdown()
    gateway.shutdown()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
