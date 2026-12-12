"""33-F.1: the EKF inputs and configuration (docs/ekf_fusion.md). No ROS needed."""
import types
from pathlib import Path

import yaml

from vlm_nav import ekf_inputs

CONFIG = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "ekf.yaml"
BRIDGE = Path(__file__).resolve().parents[2] / "vlm_nav_sim" / "config" / "bridge.yaml"


def params():
    return yaml.safe_load(CONFIG.read_text())["ekf_filter_node"]["ros__parameters"]


def test_the_filter_publishes_no_transform_so_it_cannot_fight_amcl():
    assert params()["publish_tf"] is False and params()["world_frame"] == "map"


def test_the_filter_is_planar_and_reads_the_relayed_topics_not_the_raw_ones():
    p = params()
    assert p["two_d_mode"] is True
    assert (p["odom0"], p["imu0"], p["pose0"]) == ("/ekf/odom", "/ekf/imu", "/ekf/amcl_pose")


def test_each_source_is_used_only_for_what_it_is_good_for():
    p = params()
    names = "x y z roll pitch yaw vx vy vz vroll vpitch vyaw ax ay az".split()
    used = lambda key: {n for n, flag in zip(names, p[key]) if flag}  # noqa: E731
    assert used("odom0_config") == {"vx", "vy", "vyaw"}  # speeds only: the pose of wheel odometry drifts
    assert used("imu0_config") == {"vyaw"}  # not its orientation, which is in the world frame
    assert used("pose0_config") == {"x", "y", "yaw"}


def test_every_velocity_state_is_measured_or_it_random_walks_when_amcl_is_silent():
    """2026-12-12: vy was measured by nothing, and the filter's position ran away at 0.8 m/s with the robot standing
    still and AMCL silent. Each velocity the filter carries must be fused from some source."""
    p = params()
    names = "x y z roll pitch yaw vx vy vz vroll vpitch vyaw ax ay az".split()
    measured = set()
    for key in ("odom0_config", "imu0_config", "pose0_config"):
        measured |= {n for n, flag in zip(names, p[key]) if flag}
    assert {"vx", "vy", "vyaw"} <= measured


def test_matrices_are_15_by_15_and_numbers_not_strings():
    p = params()
    for key in ("process_noise_covariance", "initial_estimate_covariance"):
        assert len(p[key]) == 225 and all(isinstance(v, float) for v in p[key]), key


def test_the_first_amcl_pose_can_override_the_initial_state():
    p = params()["initial_estimate_covariance"]
    assert p[0] >= 1.0 and p[16] >= 1.0 and p[5 * 15 + 5] >= 1.0  # x, y, yaw start unsure


def test_the_bridge_carries_the_imu_and_the_ground_truth_the_comparison_needs():
    topics = {e["ros_topic_name"]: e for e in yaml.safe_load(BRIDGE.read_text())}
    assert topics["/imu"]["ros_type_name"] == "sensor_msgs/msg/Imu" and topics["/imu"]["direction"] == "GZ_TO_ROS"
    truth = topics["/ground_truth/poses"]
    assert truth["direction"] == "GZ_TO_ROS" and truth["gz_topic_name"].endswith("/dynamic_pose/info")


def test_amcl_covariance_never_goes_below_the_floor_even_when_it_collapses():
    collapsed = [0.0] * 36
    collapsed[0], collapsed[7], collapsed[35] = 1.8e-13, 1.8e-13, 1e-13  # what AMCL published at rest
    out = ekf_inputs.amcl_covariance(collapsed)
    assert out[0] == ekf_inputs.AMCL_XY_STD_FLOOR**2 and out[7] == out[0]
    assert out[35] == ekf_inputs.AMCL_YAW_STD_FLOOR**2


def test_a_wide_amcl_covariance_is_kept_as_it_is():
    wide = [0.0] * 36
    wide[0], wide[7], wide[35] = 0.5, 0.6, 0.4
    out = ekf_inputs.amcl_covariance(wide)
    assert (out[0], out[7], out[35]) == (0.5, 0.6, 0.4)


def test_the_input_covariance_is_not_modified_in_place():
    original = [0.0] * 36
    ekf_inputs.floored(original, {0: 1.0})
    assert original == [0.0] * 36


def test_the_odometry_relay_says_only_speed_and_yaw_rate_are_believed():
    cov = ekf_inputs.odom_twist_covariance()
    assert cov[0] == ekf_inputs.ODOM_VX_STD**2 and cov[35] == ekf_inputs.ODOM_YAW_RATE_STD**2
    assert cov[7] == ekf_inputs.ODOM_VY_STD**2 and cov[14] == ekf_inputs.UNUSED_VARIANCE and len(cov) == 36


def test_the_imu_relay_ignores_orientation_and_believes_the_yaw_rate():
    message = types.SimpleNamespace(angular_velocity_covariance=[0.0] * 9, orientation_covariance=[0.1] * 9,
                                    linear_acceleration_covariance=[0.0] * 9)
    out = ekf_inputs.relay_imu(message)
    assert out.orientation_covariance[0] == -1.0  # REP 145: no orientation
    assert out.angular_velocity_covariance[8] == ekf_inputs.IMU_YAW_RATE_STD**2
    assert message.orientation_covariance == [0.1] * 9  # the original is untouched


def test_the_last_amcl_pose_is_repeated_only_in_the_first_seconds():
    assert ekf_inputs.repeat_amcl(now=105.0, started=100.0) is True
    assert ekf_inputs.repeat_amcl(now=100.0 + ekf_inputs.STARTUP_REPEAT_S + 0.1, started=100.0) is False
