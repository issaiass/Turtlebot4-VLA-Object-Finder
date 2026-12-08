"""A record of every configuration change with the old and the new value (plan task 27-U.3; no ROS imports).

Two sources are logged to `<store>/config.jsonl`:
- the operator's settings (`PUT /api/settings`): who, which setting, old value, new value;
- the `.env` values the gateway starts with: compared with the previous start, so a changed model, retention period
  or similar shows up once, at the start that first used it.

Secrets (a PIN hash, a token, an app password) are only ever recorded as changed: the log line says `[secret]`,
never a value or a fingerprint of it.
"""

import datetime
import hashlib
import json
import os
import threading
from pathlib import Path

from vlm_nav.observability import SECRET_KEYS

SECRET = "[secret]"
# Environment values worth logging when they change. Values of names that look secret are recorded as `[secret]`.
WATCHED_ENV = (
    "RETENTION_DAYS", "BLUR_FACES", "WAYPOINT_CLEARANCE_M", "SESSION_TTL_MIN", "RATE_LIMIT_PER_MIN", "VISION_MODEL",
    "REASONING_MODEL", "STT_MODEL", "MODEL_REQUIRES_GPU", "AGENT_TWO_SIGHTINGS", "MISSION_EXECUTOR", "LAN_HOST",
    "PIN_HASH", "REVIEWER_PIN_HASH", "AGENT_TOKEN", "GMAIL_APP_PASSWORD",
)


def shown(key, value):
    """The value as it may be written: a secret is `[secret]`, an unset value is None."""
    if value is None or value == "":
        return None
    return SECRET if SECRET_KEYS.search(key) else value


class ConfigLog:
    """Append-only JSON lines plus the last environment seen."""

    def __init__(self, folder, clock=None):
        self.folder = Path(folder)
        self.path = self.folder / "config.jsonl"
        self.state = self.folder / "config_state.json"
        self.clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))
        self._lock = threading.Lock()

    def record(self, *, source, key, old, new, role=None, session=None):
        """One line for one changed value. Nothing is written when old and new are the same."""
        if old == new:
            return None
        entry = {
            "ts": self.clock().isoformat(), "source": source, "key": key, "old": shown(key, old),
            "new": shown(key, new), "role": role, "session": session,
        }
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry

    def record_start(self, environ=None, names=WATCHED_ENV):
        """Compare the watched environment values with the previous start and log each difference.

        The first start only stores the values (there is nothing to compare). Returns the entries written.
        """
        environ = os.environ if environ is None else environ
        # A secret is kept in the state file only as a short SHA-256, to notice a change; the log never has it.
        now = {name: self._comparable(name, environ.get(name)) for name in names}
        try:
            before = json.loads(self.state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            before = None
        written = []
        if before is not None:
            for name in names:
                entry = self.record(source="env", key=name, old=before.get(name), new=now[name])
                if entry:
                    written.append(entry)
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.state.write_text(json.dumps(now, sort_keys=True), encoding="utf-8")
        return written

    @staticmethod
    def _comparable(name, value):
        if not value:
            return None
        if SECRET_KEYS.search(name):
            return "sha256:" + hashlib.sha256(value.encode()).hexdigest()[:12]
        return value

    def read(self):
        """Every logged change, oldest first."""
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
