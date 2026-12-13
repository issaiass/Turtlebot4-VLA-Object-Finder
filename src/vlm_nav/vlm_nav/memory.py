"""Agent memory, split by kind (docs/spikes.md, decision 2026-11-26).

- LandmarkStore: exact robot state (name, label, pose, photo, hash). A JSON file. Never summarised.
- PhotoMemory: photos found by image similarity, with the VLM caption and exact metadata kept beside
  each vector. A local Qdrant collection. The embedder is injected (CLIP in production, a fake in tests).
- OperatorNotes: text notes and preferences through Mem0 with local models. Telemetry is off. This
  class only builds and checks the configuration here; running it needs an approved embedding model.
"""

import json
import math
import os
import time
import uuid
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from vlm_nav.reasons import RejectedInput, SETTING_INVALID


# A sighting this far (m) from the stored position of the same landmark is a different place, not a new measurement
# of the same one. Chosen, not measured: twice the 0.5 m a sighting may be off and still count (the benchmark limit).
MOVED_M = 1.0


@dataclass(frozen=True)
class Landmark:
    """An exact object position found by the robot: name, label, map position, photo path, and the photo SHA-256.

    `found_at` is when it was first stored and `last_seen` when it was last sighted; `sightings` counts them. When
    a sighting of the same label lands more than MOVED_M from the stored position, `moved` is set, the new position
    becomes the current one, and the old one stays in `moves` (position, and when it was last seen there).
    """

    name: str
    label: str
    x: float
    y: float
    photo: str
    sha256: str
    found_at: float
    last_seen: float = 0.0  # 0: not set, the time it was found
    sightings: int = 1
    moved: bool = False
    moves: tuple = ()


class LandmarkStore:
    """Exact landmarks. Writes are atomic: a crash cannot leave a half-written file."""

    def __init__(self, path):
        self.path = Path(path)
        self._items = {}
        if self.path.exists():
            for item in json.loads(self.path.read_text(encoding="utf-8")):
                item = {**item, "moves": tuple(item.get("moves", ()))}
                item.setdefault("last_seen", item["found_at"])  # a file from before sightings were counted
                self._items[item["name"]] = Landmark(**item)

    def add(self, landmark):
        """Store a landmark (its name is normalised to lower case) and write the file atomically."""
        if not landmark.name or not landmark.name.strip():
            raise RejectedInput(SETTING_INVALID, "A landmark needs a name.")
        key = landmark.name.strip().lower()
        landmark = self._merged(self._items.get(key), landmark)
        self._items[key] = landmark
        self._save()
        return landmark

    @staticmethod
    def _merged(old, new):
        """The landmark to keep when `new` is stored under a name that may already hold `old`.

        Another label under the same name replaces it. The same label is one landmark seen again: a sighting near the
        stored position refreshes it; one far from it marks it moved and keeps the old position in `moves`.
        """
        seen = new.last_seen or new.found_at
        if old is None or old.label != new.label:
            return replace(new, last_seen=seen)
        moves = old.moves
        moved = old.moved
        if math.hypot(new.x - old.x, new.y - old.y) > MOVED_M:
            moves = old.moves + ({"x": old.x, "y": old.y, "last_seen": old.last_seen or old.found_at},)
            moved = True
        return replace(new, found_at=old.found_at, last_seen=seen, sightings=old.sightings + 1, moved=moved,
                       moves=moves)

    def get(self, name):
        """Return the landmark with this name, or None."""
        return self._items.get((name or "").strip().lower())

    def all(self):
        """Return every landmark, oldest first."""
        return sorted(self._items.values(), key=lambda item: item.found_at)

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps([asdict(item) for item in self.all()], indent=2), encoding="utf-8")
        os.replace(temp, self.path)


class PhotoMemory:
    """Find photos by similarity. Payload (caption, pose, hash) is returned exactly, not re-generated."""

    def __init__(self, client, embed, collection="photos", clock=time.time):
        self.client = client
        self.embed = embed
        self.collection = collection
        self.clock = clock
        self._dim = None

    def _ensure(self, dim):
        from qdrant_client.models import Distance, VectorParams

        if self._dim is None:
            if not self.client.collection_exists(self.collection):
                self.client.create_collection(self.collection, VectorParams(size=dim, distance=Distance.COSINE))
            self._dim = dim

    def add(self, photo_path, caption, labels, verdicts, pose, sha256, record=None):
        """Store a photo's vector and what is known about it. Adding the same file again replaces the entry.

        `record` names the photo in the mission record when the embedded file is another one (the clean frame).
        """
        from qdrant_client.models import PointStruct

        vector = np.asarray(self.embed(photo_path), dtype=np.float32)
        self._ensure(int(vector.shape[0]))
        point_id = str(uuid.uuid5(namespace=uuid.NAMESPACE_URL, name=str(record or photo_path)))
        payload = {
            "photo": str(photo_path),
            "caption": caption,
            "labels": list(labels),
            "verdicts": dict(verdicts),
            "pose": list(pose),
            "sha256": sha256,
            "taken_at": self.clock(),
            "record": str(record or photo_path),
        }
        self.client.upsert(self.collection, [PointStruct(id=point_id, vector=vector.tolist(), payload=payload)])
        return point_id

    def indexed(self):
        """The payload of every stored photo, by its record name."""
        found, offset = {}, None
        if not self.client.collection_exists(self.collection):
            return found
        while True:
            points, offset = self.client.scroll(self.collection, limit=256, offset=offset, with_payload=True)
            for point in points:
                found[point.payload.get("record", point.payload["photo"])] = point.payload
            if offset is None:
                return found

    def search_image(self, photo_path, k=3):
        """Return the stored photos most similar to the given image file (cosine similarity, best first)."""
        return self.search_vector(self.embed(photo_path), k)

    def search_vector(self, vector, k=3):
        """Return the stored photos most similar to an embedding vector. Empty when nothing is stored yet."""
        if not self.client.collection_exists(self.collection):  # a stored collection, also after a restart
            return []
        hits = self.client.query_points(
            self.collection, query=np.asarray(vector, dtype=np.float32).tolist(), limit=k
        ).points
        return [{"score": round(float(hit.score), 4), **hit.payload} for hit in hits]


MEM0_DEFAULTS = {"telemetry": False}


def mem0_config(ollama_url, llm_model, embed_model, embed_dims, qdrant_path):
    """Configuration for Mem0 with local models only. No cloud keys. Checked by tests; not run here."""
    if not all([ollama_url, llm_model, embed_model, embed_dims, qdrant_path]):
        raise RejectedInput(SETTING_INVALID, "Mem0 needs the Ollama URL, both models, and the store path.")
    return {
        "llm": {
            "provider": "ollama",
            "config": {"model": llm_model, "ollama_base_url": ollama_url, "temperature": 0.0},
        },
        "embedder": {
            "provider": "ollama",
            "config": {"model": embed_model, "ollama_base_url": ollama_url, "embedding_dims": int(embed_dims)},
        },
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "collection_name": "operator_notes",
                "path": str(qdrant_path),
                "embedding_model_dims": int(embed_dims),
            },
        },
    }


class OperatorNotes:
    """Operator notes and preferences. Telemetry is disabled before Mem0 is imported."""

    def __init__(self, config, memory_factory=None):
        os.environ["MEM0_TELEMETRY"] = "False"
        self.config = config
        self._factory = memory_factory
        self._memory = None

    def _get(self):
        if self._memory is None:
            if self._factory is None:
                from mem0 import Memory  # imported lazily: heavy dependency, not verified in this repo

                self._factory = Memory.from_config
            self._memory = self._factory(self.config)
        return self._memory

    def remember(self, text, user_id="operator"):
        # infer=False stores the note as written. Fact extraction needs a long prompt, which the
        # 2048-token inference context cannot hold (verified 2026-11-26).
        """Store a note for this operator, kept as written (infer=False).

        Fact extraction needs a longer prompt than the 2,048-token inference context.
        """
        return self._get().add(text, user_id=user_id, infer=False)

    def recall(self, query, user_id="operator", limit=5):
        """Find operator notes similar to `query`, limited to this operator."""
        return self._get().search(query, filters={"user_id": user_id}, limit=limit)
