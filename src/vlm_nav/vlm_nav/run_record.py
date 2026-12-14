"""Mission records and their index rows (plan tasks 20.2 to 20.6 and 20.10; no ROS imports).

Write order: the record file first, the index row second. Neither failure stops a mission: it is logged, and the
index can be made again from the files with `python3 -m vlm_nav.runindex rebuild`.
"""

import datetime
import json
import logging
import os
import threading
from pathlib import Path

from vlm_nav import runindex
from vlm_nav.mission import TERMINAL, State
from vlm_nav.photos import describe_photo

FORMAT = 1
EVENTS_FOLDER = "events"  # `events/<id>.ndjson`: the mission's event list, one JSON event per line, for replay
LOG = logging.getLogger(__name__)


def _time(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).isoformat()


def _times(events):
    """(created, started, finished) of a mission, read from its event log."""
    created = started = finished = None
    terminal = {state.value for state in TERMINAL}
    for event in events:
        if event.type == "mission.created":
            created = _time(event.ts)
        elif event.type == "mission.state":
            if started is None and event.payload.get("to") == State.RUNNING.value:
                started = _time(event.ts)
            if event.payload.get("to") in terminal:
                finished = _time(event.ts)
    return created, started, finished


def mission_record(mission, known_photos=None):
    """Everything about a mission that the index needs, as plain data.

    A photo described by an earlier save keeps that description, so a hash taken when the photo was new stays.
    """
    known_photos = known_photos or {}
    photos = {}

    def photo(path, sha256=None):
        if not path:
            return None
        path = str(path)
        if path not in photos:
            entry = dict(known_photos.get(path) or describe_photo(path))
            if sha256:
                entry["sha256"] = sha256  # taken by the agent when it stored the landmark
            photos[path] = entry
        return path

    created, started, finished = _times(mission.log.since())
    mode = "agent" if mission.goal is not None else ("plan" if mission.stops else None)
    stops = [
        {"n": s.id, "x": s.x, "y": s.y, "yaw": s.yaw, "reason": s.reason, "outcome": s.status,
         "findings": list(s.findings or []), "photo": photo(s.photo)}
        for s in list(mission.stops)
    ]
    landmarks = [
        {"name": name, "label": item.get("label", name), "x": item.get("x"), "y": item.get("y"),
         "photo": photo(item.get("photo"), sha256=item.get("sha256"))}
        for name, item in sorted(dict(mission.landmarks).items())
    ]
    return {"format": FORMAT, "id": mission.id, "text": mission.text, "language": mission.language, "mode": mode,
            "status": mission.state.value, "created_at": created, "started_at": started, "finished_at": finished,
            "stops": stops, "photos": photos, "landmarks": landmarks}


class RunRecorder:
    """Saves missions into the store: `records/<id>.json`, then the rows in `runs.sqlite`."""

    def __init__(self, store, journal):
        self.store = Path(store)
        self.journal = journal
        self.database = self.store / runindex.DATABASE
        self._lock = threading.Lock()
        self._warned = set()
        try:
            with runindex.connect(self.database):
                pass  # the schema exists from the first start
        except Exception:  # noqa: BLE001 - the service must start without its index
            LOG.warning("the run index at %s cannot be opened", self.database, exc_info=True)

    def save(self, mission):
        """Write the record, then index it. Returns True when both worked. Never raises."""
        with self._lock:
            step = "the mission record could not be written"
            try:
                path = self.store / runindex.RECORDS / f"{mission.id}.json"
                record = mission_record(mission, known_photos=self._known_photos(path))
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(record, indent=1), encoding="utf-8")
                os.replace(temp, path)
                step = "the event list could not be written"
                self._write_events(mission)
                step = "the run index could not be updated"
                with runindex.connect(self.database) as conn, runindex.transaction(conn):
                    runindex.index_mission(conn, record, self.journal.read(mission.id))
                    landmarks = self.store / runindex.LANDMARK_FILE
                    if landmarks.exists():
                        runindex.index_landmark_file(conn, landmarks)
            except Exception as error:  # noqa: BLE001 - recording must never stop a mission
                LOG.warning("%s for mission %s", step, mission.id, exc_info=True)
                self._warn(mission, f"Warning: {step} ({error}). The mission continues.")
                return False
            return True

    def _write_events(self, mission):
        """The whole event list of the mission, beside its record; a replay reads it back event for event."""
        path = self.store / EVENTS_FOLDER / f"{mission.id}.ndjson"
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text("".join(json.dumps(event.to_dict()) + "\n" for event in mission.log.since()), encoding="utf-8")
        os.replace(temp, path)

    def _warn(self, mission, text):
        if mission.id not in self._warned:  # once per mission: a full disk must not flood the timeline
            self._warned.add(mission.id)
            mission.log.append("agent.decision", {"text": text, "kind": "warning"})

    @staticmethod
    def _known_photos(path):
        try:
            photos = json.loads(path.read_text(encoding="utf-8"))["photos"]
        except (OSError, ValueError, KeyError):
            return {}
        # A photo that could not be read before is looked at again.
        return {key: entry for key, entry in photos.items() if entry.get("taken_at")}
