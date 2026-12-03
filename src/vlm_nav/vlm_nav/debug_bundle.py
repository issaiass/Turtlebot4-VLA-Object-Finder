"""Debug bundle: one zip with everything needed to explain a mission after the fact.

Contents:
  mission.json      mission state, text, stops, labels, and landmarks
  events.ndjson     the mission event log, one event per line
  journal.ndjson    every accepted and rejected input with its reason code
  photos.json       each photo path, whether it exists, and its SHA-256 now

Secrets never enter the bundle: the journal is already redacted when written.
"""

import hashlib
import io
import json
import zipfile
from pathlib import Path


def file_sha256(path):
    """SHA-256 of a file's bytes, or None when the file is missing."""
    target = Path(path)
    if not target.is_file():
        return None
    return hashlib.sha256(target.read_bytes()).hexdigest()


def photo_rows(stops):
    """One row per stop that recorded a photo: its path, whether it exists, and its current hash."""
    rows = []
    for stop in stops:
        if not stop.photo:
            continue
        rows.append(
            {
                "stop_id": stop.id,
                "path": stop.photo,
                "exists": Path(stop.photo).is_file(),
                "sha256_now": file_sha256(path=stop.photo),
            }
        )
    return rows


def build_bundle(*, mission, summary, events, journal):
    """Return the bundle as zip bytes. `summary` is the JSON view the page already shows."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mission.json", json.dumps(summary, indent=2, default=str))
        archive.writestr("events.ndjson", "".join(json.dumps(event.to_dict()) + "\n" for event in events))
        archive.writestr("journal.ndjson", "".join(json.dumps(entry) + "\n" for entry in journal))
        archive.writestr("photos.json", json.dumps(photo_rows(mission.stops), indent=2))
    return buffer.getvalue()
