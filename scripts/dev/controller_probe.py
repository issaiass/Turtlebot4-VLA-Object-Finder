"""Compare Nav2 local controllers on the same drives (plan tasks 32-C.2 and 32-C.3, docs/controller_comparison.md).

Runs inside the container of scripts/dev/kidnapped_robot.sh (simulator and navigation stack, no network), once for each
controller: CONTROLLER=dwb NAV_ARGS="controller:=dwb" NAV_OVERLAY=src. It sends goals straight to Nav2, so what is
measured is the controller and nothing the agent adds.

  controller_probe.py run OUT.jsonl SET...   sets: routes (the six healthy goals from the dock), baseline (the
                                             crossing, no obstacle), crossing (the same drive with a person-sized box
                                             that walks across the route, plan 30-D)

The robot is placed at the dock before each drive. During it, at 10 Hz, the true position is compared with the plan
Nav2 has at that moment, and the odometry speeds and the closest lidar return are kept (vlm_nav/controller_metrics.py).
One JSON line per drive.
"""
import json
import math
import os
import subprocess
import sys
import threading
import time

sys.path = [os.path.dirname(os.path.abspath(__file__)), *sys.path]
from kidnapped_robot import HEALTHY_GOALS, START, STOP, Truth, place, set_robot  # noqa: E402

DRIVE_LIMIT_S = 150.0
SAMPLE_S = 0.1
GOAL_M = 0.25  # xy_goal_tolerance of Nav2 in nav2.yaml
SUCCEEDED = 4  # action_msgs GoalStatus
CROSS = (-1.03, 0.09)  # where the route of the dock to the crossing passes the box's path (docs/moving_obstacle.md)
HEADING = (0.81, 0.59)
SIDE_M = 2.5
WALK_MPS = 0.4
TRIGGER_M = 1.4  # the box starts when the robot is this close to CROSS: a person arrives at the route as the robot does
MOVER = "/tmp/moving_obstacle_mover.py"


class Rig:
    """Subscriptions and the action client, spun on their own thread."""

    def __init__(self):
        import rclpy
        from nav2_msgs.action import NavigateToPose
        from nav_msgs.msg import Odometry, Path
        from rclpy.action import ActionClient
        from rclpy.executors import MultiThreadedExecutor
        from rclpy.parameter import Parameter
        from rclpy.qos import qos_profile_sensor_data
        from sensor_msgs.msg import LaserScan

        rclpy.init()
        self.node = rclpy.create_node("controller_probe", parameter_overrides=[Parameter("use_sim_time", value=True)])
        self.truth = Truth(self.node)
        self.plan, self.odom, self.scans = [], [], []
        self.recording = False
        self.node.create_subscription(Path, "/plan", self._on_plan, qos_profile=10)
        self.node.create_subscription(Odometry, "/odom", self._on_odom, qos_profile=10)
        self.node.create_subscription(LaserScan, "/scan", self._on_scan, qos_profile=qos_profile_sensor_data)
        self.client = ActionClient(self.node, NavigateToPose, "navigate_to_pose")
        self.goal_type = NavigateToPose.Goal
        self.executor = MultiThreadedExecutor(num_threads=4)
        self.executor.add_node(self.node)
        threading.Thread(target=self.executor.spin, daemon=True).start()

    def _on_plan(self, message):
        self.plan = [(p.pose.position.x, p.pose.position.y) for p in message.poses]

    def _on_odom(self, message):
        if self.recording:
            t = message.header.stamp.sec + message.header.stamp.nanosec * 1e-9
            self.odom.append((t, message.twist.twist.linear.x, message.twist.twist.angular.z))

    def _on_scan(self, message):
        if self.recording:
            self.scans.append(min((r for r in message.ranges if message.range_min < r < message.range_max),
                                  default=None))

    def goal(self, x, y):
        goal = self.goal_type()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x, goal.pose.pose.position.y = float(x), float(y)
        goal.pose.pose.orientation.w = 1.0
        return goal


def start_box():
    nx, ny = -HEADING[1], HEADING[0]  # a unit step across the route
    a = (CROSS[0] + SIDE_M * nx, CROSS[1] + SIDE_M * ny)
    b = (CROSS[0] - SIDE_M * nx, CROSS[1] - SIDE_M * ny)
    return subprocess.Popen(["python3", MOVER, f"{a[0]:.3f}", f"{a[1]:.3f}", f"{b[0]:.3f}", f"{b[1]:.3f}",
                             str(WALK_MPS), "0", "2"], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def drive(rig, controller, scenario, goal, with_box):
    from vlm_nav import controller_metrics as metrics

    truth = rig.truth
    place(truth, *START)
    time.sleep(1.0)
    rig.plan, rig.odom, rig.scans, errors = [], [], [], []
    send = rig.client.send_goal_async(rig.goal(*goal[:2]))
    box, box_started, positions = None, False, []
    t0, path0 = time.monotonic(), truth.path_m
    rig.recording = True
    while not send.done():
        time.sleep(0.02)
    handle = send.result()
    result = handle.get_result_async() if handle.accepted else None
    while result is not None and not result.done():
        here = truth.pose
        positions.append(here[:2])
        error = metrics.distance_to_path(here[:2], rig.plan)
        if error is not None:
            errors.append(error)
        if with_box and not box_started and math.dist(here[:2], CROSS) < TRIGGER_M:
            box, box_started = start_box(), True
        if time.monotonic() - t0 > DRIVE_LIMIT_S:
            handle.cancel_goal_async()
            break
        time.sleep(SAMPLE_S)
    rig.recording = False
    seconds = time.monotonic() - t0
    status = result.result().status if result is not None and result.done() else None
    time.sleep(1.5)
    if box is not None:
        box.wait(timeout=60)  # the box is removed when the mover ends, so the next drive starts clean
    odom = list(rig.odom)
    return {
        "controller": controller, "scenario": scenario, "goal": list(goal[:2]), "accepted": bool(handle.accepted),
        "status": status, "succeeded": status == SUCCEEDED, "seconds": round(seconds, ndigits=1),
        "within_tolerance": math.dist(truth.pose[:2], goal[:2]) <= GOAL_M,
        "true_distance_to_goal_m": round(math.dist(truth.pose[:2], goal[:2]), ndigits=3),
        "driven_m": round(truth.path_m - path0, ndigits=2), "box_started": box_started,
        "tracking": metrics.spread(errors),
        "smoothness": metrics.smoothness([o[0] for o in odom], [o[1] for o in odom], [o[2] for o in odom]),
        "clearance_m": metrics.clearance(rig.scans),
    }


def main():
    out, sets = sys.argv[2], sys.argv[3:]
    controller = os.environ.get("CONTROLLER", "rpp")
    repeats = int(os.environ.get("REPEATS", "1"))
    set_robot(*START)
    rig = Rig()
    time.sleep(8.0)
    if rig.truth.pose is None or rig.truth.amcl is None:
        sys.exit(f"missing input: truth {rig.truth.pose}, AMCL {rig.truth.amcl}")
    if not rig.client.wait_for_server(timeout_sec=90.0):
        sys.exit("Nav2 does not serve navigate_to_pose")
    plan = []
    for name in sets:
        if name == "routes":
            plan += [("routes", g, False) for _ in range(repeats) for g in HEALTHY_GOALS]
        elif name == "baseline":
            plan += [("baseline", STOP, False) for _ in range(repeats)]
        elif name == "crossing":
            plan += [("crossing", STOP, True) for _ in range(repeats)]
        else:
            sys.exit(f"unknown set {name}")
    with open(out, "a") as sink:
        for number, (scenario, goal, with_box) in enumerate(plan, start=1):
            try:
                record = drive(rig, controller, scenario, goal, with_box)
            except Exception as error:  # noqa: BLE001 - one bad drive must not lose the others
                record = {"controller": controller, "scenario": scenario, "invalid": f"{type(error).__name__}: {error}"}
            sink.write(json.dumps(record) + "\n")
            sink.flush()
            print(f"[{number}/{len(plan)}] {json.dumps(record)}", flush=True)
    os._exit(0)  # ROS shuts down with a core dump while its threads still run; every result is written by now


if __name__ == "__main__":
    main()
