"""The Nav2 layers of the dashboard (src/vlm_nav_web/vlm_nav_web/nav_view.py)."""
import base64
import json
import math
import sys
from pathlib import Path

import pytest

sys.path = [str(Path(__file__).resolve().parents[2] / "vlm_nav_web" / "vlm_nav_web")] + sys.path

import nav_view  # noqa: E402


def test_points_are_turned_and_moved_into_the_reference_frame():
    points = nav_view.transform_points(frame=(1.0, 2.0, math.pi / 2), points=[(1.0, 0.0)])
    assert points == [pytest.approx([1.0, 3.0])]


def test_a_pose_is_composed_with_its_parent_frame():
    x, y, yaw = nav_view.compose(parent=(1.0, 0.0, math.pi / 2), child=(2.0, 0.0, 0.0))
    assert (x, y, yaw) == pytest.approx((1.0, 2.0, math.pi / 2))


def test_scan_readings_outside_the_sensor_limits_are_dropped():
    points = nav_view.scan_points(ranges=[1.0, float("inf"), 0.01, 30.0], angle_min=0.0, angle_increment=0.1,
                                  range_min=0.1, range_max=12.0)
    assert points.tolist() == [pytest.approx([1.0, 0.0])]


def test_a_long_scan_is_thinned():
    points = nav_view.scan_points(ranges=[1.0] * 1000, angle_min=0.0, angle_increment=0.001, range_min=0.1,
                                  range_max=12.0, limit=100)
    assert len(points) == 100


def test_free_and_unknown_cells_are_clear_and_lethal_cells_are_not_and_north_is_up():
    image = nav_view.costmap_colours([[0, -1], [100, 99]])
    assert image[1, 0, 3] == 0 and image[1, 1, 3] == 0  # the first grid row is drawn at the bottom
    assert image[0, 0].tolist() == [255, 0, 255, 200]
    assert image[0, 1].tolist() == [255, 255, 0, 170]


def test_an_update_patches_the_costmap_and_one_that_does_not_fit_is_ignored():
    costmap = nav_view.Costmap()
    costmap.full(data=[0] * 9, width=3, height=3, resolution=0.05, origin=(0.0, 0.0, 0.0), frame="odom")
    assert costmap.update(data=[100], x=2, y=1, width=1, height=1)
    assert costmap.grid[1, 2] == 100 and costmap.version == 2
    assert not costmap.update(data=[100, 100], x=2, y=0, width=2, height=1)
    assert costmap.version == 2


def _mark(box=(1, 2, 3, 4)):
    return json.dumps({"label": "blue barrel", "status": "rejected", "reason": "no", "box": list(box), "width": 320,
                       "height": 240, "x": None, "y": None, "image": base64.b64encode(b"jpeg").decode()})


def test_only_the_newest_detections_and_their_frames_are_kept():
    detections = nav_view.Detections(limit=2)
    for _ in "abc":
        detections.add(text=_mark(), now=10.0)
    listing = detections.listing(now=13.0)
    assert [mark["id"] for mark in listing] == [2, 3]
    assert sorted(detections.images) == [2, 3]
    assert listing[0]["age"] == 3 and "image" not in listing[0]


def test_a_detection_message_that_cannot_be_read_is_ignored():
    detections = nav_view.Detections()
    assert detections.add(text="not json", now=0.0) is None
    assert detections.add(text="[1]", now=0.0) is None
    assert detections.listing(now=0.0) == []


def _seen(x, y, score, status="rejected", label="blue barrel"):
    return {"label": label, "x": x, "y": y, "score": score, "status": status,
            "band": "green" if score and score > 0.8 else "yellow"}


def test_marks_of_one_object_are_merged_at_the_median_with_the_best_score():
    objects = nav_view.merge_marks([
        _seen(x=0.20, y=-1.63, score=0.5), _seen(x=0.23, y=-1.70, score=0.95, status="confirmed"),
        _seen(x=0.22, y=-1.58, score=0.7),
    ])
    assert len(objects) == 1
    assert (objects[0]["x"], objects[0]["y"]) == (0.22, -1.63)
    assert (objects[0]["count"], objects[0]["score"], objects[0]["band"], objects[0]["confirmed"]) == (
        3, 0.95, "green", True)


def test_other_labels_distant_marks_and_marks_without_position_are_not_merged():
    objects = nav_view.merge_marks([
        _seen(x=0.0, y=0.0, score=0.5), _seen(x=0.1, y=0.0, score=0.5, label="red chair"),
        _seen(x=2.0, y=0.0, score=None), _seen(x=None, y=None, score=0.9),
    ])
    assert [item["count"] for item in objects] == [1, 1, 1]


def test_a_new_mission_drops_the_old_marks_and_keeps_numbering():
    detections = nav_view.Detections()
    detections.add(text=_mark(), now=0.0)
    assert detections.add(text='{"clear": true}', now=1.0) is None
    assert detections.listing(now=1.0) == [] and detections.images == {}
    assert detections.add(text=_mark(), now=2.0) == 2


def test_depth_view_marks_unusable_depth_magenta_and_colours_the_rest_by_distance():
    import numpy as np

    depth = np.array([[0.0, float("nan"), 0.1, 9.0], [0.5, 2.0, 4.0, 7.5]], dtype=np.float32)
    picture, share = nav_view.depth_view(depth)
    assert picture.shape == (2, 4, 3)
    assert all(tuple(picture[0, column]) == nav_view.INVALID_BGR for column in range(4))
    assert share == pytest.approx(0.5)
    near, far = picture[1, 0], picture[1, 3]
    assert near[0] > near[2] and far[2] > far[0]  # blue when near, red when far


def test_depth_view_of_an_empty_image_has_no_usable_share():
    import numpy as np

    assert nav_view.depth_view(np.zeros((0, 0), dtype=np.float32))[1] == 0.0
