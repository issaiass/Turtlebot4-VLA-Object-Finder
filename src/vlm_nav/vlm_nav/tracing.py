"""Spans for agent steps, model calls, tool actions and changing gateway requests (plan epic 27.2; no ROS imports).

A span is one JSON line in `<store>/traces/<mission id>.jsonl`, written when it ends. The journal file comes first;
an exporter (for example to OpenTelemetry) is an optional callable that receives the same dict afterwards, and a failing
exporter never breaks the mission. Attributes are limited so that a span cannot carry what must not leave the process:
only short numbers, booleans and short strings are kept, and names that look like prompts, text, answers or secrets
are dropped (and counted).
"""

import contextlib
import contextvars
import json
import re
import threading
import time
import uuid
from pathlib import Path

from vlm_nav.observability import SECRET_KEYS

MAX_VALUE = 64
BLOCKED_KEYS = re.compile(r"(prompt|text|transcript|answer|message|input|content|reason_text|detail)", re.I)
_current = contextvars.ContextVar("span", default=None)


def clean(attrs):
    """(kept attributes, number dropped): scalars only, short strings, no prompt-like or secret-like names."""
    kept, dropped = {}, 0
    for key, value in attrs.items():
        key = str(key)
        scalar = isinstance(value, (bool, int, float)) or (isinstance(value, str) and len(value) <= MAX_VALUE)
        if SECRET_KEYS.search(key) or BLOCKED_KEYS.search(key) or not scalar:
            dropped += 1
        else:
            kept[key] = value
    return kept, dropped


class Span:
    """A running span. `set(**attrs)` adds attributes; `fail(code)` marks it failed."""

    def __init__(self, tracer, name, mission_id, attrs):
        self.tracer, self.name, self.mission_id = tracer, name, mission_id or "-"
        self.attrs = dict(attrs)
        self.status = "ok"
        self.span_id = uuid.uuid4().hex[:16]
        parent = _current.get()
        self.parent_id = parent.span_id if parent is not None else None
        self.started = tracer.clock()
        self._token = None

    def set(self, **attrs):
        self.attrs.update(attrs)

    def fail(self, code):
        self.status = "error"
        self.attrs["error"] = str(code)[:MAX_VALUE]

    def enter(self):
        self._token = _current.set(self)
        return self

    def end(self):
        if self._token is not None:
            _current.reset(self._token)
            self._token = None
        self.tracer.finish(self)


class Tracer:
    """Writes spans to the per-mission trace file, then to the optional exporter."""

    def __init__(self, folder, clock=time.time, exporter=None):
        self.folder, self.clock, self.exporter = Path(folder), clock, exporter
        self._lock = threading.Lock()

    def start(self, name, mission_id=None, **attrs):
        """A span that stays open until `end()`; use it where a `with` block does not fit."""
        return Span(self, name, mission_id, attrs)

    @contextlib.contextmanager
    def span(self, name, mission_id=None, **attrs):
        span = self.start(name, mission_id, **attrs).enter()
        try:
            yield span
        except BaseException as error:
            span.fail(type(error).__name__)
            raise
        finally:
            span.end()

    def finish(self, span):
        attrs, dropped = clean(span.attrs)
        entry = {
            "trace_id": span.mission_id, "span_id": span.span_id, "parent_id": span.parent_id, "name": span.name,
            "start": span.started, "duration_ms": round((self.clock() - span.started) * 1000, ndigits=3),
            "status": span.status, "attrs": attrs, "dropped_attrs": dropped,
        }
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            with self._lock, open(self.folder / f"{span.mission_id}.jsonl", "a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, sort_keys=True) + "\n")
        except OSError:
            return  # tracing never stops a mission
        if self.exporter is not None:
            try:
                self.exporter(entry)
            except Exception:  # an exporter that fails is ignored; the journal copy is already written
                pass

    def read(self, mission_id):
        """The spans of a mission in the order they ended (empty when none)."""
        path = self.folder / f"{mission_id}.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
