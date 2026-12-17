"""The kidnapped-robot test (plan tasks 37-K.1 to 37-K.3, docs/kidnapped_robot.md).

Runs inside a container that holds both the simulator and the navigation stack: scripts/dev/kidnapped_robot.sh starts
one with no network, so the robot of the workshop stack is never touched. It teleports the robot and drives it.

  kidnapped_robot.py move DX DY DYAW_DEG   move the robot by this much in Gazebo and tell the localization nothing
  kidnapped_robot.py run OUT.jsonl SET...  run trial sets (standing, straight, driving, healthy, global, tags),
                                           one JSON line per trial

The true pose is the Gazebo pose of the robot model (/ground_truth/poses), which is in the same frame as the map.
Missions run through the real MissionService and RosExecutor, with one stop and no labels, so no model is needed.
"""
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time

SPAWN = (-3.0, -1.0)
START = (-3.0, -1.0, math.pi / 2)  # the dock, facing +y: tag 0 is outside the camera's view
STOP = (1.0, 0.0, 0.0)  # central crossing
# The dock, facing the stop: the drive needs no turn first.
STRAIGHT = (-3.0, -1.0, math.atan2(STOP[1] - SPAWN[1], STOP[0] - SPAWN[0]))
TAG_VIEW = (-2.8, -1.0, 0.0)  # 2.0 m in front of tag 0, facing it

MOVES = [("none", (0, 0, 0)), ("0.5 m", (0, 0.5, 0)), ("1 m", (0, 1.0, 0)), ("2 m", (0, 2.0, 0)),
         ("90 deg", (0, 0, 90)), ("180 deg", (0, 0, 180)), ("2 m and 90 deg", (0, 2.0, 90))]
GLOBAL_POSES = [(-3.0, -1.0, 90), (-3.0, 1.0, 0), (1.0, 0.0, 180), (0.0, 1.5, -90), (-4.0, 0.0, 45), (-6.0, -8.0, -90)]
TAG_OFFSETS_M = [0.5, 1.0, 1.4, 2.0, 3.0]

HEALTHY_GOALS = [(-3.0, 1.5), (0.0, 1.5), (-4.5, 0.5), (-6.0, -4.0), (3.0, 1.5), (-2.0, -3.0)]  # nobody moves the robot
IDLE_S = 15.0
MISSION_LIMIT_S = 180.0
MOVE_AFTER_M = 1.5
RECOVER_LIMIT_S = 90.0
TAG_LIMIT_S = 20.0
GOOD_M, GOOD_RAD, HOLD_S = 0.25, 0.2, 5.0


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def set_robot(x, y, yaw):
    request = (f'name: "turtlebot4" position {{x: {x:.3f} y: {y:.3f} z: 0.02}} '
               f"orientation {{z: {math.sin(yaw / 2):.5f} w: {math.cos(yaw / 2):.5f}}}")
    out = subprocess.run(["gz", "service", "-s", "/world/warehouse/set_pose", "--reqtype", "gz.msgs.Pose", "--reptype",
                          "gz.msgs.Boolean", "--timeout", "5000", "--req", request], capture_output=True, text=True)
    if "true" not in out.stdout:
        raise RuntimeError(f"Gazebo did not move the robot: {out.stdout} {out.stderr}")


class Truth:
    """True pose and AMCL pose, kept up to date by callbacks on `node`."""

    def __init__(self, node):
        from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
        from std_srvs.srv import Empty
        from tf2_msgs.msg import TFMessage
        from nav2_msgs.srv import ClearEntireCostmap

        self.pose = self.amcl = None
        self.path_m = 0.0
        self._index = None
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        node.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._on_amcl, latched)
        node.create_subscription(TFMessage, "/ground_truth/poses", self._on_truth, qos_profile=10)
        self._initial = node.create_publisher(PoseWithCovarianceStamped, "/initialpose", qos_profile=10)
        self._velocity = node.create_publisher(Twist, "/cmd_vel", qos_profile=10)
        self._message, self._twist = PoseWithCovarianceStamped, Twist
        self._empty = Empty
        self._nomotion = node.create_client(Empty, "/request_nomotion_update")
        self._global = node.create_client(Empty, "/reinitialize_global_localization")
        self._clear = [node.create_client(ClearEntireCostmap, f"/{n}_costmap/clear_entirely_{n}_costmap")
                       for n in ("local", "global")]
        self._clear_request = ClearEntireCostmap.Request

    def _on_amcl(self, m):
        p = m.pose.pose
        self.amcl = (p.position.x, p.position.y, yaw_of(p.orientation))

    def _on_truth(self, m):
        poses = [(t.transform.translation.x, t.transform.translation.y, yaw_of(t.transform.rotation))
                 for t in m.transforms]
        if self._index is None:
            near = [(math.dist(p[:2], SPAWN), i) for i, p in enumerate(poses)]
            if near and min(near)[0] <= 0.5:
                self._index = min(near)[1]
        if self._index is not None and self._index < len(poses):
            new = poses[self._index]
            if self.pose is not None and math.dist(new[:2], self.pose[:2]) < 0.2:  # a teleport is not distance driven
                self.path_m += math.dist(new[:2], self.pose[:2])
            self.pose = new

    def error(self):
        return math.dist(self.amcl[:2], self.pose[:2]), abs(wrap(self.amcl[2] - self.pose[2]))

    def move_by(self, dx, dy, dyaw_deg):
        x, y, yaw = self.pose
        set_robot(x + dx, y + dy, wrap(yaw + math.radians(dyaw_deg)))

    def tell(self, x, y, yaw):
        m = self._message()
        m.header.frame_id = "map"
        m.pose.pose.position.x, m.pose.pose.position.y = float(x), float(y)
        m.pose.pose.orientation.z, m.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        m.pose.covariance[0] = m.pose.covariance[7] = m.pose.covariance[35] = 0.05**2
        self._initial.publish(m)

    def turn(self, rate):
        t = self._twist()
        t.angular.z = float(rate)
        self._velocity.publish(t)

    def nomotion(self):
        self._nomotion.call_async(self._empty.Request())

    def scatter(self):
        self._global.call_async(self._empty.Request())

    def clear_costmaps(self):
        for client in self._clear:
            client.call_async(self._clear_request())


def place(truth, x, y, yaw):
    """Put the robot somewhere AND tell AMCL: the known-good state a trial starts from."""
    for _ in range(5):
        set_robot(x, y, yaw)
        time.sleep(1.0)
        truth.tell(x, y, yaw)
        time.sleep(1.5)
        truth.clear_costmaps()
        truth.nomotion()
        time.sleep(2.0)
        metres, radians = truth.error()
        if math.dist(truth.pose[:2], (x, y)) < 0.15 and metres < 0.15 and radians < 0.1:
            return
    raise RuntimeError(f"could not reach a good start state: truth {truth.pose}, AMCL {truth.amcl}")


def mission_trial(executor, service, truth, label, move, kind, goal=STOP):
    """`kind`: standing (moved before the mission), straight (the same, already facing the stop, with the tag localizer
    paused because it would see tag 0) or driving (moved after MOVE_AFTER_M of the drive)."""
    pids = localizer_pids() if kind == "straight" else []
    if kind == "straight" and not pids:
        raise RuntimeError("no tag_localizer process found")
    for pid in pids:
        os.kill(pid, signal.SIGSTOP)
    try:
        return _mission_trial(executor, service, truth, label, move, kind, goal)
    finally:
        for pid in pids:
            os.kill(pid, signal.SIGCONT)


def _mission_trial(executor, service, truth, label, move, kind, goal):
    while_driving = kind == "driving"
    from vlm_nav.mission import State, Stop

    place(truth, *(STRAIGHT if kind == "straight" else START))
    executor.health.acknowledge(executor.clock())
    time.sleep(2.0)
    idle_fault_s = None
    if not while_driving:
        truth.move_by(*move)
        t0 = time.monotonic()
        while time.monotonic() - t0 < IDLE_S:
            if idle_fault_s is None and executor.health.check(executor.clock()):
                idle_fault_s = round(time.monotonic() - t0, ndigits=1)
            time.sleep(0.1)
    error_before = truth.error()

    mission = service.create(f"kidnapped-robot trial: {label}")
    mission.move(State.PLANNING)
    mission.move(State.APPROVING)
    mission.stops = [Stop(id=1, x=goal[0], y=goal[1], yaw=0.0, reason="trial stop")]
    service.approve(mission.id)
    executor.last_navigate_note = ""  # navigate() does not clear it, and a trial must not report the last one's
    raised = []

    def run():
        try:
            service.run(mission.id)
        except Exception as error:  # recorded: in the gateway this is what leaves a mission in "running"
            raised.append(f"{type(error).__name__}: {error}")

    worker = threading.Thread(target=run)
    t0, path0 = time.monotonic(), truth.path_m
    worker.start()
    moved_at = None if while_driving else t0
    path_at_move = path0
    fault, fault_s, path_at_fault, timed_out = "", None, None, False
    while worker.is_alive():
        now = time.monotonic()
        if while_driving and moved_at is None and truth.path_m - path0 >= MOVE_AFTER_M:
            truth.move_by(*move)
            moved_at, path_at_move = time.monotonic(), truth.path_m
        if not fault and executor.health.fault:
            fault, path_at_fault = executor.health.fault, truth.path_m
            fault_s = round(now - (moved_at or t0), ndigits=1)
        if now - t0 > MISSION_LIMIT_S and not timed_out:
            timed_out = True
            executor.cancel()
        time.sleep(0.05)
    seconds = time.monotonic() - t0
    if not fault and executor.health.fault:
        fault, path_at_fault = executor.health.fault, truth.path_m
        fault_s = round(time.monotonic() - (moved_at or t0), ndigits=1)
    path_end = truth.path_m
    time.sleep(5.0)
    stop = mission.stops[0]
    record = {
        "set": kind, "move": label, "move_applied": moved_at is not None,
        "idle_fault_s": idle_fault_s, "fault": fault, "fault_s": fault_s,
        "error_before_mission_m_rad": [round(v, ndigits=3) for v in error_before],
        "driven_after_move_m": round(path_end - path_at_move, ndigits=2),
        "driven_after_fault_m": (None if path_at_fault is None
                                 else round(truth.path_m - path_at_fault, ndigits=2)),
        "driven_in_5s_after_return_m": round(truth.path_m - path_end, ndigits=2),
        "mission_state": mission.state.value, "stop_status": stop.status, "timed_out": timed_out,
        "raised": raised[0] if raised else "",
        "note": executor.last_navigate_note, "seconds": round(seconds, ndigits=1),
        "true_distance_to_stop_m": round(math.dist(truth.pose[:2], goal[:2]), ndigits=2),
        "believed_distance_to_stop_m": round(math.dist(truth.amcl[:2], goal[:2]), ndigits=2),
    }
    if raised:
        executor.cancel()  # the goal is still running in Nav2
    service.active = None
    return record


def global_trial(executor, truth, x, y, yaw_deg):
    yaw = math.radians(yaw_deg)
    place(truth, *START)
    set_robot(x, y, yaw)
    time.sleep(2.0)
    error_before = truth.error()
    truth.scatter()
    t0, good_since, recovered_s = time.monotonic(), None, None
    try:
        while time.monotonic() - t0 < RECOVER_LIMIT_S:
            truth.turn(0.5)
            time.sleep(0.1)
            metres, radians = truth.error()
            now = time.monotonic()
            if metres < GOOD_M and radians < GOOD_RAD and now - t0 > 2.0:
                good_since = good_since or now
                if now - good_since >= HOLD_S:
                    recovered_s = round(good_since - t0, ndigits=1)
                    break
            else:
                good_since = None
    finally:
        truth.turn(0.0)
    time.sleep(2.0)
    spread = executor.localization_report()["spread_m_rad"]
    return {"set": "global", "pose": [x, y, yaw_deg], "error_before_m_rad": [round(v, ndigits=3) for v in error_before],
            "recovered": recovered_s is not None, "recovered_s": recovered_s,
            "error_after_m_rad": [round(v, ndigits=3) for v in truth.error()], "spread_after_m_rad": spread}


def localizer_pids():
    found = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            try:
                argv = open(f"/proc/{entry}/cmdline", "rb").read().split(b"\0")
            except OSError:
                continue
            if any(part.endswith(b"/tag_localizer") for part in argv[:2]):
                found.append(int(entry))
    return found


def tag_trial(truth, offset):
    pids = localizer_pids()
    if not pids:
        raise RuntimeError("no tag_localizer process found")
    believed = (TAG_VIEW[0], TAG_VIEW[1] - offset, TAG_VIEW[2])
    for pid in pids:
        os.kill(pid, signal.SIGSTOP)
    try:
        place(truth, *believed)
        set_robot(*TAG_VIEW)
        time.sleep(2.0)
        error_before = truth.error()
    finally:
        for pid in pids:
            os.kill(pid, signal.SIGCONT)
    t0, recovered_s = time.monotonic(), None
    while time.monotonic() - t0 < TAG_LIMIT_S:
        metres, radians = truth.error()
        if metres < GOOD_M and radians < GOOD_RAD:
            recovered_s = round(time.monotonic() - t0, ndigits=1)
            break
        time.sleep(0.1)
    time.sleep(3.0)
    return {"set": "tags", "offset_m": offset, "error_before_m_rad": [round(v, ndigits=3) for v in error_before],
            "recovered": recovered_s is not None and truth.error()[0] < GOOD_M, "recovered_s": recovered_s,
            "error_after_m_rad": [round(v, ndigits=3) for v in truth.error()]}


def main():
    command = sys.argv[1]
    if command == "move":
        import rclpy

        rclpy.init()
        node = rclpy.create_node("kidnapped_robot")
        truth = Truth(node)
        deadline = time.monotonic() + 15
        while truth.pose is None:
            if time.monotonic() > deadline:
                sys.exit("no true pose received (the robot must be near its spawn point when this starts)")
            rclpy.spin_once(node, timeout_sec=0.2)
        truth.move_by(*map(float, sys.argv[2:5]))
        print("moved; nothing was published to the localization")
        return

    from pathlib import Path

    from vlm_nav.mission_service import MissionService
    from vlm_nav.ros_executor import RosExecutor

    out, sets = sys.argv[2], sys.argv[3:]
    only = os.environ.get("ONLY_MOVES", "")
    repeats = int(os.environ.get("REPEATS", "2"))
    set_robot(*START)  # the true pose is picked out as the model near the spawn point, so the robot must be there
    executor = RosExecutor({}, "http://127.0.0.1:1", "/tmp/kidnap/photos")
    executor.go_home = lambda: True  # the trial ends at the stop
    service = MissionService(Path("/tmp/kidnap"), executor)
    truth = Truth(executor.node)
    time.sleep(8.0)
    if truth.pose is None or truth.amcl is None:
        sys.exit(f"missing input: truth {truth.pose}, AMCL {truth.amcl}")
    moves = [m for m in MOVES if not only or m[0] in only.split(",")]
    trials = []
    for _ in range(repeats):
        for name in sets:
            if name in ("standing", "straight", "driving"):
                trials += [lambda m=m, k=name: mission_trial(executor, service, truth, m[0], m[1], k)
                           for m in moves]
            elif name == "healthy":
                trials += [lambda g=g: mission_trial(executor, service, truth, f"none, to {g}", (0, 0, 0), "healthy", g)
                           for g in HEALTHY_GOALS]
            elif name == "global":
                trials += [lambda p=p: global_trial(executor, truth, *p) for p in GLOBAL_POSES]
            elif name == "tags":
                trials += [lambda o=o: tag_trial(truth, o) for o in TAG_OFFSETS_M]
            else:
                sys.exit(f"unknown set {name}")
    with open(out, "a") as handle:
        for number, trial in enumerate(trials, start=1):
            try:
                record = trial()
            except Exception as error:  # a broken trial is recorded as broken and the rest still run
                record = {"invalid": f"{type(error).__name__}: {error}"}
            handle.write(json.dumps(record) + "\n")
            handle.flush()
            print(f"[{number}/{len(trials)}] {json.dumps(record)}", flush=True)


if __name__ == "__main__":
    main()
