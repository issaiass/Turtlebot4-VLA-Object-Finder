"""34-C.1 and 34-C.3: the camera calibration and mount check (docs/camera_check.md). No ROS needed."""
import copy
import json
import math
from pathlib import Path

import numpy as np
import pytest

from vlm_nav import camera_check as cc
from vlm_nav import reasons

CONFIG = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "camera.yaml"
FRAMES = Path(__file__).resolve().parents[3] / "artifacts" / "labelled"
EXPECTED = cc.load_expected(CONFIG)
K = [221.765, 0.0, 160.0, 0.0, 221.765, 120.0, 0.0, 0.0, 1.0]
WIDTH, HEIGHT = 320, 240
WALL_M = 1.2  # a flat wall straight ahead
MOUNT = cc.transform_matrix(EXPECTED["extrinsics"]["translation"], EXPECTED["extrinsics"]["quaternion"])


def render_floor(base_to_camera, k=K, size=(HEIGHT, WIDTH)):
    """The depth image a camera at base_to_camera sees of a flat floor at z = 0 in the base frame."""
    rows, cols = np.mgrid[0:size[0], 0:size[1]]
    rays = np.stack([(cols - k[2]) / k[0], (rows - k[5]) / k[4], np.ones(size)])  # camera frame, z = 1
    world = np.tensordot(base_to_camera[:3, :3], rays, axes=1)
    origin_z = base_to_camera[2, 3]
    with np.errstate(divide="ignore", invalid="ignore"):
        depth = np.where(world[2] < 0, -origin_z / world[2], np.inf)
    return depth.astype(np.float32)


def moved(matrix, *, dz=0.0, dx=0.0, pitch_deg=0.0, roll_deg=0.0):
    """The mount with an error: shifted, and tilted about the base's y (pitch) or x (roll) axis."""
    c, s = math.cos(math.radians(pitch_deg)), math.sin(math.radians(pitch_deg))
    pitch = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    c, s = math.cos(math.radians(roll_deg)), math.sin(math.radians(roll_deg))
    roll = np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    result = matrix.copy()
    result[:3, :3] = roll @ pitch @ matrix[:3, :3]
    result[:3, 3] = matrix[:3, 3] + (dx, 0.0, dz)
    return result


def check(*, claimed=MOUNT, true=MOUNT, k=K, width=WIDTH, height=HEIGHT, depth=None, expected=EXPECTED):
    """The check on a camera that is really at `true` and is claimed (by the transform tree) to be at `claimed`."""
    depth = render_floor(true) if depth is None else depth
    return cc.run_check(expected, k=k, width=width, height=height, base_to_camera=claimed, depth=depth,
                        checked_at="2026-12-12T00:00:00Z")


# --- the pass ----------------------------------------------------------------------------------------------------

def test_a_correct_camera_passes_and_the_floor_is_where_the_transform_says():
    result = check()
    assert result["passed"] and result["code"] == "" and result["floor_verified"]
    assert result["floor"]["height_m"] == pytest.approx(expected=0.0, abs=0.002)
    assert abs(result["floor"]["pitch_deg"]) < 0.1 and abs(result["floor"]["roll_deg"]) < 0.1


def test_an_obstacle_in_view_does_not_move_the_floor_fit():
    depth = render_floor(MOUNT)
    depth[100:200, 100:200] = 1.0  # a block nearer than the floor behind it
    result = check(depth=depth)
    assert result["passed"] and result["floor"]["height_m"] == pytest.approx(expected=0.0, abs=0.003)


@pytest.mark.skipif(not (FRAMES / "f01_depth.npy").exists(), reason="no recorded simulator frames")
def test_recorded_simulator_frames_pass_with_the_stored_mount():
    for name in ("f01", "f02", "f03", "f04"):
        result = check(depth=np.load(FRAMES / f"{name}_depth.npy"))
        assert result["passed"] and result["floor_verified"], (name, result["problems"])
        assert abs(result["floor"]["height_m"]) < 0.01


# --- 34-C.3: a perturbed transform is refused, with a reason code ------------------------------------------------

@pytest.mark.parametrize("fault", [
    {"dz": 0.05}, {"dz": -0.06}, {"dx": 0.05}, {"pitch_deg": 3.0}, {"pitch_deg": -3.0}, {"roll_deg": 3.0}])
def test_a_perturbed_transform_is_refused_with_the_extrinsics_code(fault):
    result = check(claimed=moved(MOUNT, **fault))
    assert not result["passed"] and result["code"] == reasons.CAMERA_EXTRINSICS_MISMATCH
    assert reasons.CAMERA_EXTRINSICS_MISMATCH in {p["code"] for p in result["problems"]}


@pytest.mark.parametrize("fault", [{"dz": 0.05}, {"dz": -0.05}, {"pitch_deg": 3.0}, {"pitch_deg": -3.0},
                                   {"roll_deg": 3.0}])
def test_the_floor_catches_what_the_transform_hides_when_the_stored_mount_drifted_with_it(fault):
    """If the expected mount in the config were changed along with the transform, the stored-copy check would pass.
    The floor in the depth image still shows the transform to be wrong."""
    wrong = moved(MOUNT, **fault)
    expected = copy.deepcopy(EXPECTED)
    expected["extrinsics"]["translation"] = [float(v) for v in wrong[:3, 3]]
    qw = math.sqrt(abs(1.0 + wrong[0, 0] + wrong[1, 1] + wrong[2, 2])) / 2.0
    expected["extrinsics"]["quaternion"] = [
        float((wrong[2, 1] - wrong[1, 2]) / (4 * qw)), float((wrong[0, 2] - wrong[2, 0]) / (4 * qw)),
        float((wrong[1, 0] - wrong[0, 1]) / (4 * qw)), float(qw)]
    result = check(claimed=wrong, expected=expected)
    assert not result["passed"] and result["code"] == reasons.CAMERA_FLOOR_MISMATCH
    assert not [p for p in result["problems"] if p["code"] == reasons.CAMERA_EXTRINSICS_MISMATCH]


def test_a_small_mount_error_inside_the_tolerances_passes():
    result = check(claimed=moved(MOUNT, dz=0.015, pitch_deg=0.5))
    assert result["passed"], result["problems"]


def test_the_edges_are_the_documented_tolerances():
    tol = EXPECTED["tolerances"]
    just_inside = moved(MOUNT, dz=tol["translation_m"] * 0.9)
    just_outside = moved(MOUNT, dz=tol["translation_m"] * 1.2)
    assert check(claimed=just_inside)["passed"]
    assert check(claimed=just_outside)["code"] == reasons.CAMERA_EXTRINSICS_MISMATCH


def test_a_floor_height_error_alone_is_a_floor_problem():
    """The camera really is 5 cm higher than the claimed transform says, and nothing else is wrong."""
    result = check(claimed=MOUNT, true=moved(MOUNT, dz=0.05))
    assert result["code"] == reasons.CAMERA_FLOOR_MISMATCH
    assert result["floor"]["height_m"] == pytest.approx(expected=-0.05, abs=0.005)


# --- the camera info ----------------------------------------------------------------------------------------------

def test_a_wrong_focal_length_is_refused():
    wrong = list(K)
    wrong[0] = wrong[4] = K[0] * 1.05
    result = check(k=wrong)
    assert result["code"] == reasons.CAMERA_INTRINSICS_MISMATCH
    assert {p["what"] for p in result["problems"] if p["code"] == reasons.CAMERA_INTRINSICS_MISMATCH} >= {"fx", "fy"}


def test_a_wrong_optical_centre_is_refused():
    wrong = list(K)
    wrong[2] = K[2] + 5.0
    assert check(k=wrong)["code"] == reasons.CAMERA_INTRINSICS_MISMATCH


def test_a_wrong_image_size_is_refused():
    assert check(width=640, height=480)["code"] == reasons.CAMERA_INTRINSICS_MISMATCH


def test_the_intrinsics_code_comes_before_the_mount_code_when_both_are_wrong():
    wrong = list(K)
    wrong[0] = K[0] * 1.1
    result = check(k=wrong, claimed=moved(MOUNT, dz=0.1))
    assert result["code"] == reasons.CAMERA_INTRINSICS_MISMATCH
    assert {p["code"] for p in result["problems"]} >= {reasons.CAMERA_INTRINSICS_MISMATCH,
                                                       reasons.CAMERA_EXTRINSICS_MISMATCH}


# --- missing data and no floor ------------------------------------------------------------------------------------

def test_missing_inputs_are_refused_and_each_is_named():
    result = cc.run_check(EXPECTED, checked_at="2026-12-12T00:00:00Z")
    assert not result["passed"] and result["code"] == reasons.CAMERA_DATA_MISSING
    assert {p["what"] for p in result["problems"]} == {"no camera info", "no depth image", "no camera transform"}


def test_only_the_depth_missing_is_named():
    result = cc.run_check(EXPECTED, k=K, width=WIDTH, height=HEIGHT, base_to_camera=MOUNT)
    assert [p["what"] for p in result["problems"]] == ["no depth image"]


def test_a_view_without_floor_is_not_judged_and_says_so():
    wall = np.full(shape=(HEIGHT, WIDTH), fill_value=WALL_M, dtype=np.float32)  # no floor in the band
    result = check(depth=wall)
    assert result["passed"] and not result["floor_verified"] and result["floor"] is None
    assert "not checked" in cc.explain(result)


def test_a_wall_in_view_is_not_taken_for_the_floor():
    wall = np.full(shape=(HEIGHT, WIDTH), fill_value=WALL_M, dtype=np.float32)
    assert cc.fit_floor(cc.floor_points(wall, K, MOUNT, EXPECTED), EXPECTED) is None


def test_a_depth_image_of_nothing_is_not_a_floor():
    nothing = np.full(shape=(HEIGHT, WIDTH), fill_value=np.inf, dtype=np.float32)
    assert cc.fit_floor(cc.floor_points(nothing, K, MOUNT, EXPECTED), EXPECTED) is None


# --- the sentence and the file the agent reads --------------------------------------------------------------------

def test_the_explanation_names_the_code_and_the_numbers():
    text = cc.explain(check(claimed=moved(MOUNT, dz=0.05)))
    assert "CAMERA_EXTRINSICS_MISMATCH" in text and "0.05" in text and "0.02" in text


def test_the_explanation_of_a_pass_says_passed():
    assert cc.explain(check()) == "camera check passed"


def test_the_agent_is_told_to_refuse_depth_after_a_failed_check(tmp_path):
    path = tmp_path / "check.json"
    cc.write_result(check(claimed=moved(MOUNT, dz=0.05)), path)
    allowed, code, message = cc.depth_allowed(path)
    assert not allowed and code == reasons.CAMERA_EXTRINSICS_MISMATCH and "camera check failed" in message


def test_the_agent_may_use_depth_after_a_pass_and_when_no_check_was_made(tmp_path):
    path = tmp_path / "check.json"
    cc.write_result(check(), path)
    assert cc.depth_allowed(path) == (True, "", "")
    assert cc.depth_allowed(tmp_path / "none.json") == (True, "", "")


def test_a_result_file_that_cannot_be_read_does_not_stop_a_mock_run(tmp_path):
    path = tmp_path / "check.json"
    path.write_text("not json")
    assert cc.depth_allowed(path)[0] is True


def test_the_result_is_plain_json():
    result = check(claimed=moved(MOUNT, dz=0.05))
    assert json.loads(json.dumps(result)) == result


# --- the files --------------------------------------------------------------------------------------------------

def test_the_four_codes_exist_and_are_distinct():
    codes = [reasons.CAMERA_DATA_MISSING, reasons.CAMERA_INTRINSICS_MISMATCH, reasons.CAMERA_EXTRINSICS_MISMATCH,
             reasons.CAMERA_FLOOR_MISMATCH]
    assert len(set(codes)) == 4 and set(codes) <= reasons.ALL_CODES


def test_the_expected_camera_file_has_every_value_the_check_reads():
    for section in ("intrinsics", "extrinsics", "tolerances", "floor", "start"):
        assert section in EXPECTED
    assert set(EXPECTED["tolerances"]) == {"focal_relative", "centre_px", "translation_m", "rotation_deg",
                                           "floor_height_m", "floor_tilt_deg"}
    assert len(EXPECTED["extrinsics"]["quaternion"]) == 4 and len(EXPECTED["extrinsics"]["translation"]) == 3


def test_the_stored_mount_is_a_proper_rotation():
    assert np.allclose(MOUNT[:3, :3] @ MOUNT[:3, :3].T, np.eye(3), atol=1e-9)
    assert cc.rotation_angle_deg(MOUNT, MOUNT) == pytest.approx(expected=0.0, abs=1e-6)


# --- fault injection for the simulator (34-C.3) ----------------------------------------------------------------

URDF = """<robot name="turtlebot4">
  <joint name="other_joint" type="fixed"><origin rpy="0 0 0" xyz="1 1 1" /></joint>
  <joint name="oakd_rgb_camera_joint" type="fixed">
    <parent link="oakd_link" />
    <child link="oakd_rgb_camera_frame" />
    <origin rpy="0 0 0" xyz="0 0 0" />
  </joint>
  <joint name="after_joint" type="fixed"><origin rpy="0 0 0" xyz="2 2 2" /></joint>
</robot>"""


def test_an_empty_offset_leaves_the_description_as_it_is():
    assert cc.perturbed_urdf(URDF, "") == URDF and cc.perturbed_urdf(URDF, "   ") == URDF


def test_an_all_zero_offset_leaves_the_description_exactly_as_it_is():
    assert cc.perturbed_urdf(URDF, "0,0,0,0,0,0") == URDF


def test_the_offset_changes_the_camera_joint_and_nothing_else():
    text = cc.perturbed_urdf(URDF, "0.01,0.02,0.05,0,3,0")
    assert 'xyz="0.01 0.02 0.05"' in text
    assert f'rpy="0.0 {math.radians(3.0)} 0.0"' in text
    assert 'xyz="1 1 1"' in text and 'xyz="2 2 2"' in text  # the joints before and after are untouched
    assert text.count("<joint") == URDF.count("<joint")


def test_an_offset_with_the_wrong_number_of_values_is_refused():
    with pytest.raises(ValueError, match="6 numbers"):
        cc.perturbed_urdf(URDF, "0.05")


def test_a_description_without_the_camera_joint_is_refused_so_a_fault_is_never_silently_not_injected():
    with pytest.raises(ValueError, match="not found"):
        cc.perturbed_urdf("<robot/>", "0,0,0.05,0,0,0")


def test_the_perturbed_mount_is_what_the_check_refuses():
    """Seen from the transform tree the camera is 5 cm higher than the floor in the image says."""
    wrong = moved(MOUNT, dz=0.05)
    result = check(claimed=wrong)
    assert result["code"] == reasons.CAMERA_EXTRINSICS_MISMATCH


def test_the_launch_runs_the_check_before_nav2_and_leaves_the_depth_layer_out_when_it_fails():
    root = Path(__file__).resolve().parents[2]
    launch = (root / "vlm_nav_bringup" / "launch" / "navigation.launch.py").read_text()
    assert "run_at_launch(share/'config/camera.yaml')" in launch
    checked, switched_off = launch.index("run_at_launch("), launch.index("params = without_depth_layer(params)")
    assert checked < switched_off < launch.index("servers = [")
    assert "depth_layer = False" in launch and "DeclareLaunchArgument('camera_check', default_value='true'" in launch
    assert "camera_tf_offset" in (root / "vlm_nav_sim" / "launch" / "sim.launch.py").read_text()
    compose = (root.parent / "compose.yaml").read_text()
    assert "camera_tf_offset:=${CAMERA_TF_OFFSET:-0,0,0,0,0,0}" in compose  # ros2 launch refuses an empty value


def test_the_agent_checks_the_camera_before_it_asks_the_model():
    source = (Path(__file__).resolve().parents[1] / "vlm_nav" / "robot_agent.py").read_text()
    look = source[source.index("    def look(self, label, attributes):"):]
    assert look.index("camera_check.depth_allowed()") < look.index("self.backend.detect(")


def test_the_node_and_the_topic_are_installed_and_named():
    root = Path(__file__).resolve().parents[1]
    assert "scripts/camera_check" in (root / "CMakeLists.txt").read_text()
    assert cc.CAMERA_CHECK_TOPIC == "/vlm_nav/camera_check"
    assert 'CAMERA_CHECK_TOPIC = "/vlm_nav/camera_check"' in (root / "vlm_nav" / "ros_executor.py").read_text()


def test_a_launched_node_command_line_with_ros_arguments_is_accepted():
    """2026-12-12: launch added `--ros-args -r __node:=...` and the report node died on it."""
    args, rest = cc.make_parser().parse_known_args(
        ["--publish", "/tmp/x.json", "--ros-args", "-r", "__node:=camera_check_report"])
    assert args.publish == "/tmp/x.json" and rest[0] == "--ros-args"


def test_the_check_command_line_reads_its_options():
    args, _ = cc.make_parser().parse_known_args(["--expected", "camera.yaml", "--out", "r.json", "--wait", "5"])
    assert (args.expected, args.out, args.wait, args.publish) == ("camera.yaml", "r.json", 5.0, None)
