import pathlib
import math
import json
import numpy as np
import pytest

from vlm_nav.perception import UnusableDetection
from vlm_nav.perception import (
    InferenceClient,
    PerceptionError,
    approach_goal,
    description_matches,
    identity_matches,
    model_size,
    parse_box,
    project_box,
)
from vlm_nav.perception import rating_value
from vlm_nav.perception import ObjectNotFound
from vlm_nav.perception import similarity_may_approve
from vlm_nav.perception import CLOSER, FARTHER, FARTHER_M, better_view, step_back_points
from vlm_nav.perception import SECOND_VIEW_GAP_M, SECOND_VIEW_M, second_view_points


def test_box_coordinates_map_back_to_original_image():
    assert parse_box('{"found":true,"bbox":[160,120,480,360]}', 640, 480) == (160, 120, 480, 360)


def test_pixel_box_scales_from_sent_size():
    # Pixel convention: coordinates are pixels of the resized image the server saw.
    sent = model_size(320, 240)
    x1, y1, x2, y2 = parse_box('{"found":true,"bbox_2d":[456,129,557,442]}', 320, 240, sent, convention="pixels")
    assert x1 == pytest.approx(456 * 320 / sent[0]) and x2 == pytest.approx(557 * 320 / sent[0])
    assert y1 == pytest.approx(129 * 240 / sent[1]) and y2 == pytest.approx(442 * 240 / sent[1])


# Measured with scripts/spikes/measure_image_factor.py on qwen3-vl:4b-instruct (docs/validation.md, 2026-11-26).
MEASURED = [
    ((20, 30, 60, 90), [59, 119, 192, 377]),
    ((120, 20, 170, 70), [372, 80, 533, 294]),
    ((230, 40, 300, 110), [714, 160, 938, 460]),
    ((40, 140, 110, 210), [121, 575, 347, 875]),
    ((150, 150, 200, 200), [464, 616, 628, 833]),
    ((250, 160, 310, 225), [777, 659, 967, 939]),
]


@pytest.mark.parametrize("rect,answer", MEASURED)
def test_normalized_convention_matches_measured_boxes(rect, answer):
    text = json.dumps({"found": True, "bbox_2d": answer})
    box = parse_box(text, 320, 240, convention="normalized")
    assert all(abs(a - b) <= 10 for a, b in zip(box, rect))


def test_normalized_convention_rejects_pixel_sized_coordinates():
    with pytest.raises(PerceptionError):
        parse_box('{"found":true,"bbox_2d":[100,100,1200,500]}', 320, 240, convention="normalized")


def test_unknown_convention_is_an_error():
    with pytest.raises(ValueError):
        parse_box('{"found":true,"bbox_2d":[1,1,2,2]}', 320, 240, convention="degrees")


@pytest.mark.parametrize(
    "box",
    [
        [800, 0, 200, 700],
        [-1, 0, 1000, 700],
        [0, 0, 1009, 700],
        [0, 0, 500, 757],
        [0, 0, 0, 20],
        [True, 0, 1000, 700],
        [0, 0, float("nan"), 700],
    ],
)
def test_invalid_coordinates_are_rejected(box):
    with pytest.raises(PerceptionError):
        parse_box(json.dumps({"bbox_2d": box}), 320, 240, (1008, 756))


def test_missing_object_rejected():
    with pytest.raises(PerceptionError):
        parse_box('{"found":false}', 320, 240)


def test_calibrated_projection_and_standoff():
    depth = np.full((240, 320), 3.0, dtype=np.float32)
    point = project_box((112, 72, 208, 168), depth, (280, 280, 160, 120))
    assert np.allclose(point, [0, 0, 3])
    assert np.allclose(approach_goal((3, 0), (0, 0), 0.8), (2.2, 0, 0))


def test_invalid_depth_and_calibration_rejected():
    with pytest.raises(PerceptionError):
        project_box((112, 72, 208, 168), np.zeros((240, 320)), (280, 280, 160, 120))
    with pytest.raises(PerceptionError):
        project_box((112, 72, 208, 168), np.ones((240, 320)), (0, 280, 160, 120))


FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def test_visible_chair_from_a_real_frame_is_projected_at_its_surface_depth():
    depth = np.load(FIXTURES / "depth_visible_f10.npy")
    point = project_box((139, 9, 243, 158), depth, (277.0, 277.0, 160.0, 120.0))
    assert 1.3 < point[2] < 1.7  # the labelled frame f10: the chair is about 1.5 m away


def test_chair_partly_hidden_by_a_nearer_box_is_refused():
    depth = np.load(FIXTURES / "depth_occluded_trial3.npy")
    with pytest.raises(UnusableDetection):
        project_box((191, 82, 227, 131), depth, (277.0, 277.0, 160.0, 120.0))


def test_seated_person_against_a_wall_is_not_taken_for_a_hidden_object():
    depth = np.load(FIXTURES / "depth_visible_seated_person.npy")
    point = project_box((128, 22, 193, 151), depth, (277.0, 277.0, 160.0, 120.0))
    assert 1.8 < point[2] < 2.4  # the person, not the wall behind


def test_second_real_hidden_chair_is_still_refused():
    depth = np.load(FIXTURES / "depth_hidden_chair_h04.npy")
    with pytest.raises(UnusableDetection):
        project_box((207, 103, 230, 133), depth, (277.0, 277.0, 160.0, 120.0))


def test_sparse_near_depth_noise_does_not_move_target():
    depth = np.full((240, 320), 3.0)
    depth[115:121, 155:166] = 1.0
    point = project_box((112, 72, 208, 168), depth, (280, 280, 160, 120))
    assert point[2] == 3.0


def test_depth_without_a_coherent_surface_is_rejected():
    depth = np.tile(np.linspace(1, 7, 320), (240, 1))
    with pytest.raises(PerceptionError):
        project_box((0, 0, 320, 240), depth, (280, 280, 160, 120))


def test_frame_description_uses_the_image_without_a_navigation_target():
    client = object.__new__(InferenceClient)
    client.image_width = 320
    captured = {}

    def complete(jpeg, prompt, tokens, timeout=None):
        captured.update(jpeg=jpeg, prompt=prompt, tokens=tokens)
        return '{"scene":"a blue barrel"}'

    client.complete = complete
    assert client.describe(np.zeros((240, 320, 3), dtype=np.uint8)) == '{"scene":"a blue barrel"}'
    assert captured["jpeg"] is not None
    assert captured["tokens"] == 96
    assert "Locate the single object requested" not in captured["prompt"]


def test_frame_description_can_confirm_a_matching_target_without_using_a_crop():
    assert description_matches('{"scene":"a standing person in a purple shirt"}', "go to the standing person")
    assert not description_matches('{"scene":"yellow safety barrier and shelves"}', "go to the standing person")


def test_named_color_rejects_any_class_before_text_comparison():
    assert identity_matches("green object with wheels", "go to the blue sofa") is False
    assert identity_matches("green object with wheels", "go to the green dumpster") is None
    assert identity_matches("object with wheels", "go to the blue sofa") is None


def test_approach_point_faces_the_box_on_the_right_and_left():
    from vlm_nav.perception import approach_toward_box

    # Box centred on the principal point: straight ahead, heading unchanged.
    x, y, yaw = approach_toward_box(
        robot_xy=(0.0, 0.0), robot_yaw=0.0, box=(150, 0, 170, 10), fx=300.0, cx=160.0, step=3.0
    )
    assert abs(x - 3.0) < 1e-9 and abs(y) < 1e-9 and abs(yaw) < 1e-9
    # Box right of centre: image right is clockwise, so the heading turns to negative yaw (right).
    x, y, yaw = approach_toward_box(
        robot_xy=(0.0, 0.0), robot_yaw=0.0, box=(260, 0, 280, 10), fx=300.0, cx=160.0, step=3.0
    )
    assert y < 0 and yaw < 0
    # Box left of centre turns to positive yaw (left), with the robot's own heading added.
    x, y, yaw = approach_toward_box(
        robot_xy=(1.0, 1.0), robot_yaw=math.pi / 2, box=(40, 0, 60, 10), fx=300.0, cx=160.0, step=2.0
    )
    assert yaw > math.pi / 2
    assert abs(math.hypot(x - 1.0, y - 1.0) - 2.0) < 1e-9


def test_malformed_box_is_unusable_for_one_view_not_fatal():
    from vlm_nav.perception import UnusableDetection, PerceptionError, read_box

    with pytest.raises(UnusableDetection) as error:
        read_box('{"found": true, "bbox_2d": [1, 2, 3]}')
    assert isinstance(error.value, PerceptionError)
    with pytest.raises(UnusableDetection):
        read_box('{"found": true}')


def test_background_between_chair_legs_does_not_refuse_a_visible_chair():
    # A chair surface at 1.5 m with thin background gaps (between legs): no single large hidden region.
    depth = np.full((240, 320), 3.0)
    depth[60:200, 100:220] = 1.5
    depth[60:200, 130:136] = 3.0
    depth[60:200, 170:176] = 3.0
    point = project_box((100, 60, 220, 200), depth, (277.0, 277.0, 160.0, 120.0))
    assert 1.3 < point[2] < 1.7


class _Reply:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        return self.body


def _http_error(code):
    import urllib.error
    return urllib.error.HTTPError(url="http://x", code=code, msg="err", hdrs=None, fp=None)


def _request():
    import urllib.request
    return urllib.request.Request("http://x")


def test_inference_server_error_is_retried_once_then_succeeds(monkeypatch):
    import urllib.request
    calls = []

    def fake(request, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise _http_error(500)
        return _Reply(b"ok")

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert InferenceClient._send([_request(), _request()], timeout=1.0) == b"ok"
    assert len(calls) == 2


def test_persistent_inference_error_skips_one_view_not_the_scan(monkeypatch):
    import urllib.request
    from vlm_nav.perception import InferenceUnavailable

    def fake(request, timeout):
        raise _http_error(500)

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(UnusableDetection) as caught:
        InferenceClient._send([_request(), _request()], timeout=1.0)
    assert isinstance(caught.value, InferenceUnavailable)


def test_client_error_status_is_not_retried(monkeypatch):
    import urllib.request
    calls = []

    def fake(request, timeout):
        calls.append(1)
        raise _http_error(400)

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    with pytest.raises(PerceptionError):
        InferenceClient._send([_request(), _request()], timeout=1.0)
    assert len(calls) == 1


def test_retry_request_samples_at_a_higher_temperature(monkeypatch):
    import urllib.request
    seen = []

    def fake(request, timeout):
        seen.append(json.loads(request.data)["temperature"])
        if len(seen) == 1:
            raise _http_error(500)
        return _Reply(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    InferenceClient(url="http://x").complete(jpeg=None, prompt="p", tokens=32)
    assert seen == [0, 0.3]


def _answers(monkeypatch, label, rating):
    """An InferenceClient whose description of the crop is `label` and whose similarity rating is `rating`."""
    client = InferenceClient(url="http://x", box_convention="normalized")
    monkeypatch.setattr(client, "complete", lambda *args, **kwargs: '{"label": "' + label + '"}')
    monkeypatch.setattr(client, "similarity", lambda *args, **kwargs: rating)
    return client


def test_a_description_similar_enough_to_the_target_is_approved(monkeypatch):
    client = _answers(monkeypatch=monkeypatch, label="blue cylindrical object with horizontal stripes", rating=0.83)
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    assert client.confirm(bgr=frame, box=(100, 50, 140, 150), instruction="the blue barrel").startswith("blue cyl")


@pytest.mark.parametrize("label, rating", [
    ("blue vertical panel with yellow accents", 0.33),  # not similar enough
    ("red cylindrical object", 0.95),  # wrong colour: no similarity overrules it
    ("blue floor markings", 0.95),  # scenery
    ("blue cylindrical object", None),  # no usable rating
])
def test_a_refusal_stands_when_similarity_cannot_overrule_it(monkeypatch, label, rating):
    client = _answers(monkeypatch=monkeypatch, label=label, rating=rating)
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    with pytest.raises(ObjectNotFound):
        client.confirm(bgr=frame, box=(100, 50, 140, 150), instruction="the blue barrel")


def test_a_rating_is_the_expected_digit_scaled_to_one():
    top = [{"token": "9", "logprob": math.log(0.5)}, {"token": " 7", "logprob": math.log(0.5)},
           {"token": "x", "logprob": 0.0}]
    assert rating_value(top) == pytest.approx(8.0 / 9.0)
    assert rating_value([{"token": "x", "logprob": 0.0}]) is None


def test_model_requests_are_counted_and_timed():
    client = InferenceClient("http://127.0.0.1:9")
    with client._timed():
        pass
    assert client.stats()["calls"] == 1 and client.stats()["seconds"] >= 0.0


@pytest.mark.parametrize("description,accepted", [
    ("woman sitting on a chair", True),
    ("seated woman", True),
    ("man in a dark shirt standing", False),
    ("man holding a phone", False),
    ("empty gray chair", False),
])
def test_a_sitting_target_needs_a_description_that_says_sitting(description, accepted):
    assert identity_matches(label=description, instruction="person sitting") is accepted


def test_similarity_cannot_approve_a_person_not_described_as_sitting():
    assert not similarity_may_approve(instruction="person sitting", description="man holding a phone")
    assert similarity_may_approve(instruction="person sitting", description="seated woman")


def test_a_likely_candidate_cut_at_the_top_from_close_up_is_looked_at_from_farther_away():
    view = dict(refused=True, box=(150, 0, 230, 200), width=320, score=0.97, colour_match=False, low=0.3, high=0.8)
    assert better_view(**view, distance=0.8) == FARTHER
    assert better_view(**view, distance=2.5) == CLOSER
    assert better_view(**{**view, "box": (150, 40, 230, 200)}, distance=0.8) is None  # whole height in view
    assert better_view(**{**view, "score": 0.2}, distance=0.8) is None  # not a likely candidate


def test_step_back_points_are_farther_out_and_face_the_spot():
    straight, left, right = step_back_points(robot_xy=(13.2, -4.0), spot=(14.0, -4.0))
    assert straight[:2] == pytest.approx((14.0 - FARTHER_M, -4.0))
    assert straight[2] == pytest.approx(0.0)
    for point in (left, right):
        assert math.dist(point[:2], (14.0, -4.0)) == pytest.approx(FARTHER_M)


@pytest.mark.parametrize("seen_from", [(1.0, 0.0), (1.6, 0.0), (0.0, -2.0)])
def test_second_view_points_are_apart_from_the_first_place_and_within_storing_range(seen_from):
    points = second_view_points(robot_xy=seen_from, spot=(0.0, 0.0))
    assert points
    for point in points:
        assert math.dist(point, (0.0, 0.0)) == pytest.approx(SECOND_VIEW_M)
        assert math.dist(point, seen_from) >= SECOND_VIEW_GAP_M


def test_second_view_points_leave_out_places_already_looked_from():
    first, second = (1.6, 0.0), second_view_points(robot_xy=(1.6, 0.0), spot=(0.0, 0.0))[0]
    points = second_view_points(robot_xy=second, spot=(0.0, 0.0), avoid=[first])
    assert points
    for point in points:
        assert math.dist(point, first) >= SECOND_VIEW_GAP_M and math.dist(point, second) >= SECOND_VIEW_GAP_M


# ---- plan section 36, phase D: an object outside the known classes is accepted by colour alone ----

@pytest.mark.parametrize("label,description,named", [
    ("red toolbox", "red rectangular object", False),
    ("red toolbox", "red toolbox", True),
    ("red toolbox", "red toolboxes on the floor", True),
    ("ladder", "white ladder", True),
    ("ladder", "white object with horizontal bars", False),
    ("red stop sign", "red circular sign with white center", True),
    ("blue backpack", "blue object", False),
    ("cable reel", "brown circular object", False),
    ("blue barrel", "blue rectangular object", True),  # a known class: the word rules already compared by class
    ("red", "red thing", True),  # nothing but a colour was asked for
])
def test_the_description_has_to_name_an_object_outside_the_known_classes(label, description, named):
    from vlm_nav.perception import names_the_object

    assert names_the_object(label, description) is named


def test_partly_hidden_question_is_only_asked_when_requested_and_names_no_blocker(monkeypatch):
    prompts = []
    client = InferenceClient(url="http://x", box_convention="normalized")
    monkeypatch.setattr(client, "complete",
                        lambda jpeg, prompt, tokens, **kw: prompts.append(prompt) or '{"label": "red chair"}')
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    client.confirm(bgr=frame, box=(100, 50, 140, 150), instruction="the red chair")
    client.confirm(bgr=frame, box=(100, 50, 140, 150), instruction="the red chair", partly_hidden=True)
    assert "hide" not in prompts[0] and "may hide part" in prompts[1]
    assert "Do not name the thing that hides it" in prompts[1]


def test_a_decoy_described_in_the_second_look_is_still_refused(monkeypatch):
    client = _answers(monkeypatch=monkeypatch, label="red rectangular box", rating=None)
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    with pytest.raises(ObjectNotFound):
        client.confirm(bgr=frame, box=(100, 50, 140, 150), instruction="the red chair", partly_hidden=True)
