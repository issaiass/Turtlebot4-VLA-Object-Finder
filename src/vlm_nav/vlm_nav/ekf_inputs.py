"""Inputs for the EKF (plan task 33-F.1, docs/ekf_fusion.md).

robot_localization trusts the covariance of every message it fuses. Two of the three sources cannot be trusted with
theirs: the simulated odometry and IMU carry no usable covariance, and AMCL's collapses to about 1e-13 while the
robot stands still (measured 2026-12-12), which would make the filter believe the pose exactly. This node republishes
the three inputs with covariances that have a floor:

  /odom      -> /ekf/odom       velocities only (forward, sideways = 0, yaw rate), fixed variances
  /imu       -> /ekf/imu        yaw rate only (orientation is ignored: it is in the world frame, not the map frame)
  /amcl_pose -> /ekf/amcl_pose  position and heading, variances never below the floors

The floors are chosen, not measured on a robot: they say how much the filter should believe each source, and they are
the main thing to tune. The numbers are in the constants below.
"""
import copy

# Standard deviations the filter is told to assume (variance = std squared).
ODOM_VX_STD = 0.05  # m/s
ODOM_VY_STD = 0.05  # m/s: the base cannot move sideways, so this measurement is vy = 0
ODOM_YAW_RATE_STD = 0.1  # rad/s: wheel odometry heading is the weak part (docs/localization_uncertainty.md)
IMU_YAW_RATE_STD = 0.01  # rad/s: the simulated gyro has noise 0.002; the floor keeps the filter from over-trusting
AMCL_XY_STD_FLOOR = 0.15  # m: AMCL's spread while driving is 0.09 to 0.3 m
AMCL_YAW_STD_FLOOR = 0.1  # rad
UNUSED_VARIANCE = 1e3  # for the fields the filter is told to ignore, so they cannot be mistaken for exact


def floored(covariance, floors):
    """A copy of a row-major 6x6 covariance (list of 36) with the diagonal entries raised to the floors.

    floors maps a diagonal index (0 x, 7 y, 35 yaw) to the smallest variance allowed."""
    result = list(covariance)
    for index, floor in floors.items():
        result[index] = max(result[index], floor)
    return result


def amcl_covariance(covariance):
    return floored(covariance, {0: AMCL_XY_STD_FLOOR**2, 7: AMCL_XY_STD_FLOOR**2, 35: AMCL_YAW_STD_FLOOR**2})


def odom_twist_covariance():
    """vx, vy (zero for this base) and the yaw rate are believed to the stated spread; the rest is unused."""
    result = [0.0] * 36
    for index in (0, 7, 14, 21, 28, 35):
        result[index] = UNUSED_VARIANCE
    result[0] = ODOM_VX_STD**2
    result[7] = ODOM_VY_STD**2
    result[35] = ODOM_YAW_RATE_STD**2
    return result


def imu_angular_velocity_covariance():
    """A 3x3 row-major covariance: the yaw rate is believed to the stated spread; the other axes are unused."""
    result = [0.0] * 9
    for index in (0, 4, 8):
        result[index] = UNUSED_VARIANCE
    result[8] = IMU_YAW_RATE_STD**2
    return result


STARTUP_REPEAT_S = 15.0  # how long the last AMCL pose is repeated, so a filter that starts late still gets it
STARTUP_REPEAT_PERIOD_S = 1.0


def repeat_amcl(now, started):
    """True while the last AMCL pose should be sent again (the first seconds after this node starts).

    AMCL publishes only when the robot moves, and the filter may subscribe after the first message. Repeating beyond
    this window would feed a stale pose to the filter as if it were a new measurement, for example during an AMCL
    stall, so it stops."""
    return now - started <= STARTUP_REPEAT_S


def relay_odom(message):
    """The odometry message with covariances the filter can use."""
    out = copy.deepcopy(message)
    out.twist.covariance = odom_twist_covariance()
    out.pose.covariance = [UNUSED_VARIANCE if i % 7 == 0 else 0.0 for i in range(36)]  # the pose is not fused
    return out


def relay_imu(message):
    out = copy.deepcopy(message)
    out.angular_velocity_covariance = imu_angular_velocity_covariance()
    out.orientation_covariance = [-1.0] + [0.0] * 8  # REP 145: -1 first means "no orientation"
    out.linear_acceleration_covariance = [UNUSED_VARIANCE if i % 4 == 0 else 0.0 for i in range(9)]
    return out


def relay_amcl(message):
    out = copy.deepcopy(message)
    out.pose.covariance = amcl_covariance(list(message.pose.covariance))
    return out


def main(args=None):  # pragma: no cover - runs in the application container
    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from nav_msgs.msg import Odometry
    from rclpy.node import Node
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
    from sensor_msgs.msg import Imu

    rclpy.init(args=args)
    node = Node("ekf_inputs", parameter_overrides=[rclpy.parameter.Parameter("use_sim_time", value=True)])
    odom_pub = node.create_publisher(Odometry, "/ekf/odom", qos_profile=10)
    imu_pub = node.create_publisher(Imu, "/ekf/imu", qos_profile=10)
    amcl_pub = node.create_publisher(PoseWithCovarianceStamped, "/ekf/amcl_pose", qos_profile=10)
    node.create_subscription(Odometry, "/odom", lambda m: odom_pub.publish(relay_odom(m)),
                             qos_profile=qos_profile_sensor_data)
    node.create_subscription(Imu, "/imu", lambda m: imu_pub.publish(relay_imu(m)),
                             qos_profile=qos_profile_sensor_data)
    latest = {}

    def on_amcl(message):
        latest["pose"] = relay_amcl(message)
        amcl_pub.publish(latest["pose"])

    # AMCL's pose is latched; take the last one at start, then repeat it for a while (see repeat_amcl).
    node.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", on_amcl,
                             qos_profile=QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                                    durability=DurabilityPolicy.TRANSIENT_LOCAL))
    started = node.get_clock().now().nanoseconds / 1e9

    def repeat():
        now = node.get_clock().now().nanoseconds / 1e9
        if "pose" in latest and repeat_amcl(now, started):
            amcl_pub.publish(latest["pose"])

    node.create_timer(STARTUP_REPEAT_PERIOD_S, repeat)
    rclpy.spin(node)
    return 0
