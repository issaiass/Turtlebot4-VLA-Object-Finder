import math
import numpy as np
import pytest
from vlm_nav.search import viewpoints
from vlm_nav.perception import ObjectNotFound, PerceptionError, UnusableDetection, require_complete_box, parse_box
from vlm_nav.perception import CLOSER, SIDE, TURN, CloserLooks, better_view, turn_toward_box, worth_a_closer_look
from vlm_nav.perception import identity_matches, side_view_points, turn_to_heading
from vlm_nav.plan import OccupancyView
from vlm_nav.explore import clear_start, coverage_viewpoint


def test_absence_is_distinct_from_invalid_response():
    with pytest.raises(ObjectNotFound):
        parse_box('{"found":false}', 320, 240)
    with pytest.raises(PerceptionError) as error:
        parse_box('{"found":true,"bbox":[1,2,1,3]}', 320, 240)
    assert not isinstance(error.value, ObjectNotFound)


def test_viewpoints_reject_unknown_and_disconnected_room():
    grid = np.zeros((120, 120), np.int8)
    grid[:, 60] = 100
    grid[:30, :] = -1
    points = viewpoints(grid, 0.1, (-6, -6, 0), (-3, 0), spacing=2, limit=5)
    assert points
    assert len(points) <= 5
    for x, y in points:
        assert x < -0.4
        assert y > -2.6
        assert math.hypot(x + 3, y) >= 2
    for i, point in enumerate(points):
        assert all(np.linalg.norm(np.asarray(point) - other) >= 2 for other in points[:i])


def test_rotated_map_and_blocked_start():
    grid = np.zeros((100, 100), np.int8)
    points = viewpoints(grid, 0.1, (10, 20, math.pi / 2), (5, 25), limit=2)
    assert len(points) == 2
    assert all(0 < x < 10 and 20 < y < 30 for x, y in points)
    grid[50, 50] = 100
    assert viewpoints(grid, 0.1, (0, 0, 0), (5, 5)) == []


def test_clipped_detection_needs_another_view():
    for box in [(160, 0, 320, 140), (0, 40, 70, 190), (40, 40, 70, 240)]:
        with pytest.raises(UnusableDetection):
            require_complete_box(box, 320, 240)
    require_complete_box((100, 40, 130, 190), 320, 240)


@pytest.mark.parametrize(
    "response, error",
    [
        ('{"found":true}', None),
        ('{"found":false}', ObjectNotFound),
        ('{"found":"true"}', PerceptionError),
        ("{}", PerceptionError),
    ],
)
def test_candidate_identity_confirmation(response, error):
    from vlm_nav.perception import InferenceClient

    client = InferenceClient("http://unused")
    seen = []

    def complete(jpeg, prompt, tokens, timeout=None):
        seen.append((jpeg, prompt, tokens))
        return response if jpeg is None else '{"label":"sculpture"}'

    client.complete = complete
    image = np.zeros((240, 320, 3), np.uint8)
    if error:
        with pytest.raises(error):
            client.confirm(image, (110, 70, 210, 170), "go to the sculpture")
    else:
        client.confirm(image, (110, 70, 210, 170), "go to the sculpture")
    import cv2

    crop = cv2.imdecode(seen[0][0], cv2.IMREAD_COLOR)
    assert crop.shape[:2] == (120, 120)
    assert "go to the sculpture" not in seen[0][1]
    assert "go to the sculpture" in seen[1][1]


def test_identity_synonyms_and_requested_attributes():
    from vlm_nav.perception import identity_matches

    assert identity_matches("man in purple shirt and khaki shorts", "go to the standing person") is True
    assert identity_matches("yellow pen", "go to the standing person") is False
    assert identity_matches("black and yellow floor markings", "find the person") is False
    assert identity_matches("blue chair", "go to the red chair") is False
    assert identity_matches("gray crate", "go to the grey box") is True
    assert identity_matches("seated woman", "go to the standing person") is False
    assert identity_matches("sculpture", "go to the sculpture") is None


# Boxes and answers from the replay of the 2026-12-02 smoke run frames (blue barrel, 320 x 240).
def test_a_barrel_taller_than_the_frame_is_used_when_only_its_top_is_cut():
    box = (143, 0, 245, 173)  # frame 047, about 1.2 m: confirmed as "blue cylindrical barrel"
    with pytest.raises(UnusableDetection):
        require_complete_box(box, 320, 240)
    require_complete_box(box, 320, 240, sides_only=True)


def test_a_box_cut_at_a_side_is_still_not_used():
    with pytest.raises(UnusableDetection):
        require_complete_box((0, 40, 60, 190), 320, 240, sides_only=True)
    with pytest.raises(UnusableDetection):
        require_complete_box((260, 40, 320, 190), 320, 240, sides_only=True)


@pytest.mark.parametrize("answer", [
    "blue vertical panel with yellow accents",  # frame 001
    "blue rectangular object with yellow markings",  # frame 008
    "blue vertical panel with horizontal lines",  # frame 025
])
def test_a_refused_candidate_of_the_right_colour_is_worth_a_closer_look(answer):
    assert worth_a_closer_look("the blue barrel", "Candidate identity was not confirmed: " + answer)


@pytest.mark.parametrize("instruction, reason", [
    ("the blue barrel", "Candidate identity was not confirmed: blue floor markings"),
    ("the blue barrel", "Candidate identity was not confirmed: background"),
    ("the red chair", "Candidate identity was not confirmed: blue vertical panel"),
    ("the barrel", "Candidate identity was not confirmed: blue vertical panel"),
    ("the blue barrel", "Requested object was not found."),
])
def test_other_refusals_get_no_closer_look(instruction, reason):
    assert not worth_a_closer_look(instruction, reason)


def test_closer_looks_after_a_refusal_are_few_and_not_repeated_at_one_place():
    looks = CloserLooks(limit=2, spacing=1.0)
    assert looks.allow((0.4, -1.9))
    assert not looks.allow((0.6, -1.7))
    assert looks.allow((5.0, 0.0))
    assert not looks.allow((9.0, 0.0))


def _view(**changes):
    case = {"refused": True, "box": (140, 40, 180, 150), "width": 320, "score": 0.5, "colour_match": False,
            "distance": 3.0, "low": 0.3, "high": 0.8}
    return better_view(**(case | changes))


# Marks 13 and 14 of the 2026-12-02 run: a barrel scored 1.00, cut off at the left and at the right.
@pytest.mark.parametrize("box, sign", [((0, 0, 89, 188), 1), ((193, 0, 319, 181), -1)])
def test_a_likely_candidate_cut_at_one_side_is_centred_by_turning_toward_it(box, sign):
    assert _view(refused=False, box=box, score=1.0) == TURN
    degrees = turn_toward_box(box=box, width=320, fx=277.0, cx=160.0)
    assert sign * degrees > 15


@pytest.mark.parametrize("changes", [
    {"refused": False, "box": (0, 0, 319, 188), "score": 1.0},  # cut at both sides: turning cannot help
    {"refused": False, "box": (0, 0, 89, 188), "score": 0.05},  # unlikely
    {"score": 0.5},  # refused, neither likely nor of the colour
    {"score": 0.95, "distance": 1.0},  # already close and centred
])
def test_no_better_view_is_sought_without_reason(changes):
    assert _view(**changes) is None


def test_a_refused_candidate_with_a_high_score_is_centred_and_then_approached():
    assert _view(score=0.95, box=(250, 40, 290, 150)) == TURN
    assert _view(score=0.95, distance=1.8) == CLOSER
    assert _view(colour_match=True, distance=3.5) == CLOSER


# 2026-12-02 look checks: the green crate was refused as a panel, stripes or doors from the front.
def test_a_near_candidate_of_the_right_colour_and_refused_shape_is_viewed_from_the_side():
    assert _view(colour_match=True, distance=1.8) == SIDE
    assert _view(colour_match=True, distance=1.0) == SIDE
    assert _view(colour_match=False, score=0.95, distance=1.0) is None
    assert _view(refused=False, box=(0, 40, 319, 150), colour_match=True, distance=1.0) is None


def test_side_view_points_are_45_degrees_off_and_face_the_candidate():
    spot = (-5.3, -0.75)
    points = side_view_points(robot_xy=(-6.2, -0.75), spot=spot)
    assert len(points) == 2 and points[0][1] < spot[1] < points[1][1]
    for x, y, heading in points:
        assert math.dist((x, y), spot) == pytest.approx(1.4)  # never nearer than the minimum radius
        assert math.atan2(spot[1] - y, spot[0] - x) == pytest.approx(heading)
        assert abs(math.degrees(heading)) == pytest.approx(45.0)


def test_the_turn_to_a_heading_takes_the_short_way():
    assert turn_to_heading(yaw=math.radians(170), heading=math.radians(-170)) == pytest.approx(20.0)
    assert turn_to_heading(yaw=0.0, heading=math.radians(-90)) == pytest.approx(-90.0)


def test_a_cube_of_the_right_colour_counts_as_a_crate():
    assert identity_matches("green cube with white stripe", "the green crate") is True
    assert identity_matches("blue cube", "the green crate") is False
    assert identity_matches("green and white vertical stripes", "the green crate") is False


def test_a_block_of_the_right_colour_counts_as_a_crate():
    assert identity_matches("green rectangular block", "the green crate") is True
    assert identity_matches("green door with white stripe", "the green crate") is False


def test_drivable_needs_a_mapped_free_place_with_clearance():
    cells = [0] * 400
    cells[10 * 20 + 10] = 100  # one occupied cell at (1.0, 1.0)
    cells[2 * 20 + 2] = -1  # one unmapped cell at (0.2, 0.2)
    view = OccupancyView(data=cells, width=20, height=20, resolution=0.1, origin_x=0.0, origin_y=0.0)
    assert view.drivable(x=1.65, y=1.65, clearance=0.35)
    assert not view.drivable(x=1.15, y=1.05, clearance=0.35)  # too near the occupied cell
    assert not view.drivable(x=0.25, y=0.25, clearance=0.35)  # unmapped
    assert not view.drivable(x=5.0, y=5.0, clearance=0.35)  # outside the map


def _grid_view(grid):
    """A 10 m square map at 0.05 m with its corner at the origin."""
    return OccupancyView(data=grid.ravel(), width=200, height=200, resolution=0.05, origin_x=0.0, origin_y=0.0)


def test_a_robot_standing_too_close_to_something_still_gets_a_viewpoint():
    grid = np.zeros((200, 200), np.int8)
    grid[95:105, 100] = 100  # a thing 0.3 m from the robot at (5.0, 5.0) on a 0.05 m map
    view = _grid_view(grid)
    pose = (4.7, 5.0)
    start = clear_start(view=view, pose=pose, clearance=0.45)
    assert start is not None and start[0] < pose[0]  # on the robot's side of the thing
    assert view.clearance(x=start[0], y=start[1], limit=0.45) >= 0.44
    assert coverage_viewpoint(view=view, pose=pose, visited=[], clearance=0.45) is not None


def test_a_clear_robot_searches_from_where_it_is_and_an_enclosed_one_gets_nothing():
    grid = np.zeros((200, 200), np.int8)
    view = _grid_view(grid)
    assert clear_start(view=view, pose=(5.0, 5.0), clearance=0.45) == (5.0, 5.0)
    grid[:, :] = 100
    grid[98:103, 98:103] = 0
    view = _grid_view(grid)
    assert clear_start(view=view, pose=(5.0, 5.0), clearance=0.45) is None
