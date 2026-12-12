"""Plan 30-D.1/30-D.2: drive to a goal with Nav2 and record what the robot does. Runs in the application container.

Prints STARTED when the goal is sent (the host starts the obstacle then), records 10 samples a second (speed,
collision monitor action, pose, plan updates) and the behaviour tree's node changes, and writes a JSON file.
Usage: moving_obstacle_probe.py GX GY OUT.json [BEHAVIOR_TREE.xml] [TIMEOUT_S]
"""
import json
import math
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.action import NavigateToPose
from nav2_msgs.msg import BehaviorTreeLog, CollisionMonitorState
from nav_msgs.msg import Odometry, Path
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data

ACTIONS = {0: "do_nothing", 1: "stop", 2: "slowdown", 3: "approach", 4: "limit"}
TIMEOUT_S = 120.0


def main():
    goal_x, goal_y, out = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
    tree = sys.argv[4] if len(sys.argv) > 4 else ""
    timeout = float(sys.argv[5]) if len(sys.argv) > 5 else TIMEOUT_S
    events = []
    t0 = time.time()
    rclpy.init()
    node = Node("moving_obstacle_probe")
    state = {"v": 0.0, "pose": None, "yaw": 0.0, "action": 0, "plans": 0, "path_end": None}
    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL, reliability=ReliabilityPolicy.RELIABLE)

    def on_plan(message):
        state["plans"] += 1
        state["path_end"] = len(message.poses)

    def on_pose(message):
        position, turn = message.pose.pose.position, message.pose.pose.orientation
        state.update(pose=(position.x, position.y), yaw=2.0 * math.atan2(turn.z, turn.w))

    node.create_subscription(Odometry, "/odom", lambda m: state.update(v=m.twist.twist.linear.x),
                             qos_profile=qos_profile_sensor_data)
    node.create_subscription(PoseWithCovarianceStamped, "/amcl_pose",
                             on_pose, qos_profile=latched)
    node.create_subscription(CollisionMonitorState, "/collision_monitor_state",
                             lambda m: state.update(action=m.action_type), qos_profile=10)
    node.create_subscription(Path, "/plan", on_plan, qos_profile=10)

    def on_tree(message):
        for change in message.event_log:
            if change.current_status != change.previous_status:
                events.append({"t": round(time.time() - t0, ndigits=2), "node": change.node_name,
                               "from": change.previous_status, "to": change.current_status})

    node.create_subscription(BehaviorTreeLog, "/behavior_tree_log", on_tree, qos_profile=10)
    client = ActionClient(node, NavigateToPose, "/navigate_to_pose")
    client.wait_for_server(10)
    for _ in range(20):
        rclpy.spin_once(node, timeout_sec=0.1)
    start = state["pose"]
    goal = NavigateToPose.Goal()
    goal.pose.header.frame_id = "map"
    goal.pose.pose.position.x, goal.pose.pose.position.y = goal_x, goal_y
    goal.pose.pose.orientation.w = 1.0
    goal.behavior_tree = tree
    t0 = time.time()

    sent = client.send_goal_async(goal)
    rclpy.spin_until_future_complete(node, sent)
    handle = sent.result()
    print(f"POSE {start[0]} {start[1]} {state['yaw']}", flush=True)  # the host reads the transform from it
    print("STARTED", flush=True)
    result = handle.get_result_async()
    samples = []
    while not result.done() and time.time() - t0 < timeout:
        rclpy.spin_once(node, timeout_sec=0.05)
        if not samples or time.time() - t0 - samples[-1]["t"] >= 0.1:
            pose = state["pose"] or (0.0, 0.0)
            samples.append({
                "t": round(time.time() - t0, ndigits=2), "v": round(abs(state["v"]), ndigits=3),
                "x": round(pose[0], ndigits=2), "y": round(pose[1], ndigits=2),
                "monitor": ACTIONS.get(state["action"], "?"), "plans": state["plans"]})
    status = result.result().status if result.done() else None
    if status is None:
        handle.cancel_goal_async()
    end = state["pose"]
    summary = {
        "goal": [goal_x, goal_y], "start": start, "end": end, "status": status, "reached": status == 4,
        "seconds": round(time.time() - t0, ndigits=1), "plan_updates": state["plans"],
        "end_error_m": None if end is None else round(math.hypot(end[0] - goal_x, end[1] - goal_y), ndigits=2),
        "samples": samples, "tree": tree, "events": events,
    }
    json.dump(summary, open(out, "w"))
    print("DONE", status, flush=True)


if __name__ == "__main__":
    main()
