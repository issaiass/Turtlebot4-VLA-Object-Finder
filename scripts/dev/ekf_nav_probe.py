"""Does Nav2 drive better when it steers by the EKF pose? (plan tasks 37-F.1 and 37-F.2, docs/ekf_in_nav2.md)

Runs inside the container of scripts/dev/kidnapped_robot.sh (simulator and navigation stack, no network). Start that
script twice, once as it is and once with NAV_ARGS="nav_pose:=ekf" (and NAV_OVERLAY=src while the change is not in the
image), so the same routes run with the switch off and on.

  ekf_nav_probe.py run OUT.jsonl SET...    sets: startup (nothing moves: how the stack comes up), routes (the six
                                           healthy goals, each driven from the dock), freeze (the same drives, with
                                           AMCL stopped for FREEZE_S after FREEZE_AFTER_M of driving)

Every drive is the real agent robot (RobotExecutor) asking Nav2. During it the probe samples, at 10 Hz, three estimates
against the true pose of the Gazebo model: the TF pose of base_link in map (what Nav2 steers by, whoever publishes it),
the AMCL pose and the EKF pose. One JSON line per trial.
"""
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time

sys.path = [os.path.dirname(os.path.abspath(__file__)), *sys.path]
from kidnapped_robot import HEALTHY_GOALS, START, Truth, place, set_robot, wrap, yaw_of  # noqa: E402

MISSION_LIMIT_S = 180.0
SAMPLE_S = 0.1
SETTLE_LIMIT_S = 30.0
SETTLED_M = 0.15
ARRIVED_M = 0.25  # the goal tolerance of Nav2 in nav2.yaml
FREEZE_S = 3.5  # below the 4 s bond timeout of Nav2's lifecycle manager, which would otherwise shut Nav2 down
FREEZE_AFTER_M = 1.5


class Estimates:
    """The TF pose and the EKF pose, kept up to date, next to the AMCL and true poses of `Truth`."""

    def __init__(self, gateway):
        from nav_msgs.msg import Odometry

        from tf2_msgs.msg import TFMessage

        self.gateway, self.ekf, self.map_odom = gateway, None, 0
        gateway.node.create_subscription(Odometry, "/ekf/filtered", self._on_ekf, qos_profile=10)
        gateway.node.create_subscription(TFMessage, "/tf", self._on_tf, qos_profile=100)

    def _on_ekf(self, message):
        p = message.pose.pose
        self.ekf = (p.position.x, p.position.y, yaw_of(p.orientation))

    def _on_tf(self, message):
        self.map_odom += sum(1 for t in message.transforms if t.header.frame_id == "map" and t.child_frame_id == "odom")

    def tf(self):
        """base_link in map as TF says, the pose Nav2 steers by; None while the transform is not there."""
        from rclpy.time import Time

        try:
            t = self.gateway._tf.lookup_transform("map", "base_link", Time()).transform
        except Exception:  # not published yet, or just stale: no sample
            return None
        return (t.translation.x, t.translation.y, yaw_of(t.rotation))


def errors(truth, estimate):
    """(metres, radians) of an estimate against the true pose, or None when there is no estimate."""
    if estimate is None or truth is None:
        return None
    return math.dist(estimate[:2], truth[:2]), abs(wrap(estimate[2] - truth[2]))


def summary(samples):
    """Mean, 95th percentile and maximum of a list of metres; None when empty."""
    if not samples:
        return None
    ordered = sorted(samples)
    return {"mean": round(sum(ordered) / len(ordered), ndigits=3),
            "p95": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))], ndigits=3),
            "max": round(ordered[-1], ndigits=3), "n": len(ordered)}


def sample(truth, estimates, into):
    for name, estimate in (("tf", estimates.tf()), ("amcl", truth.amcl), ("ekf", estimates.ekf)):
        error = errors(truth.pose, estimate)
        if error is not None:
            into[name].append(error)


def report(into):
    return {name: {"position_m": summary([e[0] for e in values]), "heading_rad": summary([e[1] for e in values])}
            for name, values in into.items()}


def parameter(node, name):
    """`ros2 param get` of one node parameter, as the text it prints."""
    out = subprocess.run(["ros2", "param", "get", node, name], capture_output=True, text=True, timeout=30)
    return (out.stdout or out.stderr).strip()


def startup_trial(truth, estimates, seconds=20.0):
    """Nothing moves. Who publishes map -> odom, and how far off is each estimate once the robot has been placed?"""
    settings = {"amcl tf_broadcast": parameter("/amcl", "tf_broadcast"),
                "ekf publish_tf": parameter("/ekf_filter_node", "publish_tf")}
    place(truth, *START)
    into = {"tf": [], "amcl": [], "ekf": []}
    t0, missing, seen0 = time.monotonic(), 0, estimates.map_odom
    while time.monotonic() - t0 < seconds:
        if estimates.tf() is None:
            missing += 1
        sample(truth, estimates, into)
        time.sleep(SAMPLE_S)
    return {"set": "startup", "seconds": seconds, "tf_missing_samples": missing, "settings": settings,
            "map_to_odom_per_s": round((estimates.map_odom - seen0) / seconds, ndigits=1), "errors": report(into)}


def settle(truth, estimates):
    """Seconds until the TF pose is within SETTLED_M of the truth after `place`; None if it never was."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < SETTLE_LIMIT_S:
        error = errors(truth.pose, estimates.tf())
        if error is not None and error[0] < SETTLED_M:
            return round(time.monotonic() - t0, ndigits=1)
        time.sleep(SAMPLE_S)
    return None


def amcl_pids():
    found = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                argv = open(f"/proc/{entry}/cmdline", "rb").read().split(b"\0")
            except OSError:
                continue
            if any(part.endswith(b"/amcl") for part in argv[:2]):
                found.append(int(entry))
    return found


def route_trial(agent, gateway, truth, estimates, goal, freeze_s=0.0):
    """One drive from the dock. With `freeze_s`, AMCL is stopped that long once the robot has driven FREEZE_AFTER_M."""
    pids = amcl_pids() if freeze_s else []
    if freeze_s and not pids:
        raise RuntimeError("no amcl process found")
    try:
        return _route_trial(agent, gateway, truth, estimates, goal, freeze_s, pids)
    finally:
        for pid in pids:  # never leave AMCL stopped
            os.kill(pid, signal.SIGCONT)


def _route_trial(agent, gateway, truth, estimates, goal, freeze_s, pids):
    place(truth, *START)
    gateway.health.acknowledge(gateway.clock())
    agent.clear_stop()
    settled_s = settle(truth, estimates)
    time.sleep(1.0)
    into = {"tf": [], "amcl": [], "ekf": []}
    result = []
    worker = threading.Thread(target=lambda: result.append(agent.navigate(goal)))
    t0, path0 = time.monotonic(), truth.path_m
    worker.start()
    frozen_at, resumed = None, False
    while worker.is_alive():
        if freeze_s and frozen_at is None and truth.path_m - path0 >= FREEZE_AFTER_M:
            for pid in pids:
                os.kill(pid, signal.SIGSTOP)
            frozen_at = time.monotonic()
        if frozen_at is not None and not resumed and time.monotonic() - frozen_at >= freeze_s:
            for pid in pids:
                os.kill(pid, signal.SIGCONT)
            resumed = True
        sample(truth, estimates, into)
        if time.monotonic() - t0 > MISSION_LIMIT_S:
            agent.request_stop()
            break
        time.sleep(SAMPLE_S)
    worker.join(timeout=30)
    seconds = time.monotonic() - t0
    time.sleep(1.5)
    true_distance = math.dist(truth.pose[:2], goal[:2])
    tf_now = estimates.tf()
    return {
        "set": "freeze" if freeze_s else "routes", "goal": list(goal), "freeze_s": freeze_s,
        "froze": frozen_at is not None, "settled_s": settled_s, "arrived": bool(result and result[0]),
        "note": agent.last_navigate_note, "seconds": round(seconds, ndigits=1),
        "driven_m": round(truth.path_m - path0, ndigits=2),
        "true_distance_to_goal_m": round(true_distance, ndigits=3),
        "within_tolerance": true_distance <= ARRIVED_M,
        "believed_distance_to_goal_m": None if tf_now is None else round(math.dist(tf_now[:2], goal[:2]), ndigits=3),
        "errors": report(into),
    }


def main():
    out, sets = sys.argv[2], sys.argv[3:]
    import rclpy

    from vlm_nav.robot_agent import RobotExecutor
    from vlm_nav.ros_executor import RosExecutor

    repeats = int(os.environ.get("REPEATS", "1"))
    set_robot(*START)
    gateway = RosExecutor({}, "http://127.0.0.1:1", "/tmp/ekfnav/photos")
    truth = Truth(gateway.node)
    estimates = Estimates(gateway)
    agent = RobotExecutor({}, "http://127.0.0.1:1", photo_dir="/tmp/ekfnav/agent")
    time.sleep(8.0)
    if truth.pose is None:
        sys.exit(f"missing input: truth {truth.pose}")
    agent.wait_ready(timeout=90.0)
    plan = []
    for name in sets:
        if name == "startup":
            plan.append(lambda: startup_trial(truth, estimates))
        elif name == "routes":
            plan += [lambda g=g: route_trial(agent, gateway, truth, estimates, g) for _ in range(repeats)
                     for g in HEALTHY_GOALS]
        elif name == "freeze":
            plan += [lambda g=g: route_trial(agent, gateway, truth, estimates, g, freeze_s=FREEZE_S)
                     for _ in range(repeats) for g in HEALTHY_GOALS]
        else:
            sys.exit(f"unknown set {name}")
    with open(out, "a") as sink:
        for number, trial in enumerate(plan, start=1):
            try:
                record = trial()
            except Exception as error:  # noqa: BLE001 - one bad trial must not lose the others
                record = {"invalid": f"{type(error).__name__}: {error}"}
            sink.write(json.dumps(record) + "\n")
            sink.flush()
            print(f"[{number}/{len(plan)}] {json.dumps(record)}", flush=True)
    agent.shutdown()
    gateway.shutdown()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
