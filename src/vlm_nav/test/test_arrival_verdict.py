"""One rule for 'did the drive really arrive', shared by the mission executor, the agent robot and the Navigator."""
from vlm_nav import arrival


def never_asked():
    raise AssertionError("the lidar must not be asked when the robot is already too far from the stop")


def test_a_robot_at_the_stop_with_a_matching_lidar_has_arrived():
    assert arrival.verdict((2.0, 1.0), (2.1, 1.0), ask_lidar=lambda: "") == ""


def test_a_robot_far_from_the_stop_has_not_arrived_and_the_lidar_is_not_asked():
    reason = arrival.verdict((2.0, 1.0), (3.1, 1.0), ask_lidar=never_asked)
    assert "1.10 m from the stop" in reason


def test_a_robot_at_the_stop_whose_lidar_does_not_match_the_map_has_not_arrived():
    reason = arrival.verdict((2.0, 1.0), (2.0, 1.0), ask_lidar=lambda: "the lidar does not match the map")
    assert reason == "the lidar does not match the map"


def test_no_pose_is_not_an_arrival():
    assert arrival.verdict((2.0, 1.0), robot_xy=None, ask_lidar=never_asked) == arrival.NO_POSE


def test_the_distance_limit_is_the_one_the_mission_uses():
    edge = arrival.ARRIVAL_TOLERANCE_M
    assert arrival.verdict((0.0, 0.0), (edge, 0.0), ask_lidar=lambda: "") == ""
    assert arrival.verdict((0.0, 0.0), (edge + 0.01, 0.0), ask_lidar=never_asked) != ""
