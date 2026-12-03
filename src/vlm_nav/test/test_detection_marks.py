"""The messages that carry the model's candidate boxes to the dashboard."""
import base64
import json
import math

import cv2
import numpy as np
import pytest

from vlm_nav import detection_marks
from vlm_nav.perception import CHOICE_LETTERS, choice_orders, choice_probability, class_index
from vlm_nav.photos import tag_text


def test_a_mark_carries_the_box_the_frame_and_the_map_position():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    mark = json.loads(detection_marks.mark_json(
        label="blue barrel", status=detection_marks.CONFIRMED, reason="", box=(10.4, 20.6, 30, 40), bgr=frame,
        position=(1.23456, -2.0)))
    assert mark["box"] == [10, 21, 30, 40]
    assert (mark["width"], mark["height"], mark["x"], mark["y"]) == (320, 240, 1.235, -2.0)
    assert base64.b64decode(mark["image"])[:2] == b"\xff\xd8"  # a JPEG


def test_a_mark_without_a_position_says_so():
    mark = json.loads(detection_marks.mark_json(
        label="red chair", status=detection_marks.REJECTED, reason="x" * 500, box=(1, 2, 3, 4),
        bgr=np.zeros((10, 10, 3), dtype=np.uint8)))
    assert mark["x"] is None and mark["y"] is None and len(mark["reason"]) == 200


@pytest.mark.parametrize("score, band", [
    (0.0, "red"), (0.3, "red"), (0.31, "yellow"), (0.8, "yellow"), (0.81, "green"), (None, "grey"),
])
def test_the_colour_follows_the_score_thresholds(score, band):
    assert detection_marks.score_band(score) == band


def test_the_score_is_the_share_of_the_target_class_among_the_answer_letters():
    index = class_index("blue barrel")
    letter = CHOICE_LETTERS[index]
    answers = [{"token": letter, "logprob": math.log(0.6)}, {"token": " " + letter, "logprob": math.log(0.1)},
               {"token": "A", "logprob": math.log(0.3)}, {"token": "the", "logprob": math.log(0.5)}]
    assert choice_probability(top_logprobs=answers, index=index) == pytest.approx(0.7)


def test_there_is_no_score_for_an_unknown_class_or_an_answer_without_letters():
    assert class_index("blue sofa") is None
    assert choice_probability(top_logprobs=[{"token": "the", "logprob": 0.0}], index=0) is None


def test_the_target_class_is_asked_first_and_in_the_middle():
    orders = choice_orders(class_index("blue barrel"))
    assert [names[at] for names, at in orders] == ["barrel", "barrel"]
    assert orders[0][1] == 0 and orders[1][1] > 0
    assert sorted(orders[0][0]) == sorted(orders[1][0]) and len(set(orders[0][0])) == len(orders[0][0])


def test_the_frame_sent_to_the_dashboard_carries_the_tag_and_the_callers_frame_does_not():
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    text = detection_marks.mark_json(
        label="green crate", status=detection_marks.CONFIRMED, reason="green cube", box=(100, 80, 200, 180),
        bgr=frame, score=0.97,
    )
    sent = cv2.imdecode(np.frombuffer(base64.b64decode(json.loads(text)["image"]), np.uint8), cv2.IMREAD_COLOR)
    assert np.all(sent > 180, axis=2).sum() > 40  # the white letters of the tag
    assert not frame.any()


def test_the_tag_shows_the_class_score_or_else_the_similarity():
    assert tag_text("green crate", score=0.5, similarity=0.9) == "green crate 0.50"
    assert tag_text("green object", similarity=0.901) == "green object sim 0.90"
    assert tag_text("green object") == "green object"
