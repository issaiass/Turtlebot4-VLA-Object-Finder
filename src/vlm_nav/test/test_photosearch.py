"""Photo search over mission records and robot photos (plan section 21, phase B). A fake embedder, no model."""

import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from vlm_nav import photosearch
from vlm_nav.reasons import DEPTH_INVALID
from vlm_nav.observability import Journal

needs_qdrant = pytest.mark.skipif(
    importlib.util.find_spec("qdrant_client") is None,
    reason="qdrant_client is in the search image, not in the ROS image",
)


class FakeEmbed:
    """The vector is the mean colour written in the file: files with close numbers are alike."""

    def __call__(self, path):
        first = open(path, "rb").read().split()
        return np.array([float(first[0]), float(first[1]), 1.0], dtype=np.float32)


def photo(folder, name, vector, label=None, pose=(1.0, 2.0)):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.png"
    path.write_bytes(f"{vector[0]} {vector[1]} {name}".encode())
    if label:
        side = {"label": label, "identity_answer": f"{label} seen", "robot_pose": list(pose)}
        path.with_suffix(".json").write_text(json.dumps(side))
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mission(store, mission_id, path, label, verdict, text="find it"):
    record = {
        "format": 1, "id": mission_id, "text": text, "language": "en", "mode": "plan", "status": "done",
        "created_at": "2026-12-05T10:00:00+00:00", "started_at": None, "finished_at": None,
        "stops": [{"n": 1, "x": 0.0, "y": 0.0, "yaw": 0.0, "reason": "look", "outcome": "done",
                   "findings": [{"label": label, "verdict": verdict}], "photo": str(path)}],
        "photos": {str(path): {"path_annotated": str(path), "path_clean": None, "sha256": sha(path),
                               "taken_at": "2026-12-05T10:01:00+00:00", "pose": [3.0, 4.0], "box": None}},
        "landmarks": [],
    }
    (store / "records").mkdir(parents=True, exist_ok=True)
    (store / "records" / f"{mission_id}.json").write_text(json.dumps(record))


@pytest.fixture
def world(tmp_path):
    store, robot = tmp_path / "store", tmp_path / "robot"
    confirmed = photo(robot, "red_chair_0001", (9.0, 1.0), label="red chair")
    rejected = photo(store / "photos", "stop1", (8.0, 2.0))
    photo(robot, "red_chair_0002", (9.0, 2.0), label="red chair")
    photo(robot, "blue_barrel_0003", (1.0, 9.0), label="blue barrel")
    mission(store, "m1", confirmed, label="red chair", verdict="confirmed", text="find the red chair")
    mission(store, "m2", rejected, label="red chair", verdict="rejected")
    (store / "reports").mkdir()
    (store / "reports" / "m1.pdf").write_bytes(b"pdf")
    return store, robot


def collect(world):
    photos, skipped = photosearch.collect(store=world[0], robot_photos=world[1])
    assert skipped == []
    return photos


def names(answer):
    return [Path(card["photo"]).name for card in answer["results"]]


def test_a_result_carries_its_verdict_and_evidence(world):
    card = photosearch.search_label(photos=collect(world), label="Red  Chair")["results"][0]
    assert card["verdict"] == "confirmed" and card["mission_id"] == "m1"
    assert card["mission_text"] == "find the red chair" and card["report"].endswith("reports/m1.pdf")
    assert card["pose"] == [3.0, 4.0] and card["taken_at"].startswith("2026-12-05T10:01")
    assert card["sha256"] == sha(world[1] / "red_chair_0001.png") and card["file_changed"] is False


def test_confirmed_unverified_and_rejected_are_told_apart_and_ordered(world):
    answer = photosearch.search_label(photos=collect(world), label="red chair")
    assert [card["verdict"] for card in answer["results"]] == ["confirmed", "rejected", "unverified"]
    text = photosearch.render(answer)
    assert "[CONFIRMED]" in text and "[? unverified]" in text and "[x REJECTED]" in text


def test_a_robot_photo_without_a_mission_record_is_unverified(world):
    card = photosearch.search_label(photos=collect(world), label="blue barrel")["results"][0]
    assert (card["verdict"], card["mission_id"], card["report"]) == ("unverified", None, None)


def test_a_label_never_detected_says_so(world):
    answer = photosearch.search_label(photos=collect(world), label="forklift")
    assert answer == {"results": [], "found": 0, "message": "no matches for this label"}


def test_text_search_says_when_the_words_match_only_in_part(world):
    photos = collect(world)
    whole = photosearch.search_text(photos=photos, query="the blue barrel")
    assert names(whole) == ["blue_barrel_0003.png"] and whole["message"] is None
    part = photosearch.search_text(photos=photos, query="green barrel")
    assert part["results"] and "only in part" in part["message"]
    assert photosearch.search_text(photos=photos, query="forklift")["results"] == []


def test_a_rejection_in_the_journal_marks_the_photo_of_that_stop(tmp_path):
    store = tmp_path / "store"
    path = photo(store / "photos", "stop1", (1.0, 1.0))
    mission(store, "m3", path, label="red chair", verdict="unverified")
    Journal(store / "journal").record("m3", "model", "rejected", reason=DEPTH_INVALID, detail={"stop_id": 1})
    photos, _ = photosearch.collect(store=store, robot_photos=tmp_path / "none")
    card = photosearch.result(photos[str(path)])
    assert (card["verdict"], card["reason_code"]) == ("rejected", DEPTH_INVALID)


def test_collecting_writes_nothing_and_skips_an_unreadable_record(world):
    store, robot = world
    (store / "records" / "bad.json").write_text("{")
    before = sorted((str(p), p.stat().st_mtime_ns) for p in [*store.rglob("*"), *robot.rglob("*")])
    photos, skipped = photosearch.collect(store=store, robot_photos=robot)
    assert len(photos) == 4 and skipped[0][0].endswith("bad.json")
    assert before == sorted((str(p), p.stat().st_mtime_ns) for p in [*store.rglob("*"), *robot.rglob("*")])


@needs_qdrant
def test_sync_adds_each_photo_once_and_image_search_survives_a_restart(world, tmp_path):
    photos = collect(world)
    with photosearch.open_memory(index=tmp_path / "index", embed=FakeEmbed()) as memory:
        assert photosearch.sync(memory=memory, photos=photos) == {"added": 4, "unchanged": 0, "skipped": []}
        assert photosearch.sync(memory=memory, photos=photos) == {"added": 0, "unchanged": 4, "skipped": []}
    with photosearch.open_memory(index=tmp_path / "index", embed=FakeEmbed()) as memory:
        asked = world[1] / "red_chair_0001.png"
        answer = photosearch.search_image(memory=memory, photos=photos, query_photo=asked, k=2)
    assert names(answer) == ["red_chair_0002.png", "stop1.png"]
    assert answer["results"][0]["score"] >= answer["results"][1]["score"]


@needs_qdrant
def test_a_changed_verdict_renews_the_entry_without_a_second_one(world, tmp_path):
    with photosearch.open_memory(index=tmp_path / "index", embed=FakeEmbed()) as memory:
        photosearch.sync(memory=memory, photos=collect(world))
        mission(world[0], "m4", world[1] / "blue_barrel_0003.png", label="blue barrel", verdict="confirmed")
        assert photosearch.sync(memory=memory, photos=collect(world))["added"] == 1
        stored = memory.indexed()
    assert len(stored) == 4
    assert stored[str(world[1] / "blue_barrel_0003.png")]["verdicts"] == {"blue barrel": "confirmed"}


@needs_qdrant
def test_a_photo_that_differs_from_its_record_is_flagged_and_not_added(world, tmp_path):
    path = world[1] / "red_chair_0001.png"
    path.write_bytes(b"1 1 other")
    photos = collect(world)
    assert photosearch.result(photos[str(path)])["file_changed"] is True
    with photosearch.open_memory(index=tmp_path / "index", embed=FakeEmbed()) as memory:
        done = photosearch.sync(memory=memory, photos=photos)
    assert done["added"] == 3 and done["skipped"][0][0] == str(path)


@needs_qdrant
def test_image_search_for_a_label_never_detected_says_so(world, tmp_path):
    with photosearch.open_memory(index=tmp_path / "index", embed=FakeEmbed()) as memory:
        photosearch.sync(memory=memory, photos=collect(world))
        answer = photosearch.search_image(memory=memory, photos=collect(world),
                                          query_photo=world[1] / "red_chair_0001.png", label="forklift")
    assert answer["message"] == "no matches for this label" and answer["results"] == []


def test_the_text_command_prints_results(world, capsys):
    code = photosearch.main(["text", "blue barrel", "--store", str(world[0]), "--robot-photos", str(world[1])])
    assert code == 0 and "[? unverified] blue barrel" in capsys.readouterr().out
