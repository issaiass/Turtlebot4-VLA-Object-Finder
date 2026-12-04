"""The pure parts of scripts/runtime/record_demo.py: the caption text and the playback speed."""
import json
import sys
from pathlib import Path

import pytest

sys.path = [str(Path(__file__).resolve().parents[3] / "scripts" / "runtime")] + sys.path

import record_demo  # noqa: E402


def _event(kind, text):
    return json.dumps({"type": kind, "payload": {"text": text}})


def test_the_caption_is_the_newest_agent_decision():
    lines = [_event("agent.decision", "looking"), _event("agent.decision", "driving"), _event("mission.state", "x"), ""]
    assert record_demo.latest_decision(lines) == "driving"


def test_the_caption_is_empty_before_the_first_decision():
    assert record_demo.latest_decision([]) == ""


def test_playback_speed_compares_capture_spacing_with_frame_time():
    speed = record_demo.playback_speed(times=[0.0, 1.5, 3.0], frame_ms=150)
    assert speed == pytest.approx(expected=10.0)


def test_playback_speed_of_a_single_picture_is_real_time():
    assert record_demo.playback_speed(times=[0.0], frame_ms=150) == 1.0


def test_a_long_recording_is_thinned_but_keeps_its_ends():
    thinned = record_demo.sample(list(range(1000)), limit=100)
    assert len(thinned) == 100
    assert thinned[0] == 0 and thinned[-1] == 999


def test_a_short_recording_is_not_thinned():
    assert record_demo.sample([1, 2], limit=100) == [1, 2]
