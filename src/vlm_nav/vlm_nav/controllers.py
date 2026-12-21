"""The Nav2 local controller, chosen by one launch argument (plan 32-C.1).

The project drives with Regulated Pure Pursuit (`rpp`), the controller in `nav2.yaml`. For the comparison in
docs/controller_comparison.md the same file can be turned into one for DWB (`dwb`) or MPPI (`mppi`). Only the
`FollowPath` block changes. Everything that bounds the motion stays: the velocity smoother (0.25 m/s, 0.4 m/s^2,
0.6 rad/s, 0.6 rad/s^2), the collision monitor, the goal checker and the costmaps, so the three are compared under the
same limits. Each controller is given the cruise speed and the turning speed of the Regulated Pure Pursuit block and
the acceleration limits of the smoother.

`cruise_speed` and `turn_speed` read those two numbers back out of any of the three blocks. The envelope check at start
(`envelope.py`) and the speed filter of the keepout areas (`areas.py`) use them, so a switched controller is still
checked.
"""
import copy

CONTROLLERS = ('rpp', 'dwb', 'mppi')
DEFAULT_CONTROLLER = 'rpp'
RPP_PLUGIN = 'nav2_regulated_pure_pursuit_controller::RegulatedPurePursuitController'
DWB_PLUGIN = 'dwb_core::DWBLocalPlanner'
MPPI_PLUGIN = 'nav2_mppi_controller::MPPIController'
REVERSE_MPS = 0.05  # the smoother's min_velocity: the controllers may back out this fast and no faster
HORIZON_S = 2.8  # how far ahead MPPI looks: its own default (56 steps of 0.05 s)


def _first(follow, *names):
    for name in names:
        if name in follow:
            return float(follow[name])
    raise KeyError(f"none of {names} in the FollowPath block (plugin {follow.get('plugin')})")


def cruise_speed(follow):
    """The top forward speed (m/s) a FollowPath block asks for, whichever controller it is."""
    return _first(follow, 'desired_linear_vel', 'max_vel_x', 'vx_max')


def turn_speed(follow):
    """The turning speed (rad/s) a FollowPath block asks for."""
    return _first(follow, 'rotate_to_heading_angular_vel', 'max_vel_theta', 'wz_max')


def limits_of(config):
    """The numbers every controller is given: the file's Regulated Pure Pursuit block and velocity smoother."""
    follow = config['controller_server']['ros__parameters']['FollowPath']
    smoother = config['velocity_smoother']['ros__parameters']
    return {'speed': cruise_speed(follow), 'turn': turn_speed(follow),
            'period': 1.0 / float(config['controller_server']['ros__parameters']['controller_frequency']),
            'accel': float(smoother['max_accel'][0]), 'accel_turn': float(smoother['max_accel'][2]),
            'decel': -float(smoother['max_decel'][0]), 'decel_turn': -float(smoother['max_decel'][2])}


def dwb(limits):
    return {
        'plugin': DWB_PLUGIN, 'debug_trajectory_details': False,
        'min_vel_x': 0.0, 'min_vel_y': 0.0, 'max_vel_x': limits['speed'], 'max_vel_y': 0.0,
        'max_vel_theta': limits['turn'], 'min_speed_xy': 0.0, 'max_speed_xy': limits['speed'], 'min_speed_theta': 0.0,
        'acc_lim_x': limits['accel'], 'acc_lim_y': 0.0, 'acc_lim_theta': limits['accel_turn'],
        'decel_lim_x': -limits['decel'], 'decel_lim_y': 0.0, 'decel_lim_theta': -limits['decel_turn'],
        'vx_samples': 20, 'vy_samples': 1, 'vtheta_samples': 20, 'sim_time': 1.7,
        'linear_granularity': 0.05, 'angular_granularity': 0.025, 'transform_tolerance': 0.2,
        'xy_goal_tolerance': 0.25, 'trans_stopped_velocity': 0.05, 'short_circuit_trajectory_evaluation': True,
        'stateful': True,
        'critics': ['RotateToGoal', 'Oscillation', 'BaseObstacle', 'GoalAlign', 'PathAlign', 'PathDist', 'GoalDist'],
        'BaseObstacle.scale': 0.02, 'PathAlign.scale': 32.0, 'PathAlign.forward_point_distance': 0.1,
        'GoalAlign.scale': 24.0, 'GoalAlign.forward_point_distance': 0.1, 'PathDist.scale': 32.0,
        'GoalDist.scale': 24.0, 'RotateToGoal.scale': 32.0, 'RotateToGoal.slowing_factor': 5.0,
        'RotateToGoal.lookahead_time': -1.0,
    }


def mppi(limits):
    def critic(weight, **more):
        return {'enabled': True, 'cost_power': 1, 'cost_weight': weight, **more}

    return {
        # MPPI refuses to start when its step is shorter than the controller's period ("Controller period more then
        # model dt"), so the step is the period and the number of steps gives the same look-ahead.
        'plugin': MPPI_PLUGIN, 'time_steps': round(HORIZON_S / limits['period']), 'model_dt': limits['period'],
        'batch_size': 2000,
        'vx_std': 0.2, 'vy_std': 0.2, 'wz_std': 0.4,
        'vx_max': limits['speed'], 'vx_min': -REVERSE_MPS, 'vy_max': 0.5, 'wz_max': limits['turn'],
        'ax_max': limits['accel'], 'ax_min': -limits['decel'], 'ay_max': 0.5, 'az_max': limits['accel_turn'],
        'iteration_count': 1, 'prune_distance': 1.7, 'transform_tolerance': 0.1, 'temperature': 0.3, 'gamma': 0.015,
        'motion_model': 'DiffDrive', 'visualize': False, 'regenerate_noises': True,
        'critics': ['ConstraintCritic', 'CostCritic', 'GoalCritic', 'GoalAngleCritic', 'PathAlignCritic',
                    'PathFollowCritic', 'PathAngleCritic', 'PreferForwardCritic'],
        'ConstraintCritic': critic(weight=4.0),
        'GoalCritic': critic(weight=5.0, threshold_to_consider=1.4),
        'GoalAngleCritic': critic(weight=3.0, threshold_to_consider=0.5),
        'PreferForwardCritic': critic(weight=5.0, threshold_to_consider=0.5),
        'CostCritic': critic(weight=3.81, critical_cost=300.0, consider_footprint=False, collision_cost=1000000.0,
                             near_goal_distance=1.0, trajectory_point_step=2),
        'PathAlignCritic': critic(weight=14.0, max_path_occupancy_ratio=0.05, trajectory_point_step=4,
                                  threshold_to_consider=0.5, offset_from_furthest=20, use_path_orientations=False),
        'PathFollowCritic': critic(weight=5.0, offset_from_furthest=5, threshold_to_consider=1.4),
        'PathAngleCritic': critic(weight=2.0, offset_from_furthest=4, threshold_to_consider=0.5,
                                  max_angle_to_furthest=1.0, mode=0),
    }


def with_controller(config, name):
    """A copy of the loaded Nav2 parameters with the `FollowPath` controller `name`. `rpp` returns the file as it is."""
    if name not in CONTROLLERS:
        raise ValueError(f"controller must be one of {CONTROLLERS}, not {name!r}")
    if name == 'rpp':
        return config
    limits = limits_of(config)
    changed = copy.deepcopy(config)
    changed['controller_server']['ros__parameters']['FollowPath'] = (dwb if name == 'dwb' else mppi)(limits)
    return changed
