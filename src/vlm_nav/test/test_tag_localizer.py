"""33-K: position correction from AprilTag markers (docs/tag_localization.md). No ROS needed."""
import math
import re
from pathlib import Path

import numpy as np
import pytest
import yaml

from vlm_nav import tag_localizer as tl

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "vlm_nav_sim"
BASE_TO_CAMERA = tl.transform_matrix((-0.06, 0.0, 0.244), (-0.5, 0.5, -0.5, 0.5))  # measured from the robot model


def pose_matrix(x, y, yaw):
    return tl.transform_matrix((x, y, 0.0), (0.0, 0.0, math.sin(yaw / 2), math.cos(yaw / 2)))


def seen_from(robot, tag_matrix):
    """The tag frame in the base frame, as the transform tree gives it for a robot at `robot` (x, y, yaw)."""
    return np.linalg.inv(pose_matrix(*robot)) @ tag_matrix


TAG0 = tl.tag_in_map(x=-0.8, y=-1.0, yaw=math.pi, height=0.35)
TAGS = {0: TAG0, 1: tl.tag_in_map(x=-6.0, y=-10.5, yaw=math.pi / 2, height=0.35)}


def sighting(corrector, robot_true, believed, tag_id=0, margin=200.0, stamp=10.0):
    return corrector.consider(tag_id=tag_id, base_to_tag=seen_from(robot_true, TAGS[tag_id]), current_pose=believed,
                              decision_margin=margin, stamp_s=stamp)


# --- geometry -------------------------------------------------------------------------------------------------

def test_tag_frame_has_z_out_of_the_face_y_down_and_is_right_handed():
    frame = tl.tag_in_map(x=2.0, y=3.0, yaw=0.0, height=0.35)  # the face points along +x
    x_axis, y_axis, z_axis = frame[:3, 0], frame[:3, 1], frame[:3, 2]
    assert np.allclose(z_axis, (1, 0, 0)) and np.allclose(y_axis, (0, 0, -1))
    assert np.allclose(np.cross(x_axis, y_axis), z_axis)
    assert np.allclose(frame[:3, 3], (2.0, 3.0, 0.35))


def test_tag_frame_turns_with_the_yaw_of_the_face():
    frame = tl.tag_in_map(x=0.0, y=0.0, yaw=math.pi / 2, height=0.35)
    assert np.allclose(frame[:3, 2], (0, 1, 0)) and np.allclose(frame[:3, 0], (1, 0, 0))  # east: the viewer's left


@pytest.mark.parametrize("robot", [(-3.0, -1.0, 0.0), (-2.5, -0.4, 0.3), (-2.0, -1.8, -0.5), (-3.4, -1.0, 0.1)])
def test_the_robot_pose_is_recovered_from_a_tag_seen_at_that_pose(robot):
    recovered = tl.robot_in_map(TAG0, seen_from(robot, TAG0))
    assert recovered == pytest.approx(expected=robot, abs=1e-9)


def test_the_robot_pose_is_recovered_for_a_tag_on_another_wall():
    robot = (-6.2, -8.1, -math.pi / 2 + 0.2)  # facing south toward tag 1, as at the aisle A stop
    assert tl.robot_in_map(TAGS[1], seen_from(robot, TAGS[1])) == pytest.approx(expected=robot, abs=1e-9)


def test_a_real_sighting_gives_the_pose_the_robot_was_at():
    """Measured 2026-12-12 in the simulator: the robot at the dock facing +x saw tag 0 (placed at -0.8, -1.0, face
    toward -x) at (-0.218, -0.101, 2.359) in the camera frame, rotated 180 degrees about the camera's y axis. This
    pins the tag frame convention to what apriltag_ros really publishes."""
    camera_to_tag = tl.transform_matrix((-0.218, -0.101, 2.359), (0.0, 1.0, 0.0, 0.0))
    x, y, yaw = tl.robot_in_map(TAG0, BASE_TO_CAMERA @ camera_to_tag)
    assert yaw == pytest.approx(expected=0.0, abs=0.05)
    # AMCL said (-3.06, -1.22) at that moment: the robot had stopped a little off the dock mark.
    assert x == pytest.approx(expected=-3.1, abs=0.05) and y == pytest.approx(expected=-1.22, abs=0.05)


def test_se2_compose_and_invert_are_inverse():
    a, b = (1.0, -2.0, 0.7), (0.4, 0.3, -0.2)
    assert tl.compose(a, tl.invert(a)) == pytest.approx(expected=(0.0, 0.0, 0.0), abs=1e-12)
    assert tl.compose(tl.invert(a), tl.compose(a, b)) == pytest.approx(expected=b, abs=1e-12)


def test_the_robot_that_moved_since_the_image_gets_the_correction_carried_forward():
    # At the image the tag put the robot at (-3, -1, 0) while the odometry said (0.5, 0, 0): the odom frame is
    # offset by (-3.5, -1). The robot then drove 0.3 m forward along its heading 90 degrees: odometry now (0.5, 0.3).
    now = tl.pose_now((-3.0, -1.0, math.pi / 2), (0.5, 0.0, math.pi / 2), (0.5, 0.3, math.pi / 2))
    # With the heading difference both poses carry, the map pose moves by 0.3 m along the robot's heading.
    assert now == pytest.approx(expected=(-3.0, -0.7, math.pi / 2), abs=1e-9)


def test_with_no_movement_the_pose_now_is_the_pose_at_the_image():
    assert tl.pose_now((1.0, 2.0, 0.3), (5.0, 6.0, 1.0), (5.0, 6.0, 1.0)) == pytest.approx(
        expected=(1.0, 2.0, 0.3), abs=1e-9)


# --- the decision ---------------------------------------------------------------------------------------------

def test_a_pose_that_agrees_with_the_tag_is_left_alone():
    c = tl.TagCorrector(TAGS)
    d = sighting(c, (-3.0, -1.0, 0.0), (-3.04, -1.03, 0.02))
    assert d["action"] == tl.AGREES and d["error_m"] == pytest.approx(expected=0.05, abs=0.001)


def test_a_drifted_pose_is_corrected_and_the_numbers_are_in_the_record():
    c = tl.TagCorrector(TAGS)
    d = sighting(c, (-3.0, -1.0, 0.0), (-2.5, -0.7, 0.2))
    assert d["action"] == tl.CORRECTED
    assert d["error_m"] == pytest.approx(expected=math.sqrt(0.5**2 + 0.3**2), abs=0.001)
    assert d["tag_pose"] == pytest.approx(expected=[-3.0, -1.0, 0.0], abs=1e-3)
    assert d["amcl_pose"] == pytest.approx(expected=[-2.5, -0.7, 0.2], abs=1e-3)
    assert d["range_m"] > 2.0 and d["tag"] == 0


def test_a_heading_error_alone_is_corrected():
    d = sighting(tl.TagCorrector(TAGS), (-3.0, -1.0, 0.0), (-3.0, -1.0, 0.2))
    assert d["action"] == tl.CORRECTED


def test_the_edges_of_agreement_are_the_documented_constants():
    c = tl.TagCorrector(TAGS)
    inside = sighting(c, (-3.0, -1.0, 0.0), (-3.0 + tl.CORRECT_ABOVE_M * 0.95, -1.0, 0.0))
    outside = sighting(tl.TagCorrector(TAGS), (-3.0, -1.0, 0.0), (-3.0 + tl.CORRECT_ABOVE_M * 1.05, -1.0, 0.0))
    assert inside["action"] == tl.AGREES and outside["action"] == tl.CORRECTED


def test_an_unknown_tag_is_rejected_with_the_reason():
    c = tl.TagCorrector(TAGS)
    d = c.consider(tag_id=7, base_to_tag=seen_from((-3.0, -1.0, 0.0), TAG0), current_pose=(-3.0, -1.0, 0.0),
                   decision_margin=200.0, stamp_s=1.0)
    assert d["action"] == tl.REJECTED and "unknown" in d["reason"]


def test_a_tag_that_is_too_far_is_rejected():
    c = tl.TagCorrector(TAGS)
    d = sighting(c, (-3.9 + 0.0 - tl.MAX_RANGE_M, -1.0, 0.0), (-3.9 - tl.MAX_RANGE_M, -1.0, 0.0))
    assert d["action"] == tl.REJECTED and "too far" in d["reason"]


def test_a_weak_detection_is_rejected_even_when_it_would_be_a_correction():
    d = sighting(tl.TagCorrector(TAGS), (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), margin=tl.MIN_DECISION_MARGIN - 1)
    assert d["action"] == tl.REJECTED and "weak" in d["reason"]


def test_a_pose_far_from_amcl_is_rejected_not_believed():
    d = sighting(tl.TagCorrector(TAGS), (-3.0, -1.0, 0.0), (-3.0, -1.0 + tl.MAX_JUMP_M + 0.2, 0.0))
    assert d["action"] == tl.REJECTED and "wrong tag position" in d["reason"]


def test_a_heading_far_from_amcl_is_rejected():
    d = sighting(tl.TagCorrector(TAGS), (-3.0, -1.0, 0.0), (-3.0, -1.0, tl.MAX_JUMP_RAD + 0.2))
    assert d["action"] == tl.REJECTED


def test_a_second_correction_waits_for_amcl_to_settle():
    c = tl.TagCorrector(TAGS)
    first = sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), stamp=10.0)
    soon = sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), stamp=10.0 + tl.MIN_PERIOD_S - 0.5)
    later = sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), stamp=10.0 + tl.MIN_PERIOD_S + 0.5)
    assert (first["action"], soon["action"], later["action"]) == (tl.CORRECTED, tl.SETTLING, tl.CORRECTED)


def test_a_rejected_sighting_does_not_start_the_settling_period():
    c = tl.TagCorrector(TAGS)
    sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), margin=1.0, stamp=10.0)
    assert sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), stamp=10.5)["action"] == tl.CORRECTED


def test_the_counts_add_up():
    c = tl.TagCorrector(TAGS)
    sighting(c, (-3.0, -1.0, 0.0), (-3.0, -1.0, 0.0))
    sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), stamp=20.0)
    sighting(c, (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0), margin=0.0)
    assert c.counts == {tl.CORRECTED: 1, tl.AGREES: 1, tl.REJECTED: 1, tl.SETTLING: 0}


def test_the_record_is_one_json_line_with_stable_keys():
    d = sighting(tl.TagCorrector(TAGS), (-3.0, -1.0, 0.0), (-2.5, -1.0, 0.0))
    line = tl.record_line(d)
    assert "\n" not in line and line.index('"action"') < line.index('"tag"')
    assert __import__("json").loads(line) == d


def test_the_covariance_sent_to_amcl_has_only_the_planar_diagonal():
    cov = tl.covariance_for_initial_pose()
    assert len(cov) == 36 and cov[0] == cov[7] == tl.CORRECTION_XY_STD_M**2
    assert cov[35] == tl.CORRECTION_YAW_STD_RAD**2 and sum(1 for v in cov if v) == 3


# --- the files that make the markers real -----------------------------------------------------------------------

def tag_entries():
    return yaml.safe_load((SIM / "config" / "tags.yaml").read_text())["tags"]


def test_the_known_tags_file_loads_into_the_places_of_the_simulated_boards():
    tags = tl.load_tags(SIM / "config" / "tags.yaml")
    assert set(tags) == {entry["id"] for entry in tag_entries()} == {0, 1}
    assert np.allclose(tags[0], TAG0, atol=1e-4)


def test_every_listed_tag_has_a_board_model_at_the_listed_height():
    for entry in tag_entries():
        sdf = (SIM / "worlds" / "tags" / f"tag36h11_{entry['id']}.sdf").read_text()
        assert float(re.search(r"<pose>0 0 ([0-9.]+) 0 0 0</pose>", sdf).group(1)) == entry["height"]
        assert (SIM / "worlds" / "tags" / "textures" / f"tag36h11_{entry['id']}.png").is_file()


def test_the_board_textures_decode_as_the_tag_they_are_named_for():
    cv2 = pytest.importorskip("cv2")
    if not hasattr(cv2.aruco, "ArucoDetector"):
        pytest.skip("this OpenCV is older than 4.7 and has no ArucoDetector (the ROS image's is)")
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11))
    for entry in tag_entries():
        texture = SIM / "worlds" / "tags" / "textures" / f"tag36h11_{entry['id']}.png"
        image = cv2.imread(str(texture), cv2.IMREAD_GRAYSCALE)
        _, ids, _ = detector.detectMarkers(image)
        assert ids is not None and [int(i) for i in ids.flatten()] == [entry["id"]]


def test_the_board_width_leaves_one_module_of_white_margin_around_the_tag():
    sdf = (SIM / "worlds" / "tags" / "tag36h11_0.sdf").read_text()
    width = float(re.search(r"<size>[0-9.]+ ([0-9.]+) [0-9.]+</size>", sdf).group(1))
    assert width == pytest.approx(expected=0.5 * 10 / 8, abs=1e-6)


def test_a_tag_board_does_not_stand_inside_an_object_of_the_default_scene():
    objects = yaml.safe_load((SIM / "config" / "objects.yaml").read_text())["objects"]
    for entry in tag_entries():
        for obj in objects:
            assert math.dist((entry["x"], entry["y"]), (obj["x"], obj["y"])) > 0.8, (entry, obj)


def test_the_simulation_launch_places_the_boards_and_the_navigation_launch_starts_the_detector():
    assert "DeclareLaunchArgument('tags', default_value='tags.yaml')" in (SIM / "launch" / "sim.launch.py").read_text()
    navigation = (ROOT / "vlm_nav_bringup" / "launch" / "navigation.launch.py").read_text()
    assert "executable='apriltag_node'" in navigation and "executable='tag_localizer'" in navigation
    assert "DeclareLaunchArgument('apriltag', default_value='true'" in navigation


def test_the_image_installs_the_detector_and_the_package_installs_the_node():
    assert "ros-jazzy-apriltag-ros" in (ROOT.parent / "docker" / "ros.Dockerfile").read_text()
    assert "scripts/tag_localizer" in (ROOT / "vlm_nav" / "CMakeLists.txt").read_text()
