import json

import pytest

from vlm_nav.classify import CONFIRM_THRESHOLD, parse_classification
from vlm_nav.reasons import RejectedInput, CLASSIFY_SCHEMA_INVALID

LABELS = ["red chair", "green crate"]


def test_requested_label_above_threshold_is_confirmed():
    text = json.dumps({"objects": [{"label": "red chair", "confidence": 0.9}]})
    (finding,) = parse_classification(text, LABELS)
    assert (finding.label, finding.verdict) == ("red chair", "confirmed")


def test_requested_label_below_threshold_is_unverified():
    text = json.dumps({"objects": [{"label": "green crate", "confidence": CONFIRM_THRESHOLD - 0.01}]})
    assert parse_classification(text, LABELS)[0].verdict == "unverified"


def test_unrequested_label_is_rejected_whatever_the_confidence():
    text = json.dumps({"objects": [{"label": "blue barrel", "confidence": 1.0}]})
    assert parse_classification(text, LABELS)[0].verdict == "rejected"


def test_empty_list_is_valid():
    assert parse_classification('{"objects": []}', LABELS) == []


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"objects": "chair"}',
        '{"objects": [{"label": "red chair"}]}',
        '{"objects": [{"label": "red chair", "confidence": 1.5}]}',
        '{"objects": [{"label": "red chair", "confidence": true}]}',
        '{"objects": [{"label": "", "confidence": 0.9}]}',
        '{"objects": [{"label": "red chair", "confidence": 0.9, "box": [1]}]}',
        "[]",
    ],
)
def test_schema_violations_are_rejected(text):
    with pytest.raises(RejectedInput) as error:
        parse_classification(text, LABELS)
    assert error.value.code == CLASSIFY_SCHEMA_INVALID
