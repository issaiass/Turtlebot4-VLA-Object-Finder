"""Turn a recorded pose log into rows for the trajectory error script (plan task 37-A.1). No ROS import.

A log from scripts/dev/pose_record_probe.py holds lists of [time, x, y, yaw] in simulation seconds: "odom" and
"truth" at a high rate, "amcl" and "slam" only when those publish (after the robot has moved some distance). Comparing
a pose that was published a while ago with the truth of now would count the drive since then as error. So each
published pose is turned into its correction of the odometry at its own stamp, and that correction is applied to the
odometry of the row's time, as a transform consumer sees it. Both estimates are treated the same way.
"""
import bisect
import math

from vlm_nav.fusion_compare import wrap

CORRECTED = ("amcl", "slam", "slam_noloop")
SHADOW_NODE = "slam_shadow"
NO_LOOP_NODE = "slam_shadow_noloop"  # also matched by the stop pattern of the first


def compose(a, b):
    """Pose b, given in the frame of pose a, in the frame that a is given in."""
    cos, sin = math.cos(a[2]), math.sin(a[2])
    return (a[0] + cos * b[0] - sin * b[1], a[1] + sin * b[0] + cos * b[1], wrap(a[2] + b[2]))


def inverse(pose):
    cos, sin = math.cos(pose[2]), math.sin(pose[2])
    return (-cos * pose[0] - sin * pose[1], sin * pose[0] - cos * pose[1], wrap(-pose[2]))


def at(samples, t):
    """The pose of a list of [t, x, y, yaw] (sorted by t) at time t, interpolated; the end sample outside the list."""
    times = [s[0] for s in samples]
    i = bisect.bisect_left(times, t)
    if i == 0:
        return tuple(samples[0][1:])
    if i == len(samples):
        return tuple(samples[-1][1:])
    before, after = samples[i - 1], samples[i]
    share = (t - before[0]) / (after[0] - before[0])
    return (before[1] + share * (after[1] - before[1]), before[2] + share * (after[2] - before[2]),
            wrap(before[3] + share * wrap(after[3] - before[3])))


def rows(log, rate_hz=10.0):
    """[{"t", "truth", "odom", "amcl", "slam"}] at most rate_hz a second, from the first truth sample on. An estimate
    is None until it has published once. A pose stamped before the first odometry sample is taken against that sample,
    which is right only if the robot stood still until then."""
    odom = sorted(log.get("odom", []))
    if not odom:
        return []
    corrections = {}
    for name in CORRECTED:
        published = sorted(log.get(name, []))
        corrections[name] = ([p[0] for p in published],
                             [compose(tuple(p[1:]), inverse(at(odom, p[0]))) for p in published])
    out, last = [], None
    for sample in sorted(log.get("truth", [])):
        t = sample[0]
        if last is not None and t - last < 1.0 / rate_hz - 1e-6:
            continue
        last = t
        here = at(odom, t)
        row = {"t": t, "truth": tuple(sample[1:]), "odom": here}
        for name, (stamps, found) in corrections.items():
            i = bisect.bisect_right(stamps, t)
            row[name] = compose(found[i - 1], here) if i else None
        out.append(row)
    return out


def shadow_params(slam, loop_closing=True, node=SHADOW_NODE, prefix="slam"):
    """Parameters of a second SLAM instance, from the parsed slam.yaml: no transform (AMCL keeps map -> odom), its
    own map frame "<prefix>_map", and loop closing on or off."""
    values = dict(slam["slam_toolbox"]["ros__parameters"])
    values.update({"transform_publish_period": 0.0, "map_frame": f"{prefix}_map", "do_loop_closing": bool(loop_closing),
                   "map_name": f"/{prefix}_map", "use_map_saver": False})
    return {node: {"ros__parameters": values}}
