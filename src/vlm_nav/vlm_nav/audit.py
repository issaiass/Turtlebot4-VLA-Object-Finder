"""Audit record of who changed what (plan task 27-R.3). One JSON line per request that can change something.

"Who" is the role, the client address, and a short hash of the session token (never the token). The request body is
never stored, so a PIN or an app password cannot reach this file. Reading routes are not recorded.
"""
import datetime
import hashlib
import json
import threading
from pathlib import Path

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
UNAUDITED_ROUTES = frozenset({"/api/manual/drive"})  # a heartbeat five times a second; the takeover itself is recorded


def who(token):
    """A short stable name for a session, safe to store."""
    return hashlib.sha256((token or "").encode()).hexdigest()[:8]


class AuditLog:
    """Append-only JSON lines in one file."""

    def __init__(self, path, clock=None):
        self.path = Path(path)
        self.clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))
        self._lock = threading.Lock()

    def record(self, *, role, client, session, method, route, mission_id, status, reason=None):
        """Write one line: when, who, what route, which mission, and the result (HTTP status and reason code)."""
        entry = {
            "ts": self.clock().isoformat(), "role": role, "client": client, "session": session, "method": method,
            "route": route, "mission_id": mission_id, "status": status, "reason": reason,
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry

    def read(self, mission_id=None):
        """Every entry, or only those of one mission."""
        if not self.path.exists():
            return []
        entries = [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return entries if mission_id is None else [e for e in entries if e["mission_id"] == mission_id]
