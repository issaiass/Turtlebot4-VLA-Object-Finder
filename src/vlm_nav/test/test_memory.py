import hashlib
import importlib.util
import os

import numpy as np
import pytest

from vlm_nav.memory import Landmark, LandmarkStore, OperatorNotes, PhotoMemory, mem0_config
from vlm_nav.reasons import RejectedInput

needs_qdrant = pytest.mark.skipif(
    importlib.util.find_spec("qdrant_client") is None,
    reason="qdrant_client is in the search image, not in the ROS image",
)


def landmark(name, x=1.0, y=2.0, t=1.0):
    return Landmark(name=name, label=name, x=x, y=y, photo=f"{name}.png", sha256="ab" * 32, found_at=t)


def test_landmark_roundtrip_is_exact_and_names_are_case_insensitive(tmp_path):
    store = LandmarkStore(tmp_path / "landmarks.json")
    store.add(landmark("Green Chair", x=3.25, y=-1.5))
    got = store.get("green chair")
    assert (got.x, got.y) == (3.25, -1.5)
    assert store.get("GREEN CHAIR") is not None
    assert store.get("red chair") is None


def test_landmarks_survive_a_restart(tmp_path):
    LandmarkStore(tmp_path / "l.json").add(landmark("dock", x=-3.0, y=-1.0))
    again = LandmarkStore(tmp_path / "l.json")
    assert again.get("dock").x == -3.0


def test_landmark_write_leaves_no_temp_file(tmp_path):
    LandmarkStore(tmp_path / "l.json").add(landmark("a"))
    assert not (tmp_path / "l.json.tmp").exists()


def test_landmark_needs_a_name(tmp_path):
    with pytest.raises(RejectedInput):
        LandmarkStore(tmp_path / "l.json").add(landmark("   "))


class FakeEmbed:
    """Deterministic: the vector is a function of the file's bytes, so identical files match."""

    def __call__(self, path):
        digest = hashlib.sha256(open(path, "rb").read()).digest()
        vector = np.frombuffer(digest * 4, dtype=np.uint8).astype(np.float32)[:64] + 1.0
        return vector


def write(path, text):
    path.write_bytes(text.encode())
    return path


@needs_qdrant
def test_photo_search_returns_the_matching_photo_with_exact_payload(tmp_path):
    from qdrant_client import QdrantClient

    memory = PhotoMemory(QdrantClient(":memory:"), FakeEmbed())
    a = write(tmp_path / "a.png", "green chair photo")
    b = write(tmp_path / "b.png", "red chair photo")
    memory.add(
        a, "a green chair near aisle A", ["green chair"], {"green chair": "confirmed"}, (1.0, 2.0, 0.0), "deadbeef"
    )
    memory.add(b, "a red chair by the dock", ["red chair"], {"red chair": "confirmed"}, (-3.0, -1.0, 0.0), "cafe")
    hits = memory.search_image(a, k=1)
    assert hits[0]["photo"] == str(a)
    assert hits[0]["caption"] == "a green chair near aisle A"
    assert hits[0]["sha256"] == "deadbeef" and hits[0]["pose"] == [1.0, 2.0, 0.0]


@needs_qdrant
def test_search_on_an_empty_memory_returns_nothing(tmp_path):
    from qdrant_client import QdrantClient

    memory = PhotoMemory(QdrantClient(":memory:"), FakeEmbed())
    assert memory.search_image(write(tmp_path / "q.png", "q")) == []


def test_mem0_config_is_local_only_and_checked():
    config = mem0_config("http://127.0.0.1:8081", "qwen3-vl:4b-instruct", "nomic-embed-text", 768, "/data/notes")
    assert config["llm"]["provider"] == "ollama" and config["embedder"]["provider"] == "ollama"
    assert config["vector_store"]["provider"] == "qdrant"
    assert "api_key" not in str(config).lower()
    with pytest.raises(RejectedInput):
        mem0_config("", "m", "e", 768, "/x")


def test_operator_notes_turn_telemetry_off_and_use_the_factory(tmp_path):
    calls = {}

    class FakeMemory:
        def add(self, text, user_id, infer):
            calls["added"] = (text, user_id, infer)
            return {"id": 1}

        def search(self, query, filters, limit):
            return {"results": [{"memory": query, "user": filters["user_id"]}]}

    notes = OperatorNotes({"x": 1}, memory_factory=lambda config: FakeMemory())
    notes.remember("the operator prefers short reports")
    assert calls["added"] == ("the operator prefers short reports", "operator", False)
    assert os.environ["MEM0_TELEMETRY"] == "False"
    assert notes.recall("reports")["results"][0]["memory"] == "reports"


def test_a_new_landmark_counts_one_sighting_and_has_a_last_seen_time(tmp_path):
    store = LandmarkStore(tmp_path / "l.json")
    store.add(landmark("red chair", t=10.0))
    got = store.get("red chair")
    assert (got.sightings, got.moved, got.moves, got.last_seen, got.found_at) == (1, False, (), 10.0, 10.0)


def test_a_sighting_near_the_stored_position_refreshes_the_landmark(tmp_path):
    store = LandmarkStore(tmp_path / "l.json")
    store.add(landmark("red chair", x=1.0, y=2.0, t=10.0))
    store.add(landmark("red chair", x=1.3, y=2.2, t=50.0))
    got = store.get("red chair")
    assert (got.sightings, got.moved, got.moves) == (2, False, ())
    assert (got.found_at, got.last_seen) == (10.0, 50.0)
    assert (got.x, got.y) == (1.3, 2.2)


def test_a_landmark_that_moves_keeps_both_positions_and_is_marked_moved(tmp_path):
    """Plan 29-M.2 and 29-M.3."""
    store = LandmarkStore(tmp_path / "l.json")
    store.add(landmark("red chair", x=1.0, y=2.0, t=10.0))
    store.add(landmark("red chair", x=4.0, y=-1.0, t=90.0))
    got = store.get("red chair")
    assert got.moved is True
    assert (got.x, got.y) == (4.0, -1.0)
    assert got.moves == ({"x": 1.0, "y": 2.0, "last_seen": 10.0},)
    assert (got.found_at, got.last_seen, got.sightings) == (10.0, 90.0, 2)
    # it was written, and a restart reads it back with both positions
    again = LandmarkStore(tmp_path / "l.json").get("red chair")
    assert again.moved is True and again.moves[0]["x"] == 1.0 and (again.x, again.y) == (4.0, -1.0)


def test_a_second_move_adds_a_second_record(tmp_path):
    store = LandmarkStore(tmp_path / "l.json")
    for x, t in ((0.0, 1.0), (3.0, 2.0), (6.0, 3.0)):
        store.add(landmark("box", x=x, y=0.0, t=t))
    got = store.get("box")
    assert [m["x"] for m in got.moves] == [0.0, 3.0] and got.sightings == 3 and got.x == 6.0


def test_the_distance_for_moved_is_a_strict_limit(tmp_path):
    store = LandmarkStore(tmp_path / "l.json")
    store.add(landmark("box", x=0.0, y=0.0, t=1.0))
    store.add(landmark("box", x=1.0, y=0.0, t=2.0))  # exactly MOVED_M: still the same place
    assert store.get("box").moved is False
    store.add(landmark("box", x=2.01, y=0.0, t=3.0))  # 1.01 m from the last position
    assert store.get("box").moved is True


def test_the_same_name_with_another_label_replaces_the_landmark(tmp_path):
    store = LandmarkStore(tmp_path / "l.json")
    store.add(landmark("spot", x=0.0, y=0.0, t=1.0))
    store.add(Landmark(name="spot", label="blue barrel", x=9.0, y=9.0, photo="p.png", sha256="cd" * 32, found_at=5.0))
    got = store.get("spot")
    assert (got.label, got.moved, got.sightings, got.moves) == ("blue barrel", False, 1, ())


def test_a_landmark_file_from_before_sightings_were_counted_still_loads(tmp_path):
    (tmp_path / "old.json").write_text(
        '[{"name": "dock", "label": "dock", "x": -3.0, "y": -1.0, "photo": "d.png", "sha256": "ab", "found_at": 7.0}]',
        encoding="utf-8")
    got = LandmarkStore(tmp_path / "old.json").get("dock")
    assert (got.last_seen, got.sightings, got.moved, got.moves) == (7.0, 1, False, ())
