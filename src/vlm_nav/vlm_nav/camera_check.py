"""Camera calibration and mount check, made once at start (plan task 34-C, docs/camera_check.md).

Three questions, in this order, and the first that fails gives the reason code:

  1. CAMERA_DATA_MISSING        no camera info, no depth image or no transform came in the time allowed.
  2. CAMERA_INTRINSICS_MISMATCH the camera info (size, focal lengths, optical centre) differs from what is expected.
  3. CAMERA_EXTRINSICS_MISMATCH the camera to base transform differs from the expected mount.
  4. CAMERA_FLOOR_MISMATCH      the floor seen in the depth image is not where the transform says it is: this checks the
                                transform against the world, not against a stored copy of it.

Questions 2 to 4 are all asked and all reported; the code is the first failure. The floor test is skipped, and
the result says so, when the camera does not see enough floor (a wall in front, for example): a transform cannot be
judged from a floor that is not there. A failed check refuses the depth pipeline: the depth obstacle layer is left
out of the costmaps at launch and the agent refuses to place a sighting from depth. The check is pure (numpy only);
main() connects it to ROS.
"""
import json
import math
import time
from pathlib import Path

import numpy as np

from vlm_nav.reasons import (CAMERA_DATA_MISSING, CAMERA_EXTRINSICS_MISMATCH, CAMERA_FLOOR_MISMATCH,
                             CAMERA_INTRINSICS_MISMATCH)
from vlm_nav.tag_localizer import transform_matrix

CAMERA_CHECK_TOPIC = "/vlm_nav/camera_check"  # the result as JSON, latched
LAUNCH_GRACE_S = 20.0  # past the wait for the camera: the child process starts and ends
OFFSET_PARTS = 6
RESULT_FILE = "/tmp/vlm_camera_check.json"  # where the launch leaves the result for the agent (same container)
RANSAC_TRIALS = 200
MAX_FLOOR_SLOPE = math.tan(math.radians(20))  # a plane steeper than this is a wall or a ramp, not the floor
UNIT = 1.0
PLANE_POINTS = 3  # points that make a plane
MAX_FLOOR_OFFSET_M = 0.5  # and a plane this far from the base is not the floor either
PIXEL_STEP = 2


def load_expected(path):
    import yaml
    with open(path) as handle:
        return yaml.safe_load(handle)["camera"]


def rotation_angle_deg(a, b):
    """The angle of the rotation that takes orientation a to orientation b (4x4 or 3x3 matrices)."""
    relative = np.asarray(a)[:3, :3].T @ np.asarray(b)[:3, :3]
    cosine = (np.trace(relative) - UNIT) / 2.0
    return math.degrees(math.acos(max(-UNIT, min(UNIT, cosine))))


def problem(*, code, what, measured, expected, tolerance, unit):
    return {"code": code, "what": what, "measured": measured, "expected": expected, "tolerance": tolerance,
            "unit": unit}


def check_intrinsics(k, width, height, expected):
    """Problems with the camera info. k is the row-major 3x3 matrix of the camera info (9 numbers)."""
    want, tol = expected["intrinsics"], expected["tolerances"]
    found = []
    if (int(width), int(height)) != (want["width"], want["height"]):
        found.append(problem(code=CAMERA_INTRINSICS_MISMATCH, what="image size", measured=[int(width), int(height)],
                             expected=[want["width"], want["height"]], tolerance=0, unit="px"))
    for name, value in (("fx", k[0]), ("fy", k[4])):
        if abs(value - want[name]) > tol["focal_relative"] * want[name]:
            found.append(problem(code=CAMERA_INTRINSICS_MISMATCH, what=name, measured=round(value, ndigits=3),
                                 expected=want[name], tolerance=tol["focal_relative"] * want[name], unit="px"))
    for name, value in (("cx", k[2]), ("cy", k[5])):
        if abs(value - want[name]) > tol["centre_px"]:
            found.append(problem(code=CAMERA_INTRINSICS_MISMATCH, what=name, measured=round(value, ndigits=3),
                                 expected=want[name], tolerance=tol["centre_px"], unit="px"))
    return found


def check_extrinsics(base_to_camera, expected):
    """Problems with the camera to base transform (a 4x4 matrix) against the expected mount."""
    want, tol = expected["extrinsics"], expected["tolerances"]
    reference = transform_matrix(want["translation"], want["quaternion"])
    found = []
    offsets = np.asarray(base_to_camera)[:3, 3] - reference[:3, 3]
    for axis, offset in zip("xyz", offsets):
        if abs(offset) > tol["translation_m"]:
            found.append(problem(code=CAMERA_EXTRINSICS_MISMATCH, what=f"mount {axis}",
                                 measured=round(float(offset), ndigits=4), expected=0.0,
                                 tolerance=tol["translation_m"], unit="m off"))
    angle = rotation_angle_deg(reference, base_to_camera)
    if angle > tol["rotation_deg"]:
        found.append(problem(code=CAMERA_EXTRINSICS_MISMATCH, what="mount rotation",
                             measured=round(angle, ndigits=3), expected=0.0, tolerance=tol["rotation_deg"],
                             unit="deg off"))
    return found


def floor_points(depth, k, base_to_camera, expected):
    """Points of the depth image in the base frame, in the range band, as a 3 x N array."""
    low, high = expected["floor"]["range_m"]
    rows, cols = np.mgrid[0:depth.shape[0]:PIXEL_STEP, 0:depth.shape[1]:PIXEL_STEP]
    z = depth[::PIXEL_STEP, ::PIXEL_STEP]
    usable = np.isfinite(z) & (z >= low) & (z <= high)
    x = (cols[usable] - k[2]) / k[0] * z[usable]
    y = (rows[usable] - k[5]) / k[4] * z[usable]
    camera = np.stack([x, y, z[usable], np.ones(int(usable.sum()))])
    return (np.asarray(base_to_camera) @ camera)[:3]


def fit_floor(points, expected, seed=0):
    """The floor plane z = a x + b y + c in the base frame, by RANSAC and then least squares on its points.

    Returns None when too few points lie on one near-level plane. Otherwise: height_m (c, the floor's height at the
    base), pitch_deg (slope forward), roll_deg (slope sideways) and the point counts."""
    floor = expected["floor"]
    if points.shape[1] < max(PLANE_POINTS, floor["min_points"]):
        return None
    rng = np.random.default_rng(seed)
    best, best_count = None, 0
    for _ in range(RANSAC_TRIALS):
        sample = points[:, rng.choice(points.shape[1], size=PLANE_POINTS, replace=False)]
        design = np.column_stack([sample[0], sample[1], np.ones(PLANE_POINTS)])
        try:
            a, b, c = np.linalg.solve(design, sample[2])
        except np.linalg.LinAlgError:
            continue
        if math.hypot(a, b) > MAX_FLOOR_SLOPE or abs(c) > MAX_FLOOR_OFFSET_M:
            continue
        count = int((np.abs(points[2] - (a * points[0] + b * points[1] + c)) < floor["inlier_m"]).sum())
        if count > best_count:
            best, best_count = (a, b, c), count
    if best is None or best_count < floor["min_points"]:
        return None
    a, b, c = best
    inliers = np.abs(points[2] - (a * points[0] + b * points[1] + c)) < floor["inlier_m"]
    design = np.column_stack([points[0][inliers], points[1][inliers], np.ones(int(inliers.sum()))])
    a, b, c = np.linalg.lstsq(design, points[2][inliers], rcond=None)[0]
    return {"height_m": round(float(c), ndigits=4), "pitch_deg": round(math.degrees(math.atan(a)), ndigits=3),
            "roll_deg": round(math.degrees(math.atan(b)), ndigits=3), "inliers": best_count,
            "points": int(points.shape[1])}


def check_floor(fit, expected):
    tol = expected["tolerances"]
    found = []
    if abs(fit["height_m"]) > tol["floor_height_m"]:
        found.append(problem(code=CAMERA_FLOOR_MISMATCH, what="floor height at the base", measured=fit["height_m"],
                             expected=0.0, tolerance=tol["floor_height_m"], unit="m"))
    for name in ("pitch_deg", "roll_deg"):
        if abs(fit[name]) > tol["floor_tilt_deg"]:
            found.append(problem(code=CAMERA_FLOOR_MISMATCH, what=f"floor {name[:-4]}", measured=fit[name],
                                 expected=0.0, tolerance=tol["floor_tilt_deg"], unit="deg"))
    return found


def run_check(expected, k=None, width=None, height=None, base_to_camera=None, depth=None, checked_at=None):
    """The whole check on what came in (None for what did not). Returns a plain dict, JSON-ready."""
    result = {"checked_at": checked_at, "passed": False, "code": "", "problems": [], "floor_verified": False,
              "floor": None}
    inputs = (("camera info", k), ("depth image", depth), ("camera transform", base_to_camera))
    missing = [name for name, value in inputs if value is None]
    if missing:
        result["code"] = CAMERA_DATA_MISSING
        result["problems"] = [problem(code=CAMERA_DATA_MISSING, what=f"no {name}", measured=None, expected=None,
                                      tolerance=None, unit="") for name in missing]
        return result
    problems = check_intrinsics(k, width, height, expected) + check_extrinsics(base_to_camera, expected)
    fit = fit_floor(floor_points(depth, k, base_to_camera, expected), expected)
    result["floor"] = fit
    if fit is not None:
        result["floor_verified"] = True
        problems += check_floor(fit, expected)
    result["problems"] = problems
    result["passed"] = not problems
    order = [CAMERA_INTRINSICS_MISMATCH, CAMERA_EXTRINSICS_MISMATCH, CAMERA_FLOOR_MISMATCH]
    result["code"] = next((c for c in order if any(p["code"] == c for p in problems)), "")
    return result


def explain(result):
    """One sentence for the operator."""
    if result["passed"]:
        note = "" if result["floor_verified"] else " (the floor was not in view: mount not checked)"
        return "camera check passed" + note
    first = result["problems"][0]
    return (f"camera check failed ({result['code']}): {first['what']}"
            + ("" if first["measured"] is None else f" is {first['measured']}, expected {first['expected']}"
               f" within {first['tolerance']} {first['unit']}"))


def depth_allowed(path=RESULT_FILE):
    """(allowed, code, message) for the agent. No result file means no check was made (a mock run): allowed."""
    try:
        result = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return True, "", ""
    if result.get("passed"):
        return True, "", ""
    return False, result.get("code", ""), explain(result)


def write_result(result, path=RESULT_FILE):
    Path(path).write_text(json.dumps(result, sort_keys=True))


def run_at_launch(expected_path, out=RESULT_FILE):  # pragma: no cover - needs the running stack
    """The check in a child process (it needs its own ROS context), made before Nav2 starts. Returns the result dict.

    A check that cannot be made (timed out, crashed, no result file) is a failed check: CAMERA_DATA_MISSING."""
    import subprocess
    import sys

    expected = load_expected(expected_path)
    Path(out).unlink(missing_ok=True)  # an earlier run's result must never stand in for this one
    try:
        subprocess.run([sys.executable, "-m", "vlm_nav.camera_check", "--expected", str(expected_path), "--out", out],
                       timeout=expected["start"]["wait_s"] + LAUNCH_GRACE_S, check=False)
        return json.loads(Path(out).read_text())
    except (subprocess.TimeoutExpired, OSError, ValueError):
        result = run_check(expected, checked_at=None)
        write_result(result, out)
        return result


def publish(path=RESULT_FILE):  # pragma: no cover - runs in the application container
    """Publish the result file on CAMERA_CHECK_TOPIC, latched, and stay up so late subscribers get it."""
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from std_msgs.msg import String

    rclpy.init()
    node = Node("camera_check_report")
    publisher = node.create_publisher(String, CAMERA_CHECK_TOPIC, qos_profile=QoSProfile(
        depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    publisher.publish(String(data=Path(path).read_text()))
    rclpy.spin(node)


def perturbed_urdf(text, offset):
    """The robot description with the camera's mount changed, for the simulator's fault injection (plan 34-C.3).

    Only the copy given to robot_state_publisher is changed, never the model in Gazebo, so the transform tree then
    claims a camera pose the camera does not have. offset is "dx,dy,dz,droll,dpitch,dyaw" (m and degrees), all zero
    or empty for none (a launch argument cannot be empty, so the simulation passes zeros)."""
    import re

    if not offset or not offset.strip():
        return text
    values = [float(v) for v in offset.split(",")]
    if len(values) != OFFSET_PARTS:
        raise ValueError(f"camera_tf_offset needs {OFFSET_PARTS} numbers (dx,dy,dz,droll,dpitch,dyaw), got {offset!r}")
    if not any(values):
        return text  # no offset: the description stays exactly as it was
    shift, tilt = values[:3], [math.radians(v) for v in values[3:]]
    pattern = re.compile(r'(<joint name="oakd_rgb_camera_joint".*?<origin\s+)rpy="[^"]*"\s+xyz="[^"]*"', re.DOTALL)
    replaced, count = pattern.subn(
        lambda m: f'{m.group(1)}rpy="{tilt[0]} {tilt[1]} {tilt[2]}" xyz="{shift[0]} {shift[1]} {shift[2]}"', text)
    if count != 1:
        raise ValueError("the camera joint oakd_rgb_camera_joint was not found in the robot description")
    return replaced


def collect_and_check(expected, wait_s=None):  # pragma: no cover - needs the running stack
    """Wait for the camera info, depth frames and the transform, then check. Returns the result dict."""
    import datetime

    import rclpy
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import CameraInfo, Image
    from tf2_ros import Buffer, TransformListener

    wait_s = expected["start"]["wait_s"] if wait_s is None else wait_s
    frames_needed = expected["start"]["frames"]
    rclpy.init()
    node = Node("camera_check")
    info, frames = [], []
    node.create_subscription(CameraInfo, expected["info_topic"], info.append, qos_profile_sensor_data)
    node.create_subscription(Image, expected["depth_topic"], frames.append, qos_profile_sensor_data)
    buffer = Buffer()
    TransformListener(buffer, node)
    transform = None
    end = time.time() + wait_s
    while time.time() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
        if transform is None:
            try:
                optical = frames[-1].header.frame_id if frames else None
                if optical:
                    t = buffer.lookup_transform(expected["base_frame"], optical, rclpy.time.Time()).transform
                    transform = (t.translation, t.rotation)
            except Exception:  # not there yet
                pass
        if info and transform and len(frames) >= frames_needed:
            break
    stamp = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"
    depth = None
    if frames:
        stack = []
        for frame in frames[-frames_needed:]:
            image = np.frombuffer(frame.data, dtype=np.float32 if frame.encoding == "32FC1" else np.uint16)
            image = image.reshape(frame.height, frame.width).astype(np.float32)
            stack.append(image / (1000.0 if frame.encoding == "16UC1" else 1.0))
        depth = np.nanmedian(np.stack(stack), axis=0) if len(stack) > 1 else stack[0]
    matrix = None
    if transform:
        tr, q = transform
        matrix = transform_matrix((tr.x, tr.y, tr.z), (q.x, q.y, q.z, q.w))
    result = run_check(expected, k=list(info[-1].k) if info else None, width=info[-1].width if info else None,
                       height=info[-1].height if info else None, base_to_camera=matrix, depth=depth, checked_at=stamp)
    node.destroy_node()
    rclpy.shutdown()
    return result


def make_parser():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--expected", help="config/camera.yaml")
    parser.add_argument("--out", default=RESULT_FILE, help="where to write the result")
    parser.add_argument("--wait", type=float, default=None, help="seconds to wait for the camera")
    parser.add_argument("--publish", metavar="FILE", help="publish the result in FILE on the latched topic and stay up")
    return parser


def main(argv=None):  # pragma: no cover - runs in the application container
    parser = make_parser()
    args, _ros_arguments = parser.parse_known_args(argv)  # a launched node also gets --ros-args and a node name
    if args.publish:
        publish(args.publish)
        return 0
    if not args.expected:
        parser.error("--expected is needed to make the check")
    result = collect_and_check(load_expected(args.expected), args.wait)
    write_result(result, args.out)
    print(explain(result), flush=True)
    return 0 if result["passed"] else 1


if __name__ == "__main__":  # pragma: no cover
    import sys
    sys.exit(main())
