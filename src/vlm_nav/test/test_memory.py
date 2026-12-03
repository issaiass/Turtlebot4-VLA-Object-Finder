import hashlib
import os

import numpy as np
import pytest

from vlm_nav.memory import Landmark, LandmarkStore, OperatorNotes, PhotoMemory, mem0_config
from vlm_nav.reasons import RejectedInput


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
