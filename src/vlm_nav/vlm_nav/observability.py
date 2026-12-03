"""Structured records for every input and its reason code (plan epic 7).

One JSON object per line, under MISSION_STORE. Secrets are never recorded: fields named like
passwords or PINs are redacted, and audio is not stored, only transcripts.
"""

import collections
import datetime
import hashlib
import json
import re
import time
from pathlib import Path

from vlm_nav.reasons import ALL_CODES

SECRET_KEYS = re.compile(r"(pass|pin|secret|token|key|cookie)", re.I)
REDACTED = "[redacted]"


def redact(value):
    """Copy of a value with secret-looking fields (password, PIN, token, key, cookie) replaced."""
    if isinstance(value, dict):
        return {k: (REDACTED if SECRET_KEYS.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def input_hash(text):
    """Short SHA-256 of an input, so logs can match inputs without storing them."""
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:16]


class Journal:
    """Per-mission structured log (one JSON line per input). Counts rejections by reason code."""

    def __init__(self, folder, clock=time.time):
        self.folder = Path(folder)
        self.clock = clock
        self.counts = collections.Counter()

    def _path(self, mission_id):
        return self.folder / f"{mission_id}.jsonl"

    def record(self, mission_id, source, decision, input_text=None, reason=None, detail=None):
        """decision: 'accepted' or 'rejected'. A rejection must carry a known reason code."""
        if decision == "rejected" and reason not in ALL_CODES:
            raise ValueError("A rejected input needs a known reason code.")
        entry = {
            "ts": datetime.datetime.fromtimestamp(self.clock(), datetime.timezone.utc).isoformat(),
            "mission_id": mission_id,
            "source": source,
            "decision": decision,
            "reason": reason,
            "input_hash": input_hash(input_text) if input_text is not None else None,
            "detail": redact(detail or {}),
        }
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self._path(mission_id), "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, sort_keys=True) + "\n")
        if decision == "rejected":
            self.counts[reason] += 1
        return entry

    def read(self, mission_id):
        """Return the journal entries of a mission (empty when none)."""
        path = self._path(mission_id)
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def purge(self, retention_days, now=None):
        """Delete mission journals older than the retention period. Returns the number removed."""
        now = now if now is not None else self.clock()
        cutoff = now - retention_days * 86400
        removed = 0
        if not self.folder.exists():
            return 0
        for path in self.folder.glob("*.jsonl"):
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        return removed
