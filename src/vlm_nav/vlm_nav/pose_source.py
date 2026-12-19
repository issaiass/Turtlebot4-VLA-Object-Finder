"""Who publishes the transform `map -> odom`, and so which pose estimate Nav2 steers by (plan 37-F.1).

Nav2 does not read a pose topic. It asks TF where `base_link` is in `map`, and that answer is `map -> odom` (one
publisher) chained with `odom -> base_link` (the base). So "Nav2 uses the EKF pose" means one thing: the EKF publishes
`map -> odom` and AMCL does not. Two publishers of the same transform would make it jump between two estimates, so the
switch changes both at once.

  amcl  AMCL publishes map -> odom (the default, and what the project did until 37-F). The EKF publishes nothing.
  ekf   The EKF publishes map -> odom. AMCL still runs and its pose is the EKF's absolute input, but AMCL's own
        transform is switched off.

The transform is future-dated by TRANSFORM_AHEAD_S. Nav2 asks TF for the latest time, and a map -> odom stamped with
the filter's own time is always a little in the past: the first runs with the EKF aborted 3 of 18 drives with "Lookup
would require extrapolation into the future" (docs/ekf_in_nav2.md). AMCL does the same thing for the same reason
(its `transform_tolerance`), so this is what a publisher of map -> odom has to do.

Until the EKF has had a measurement it would publish a pose of zero. The robot starts at AMCL's initial pose, not at the
origin, so the filter is started there; otherwise Nav2 would come up believing the robot is at the origin.
"""
import math

NAV_POSE_CHOICES = ('amcl', 'ekf')
DEFAULT_NAV_POSE = 'amcl'
# Where the simulated robot starts and where AMCL is told it is (x, y in metres, yaw in radians).
INITIAL_POSE = (-3.0, -1.0, 0.0)
TRANSFORM_AHEAD_S = 0.1  # how far the EKF's map -> odom is dated into the future; AMCL's tolerance is 1.0 s


def ekf_initial_state(pose=INITIAL_POSE):
    """The 15 numbers of robot_localization's `initial_state`: position and heading, everything else zero."""
    x, y, yaw = pose
    state = [0.0] * 15
    state[0], state[1], state[5] = float(x), float(y), float(math.atan2(math.sin(yaw), math.cos(yaw)))
    return state


def localization_settings(nav_pose, pose=INITIAL_POSE):
    """What the launch file sets for one choice: `{'amcl': {...}, 'ekf': {...}, 'ekf_needed': bool}`.

    The dictionaries are node parameters laid over the parameter files, so the files keep the values for the default.
    """
    if nav_pose not in NAV_POSE_CHOICES:
        raise ValueError(f"nav_pose must be one of {NAV_POSE_CHOICES}, not {nav_pose!r}")
    amcl = {'initial_pose.x': float(pose[0]), 'initial_pose.y': float(pose[1])}
    if nav_pose == 'amcl':
        return {'amcl': amcl, 'ekf': {}, 'ekf_needed': False}
    amcl['tf_broadcast'] = False
    return {'amcl': amcl, 'ekf_needed': True,
            'ekf': {'publish_tf': True, 'transform_time_offset': TRANSFORM_AHEAD_S,
                    'initial_state': ekf_initial_state(pose)}}
