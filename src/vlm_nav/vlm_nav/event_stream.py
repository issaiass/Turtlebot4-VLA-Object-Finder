"""Server-sent events for the operator page (plan 38-L). No Flask here: the gateway wraps a Feed in a Response.

A client reads one stream and gets three kinds of event: `mission` (one per mission event, with its number as the SSE
id, so that a browser that reconnects sends it back as Last-Event-ID and misses nothing), and `status` and `position`
(the same bodies as GET /api/status and GET /api/position, sent when they change), and `ping`, sent when nothing else
was for a few seconds. A ping keeps proxies from closing a quiet stream, and it is an event, not a comment, because a
browser hands events to the page and not comments: the page uses it to notice a gateway that has gone silent.

Each stream runs in the thread of its own request and holds no lock while it writes, so a slow or stuck client can only
hold up itself. The number of open streams is limited, because each one keeps a thread.
"""
import json
import threading
import time

WAIT_S = 1.0  # the longest wait for a new mission event before the state is looked at again
STATE_EVERY_S = 1.0  # how often status and position are compared with what the client already has
KEEPALIVE_S = 5.0  # a quiet stream sends a ping this often
MAX_STREAMS = 8
RETRY_MS = 1000  # tells the browser how long to wait before it reconnects (its own default is about 3 s)


class Slots:
    """The open streams, counted. `take` is False when the limit is reached."""

    def __init__(self):
        self._open = 0
        self._lock = threading.Lock()

    @property
    def open(self):
        with self._lock:
            return self._open

    def take(self):
        with self._lock:
            if self._open >= MAX_STREAMS:
                return False
            self._open += 1
            return True

    def release(self):
        with self._lock:
            if self._open > 0:
                self._open -= 1


def frame(name, data, event_id=None):
    lines = [] if event_id is None else [f"id: {event_id}"]
    return "\n".join(lines + [f"event: {name}", "data: " + json.dumps(data)]) + "\n\n"


class Feed:
    """The body of one stream: an iterator of text that gives its place back when it ends or is closed.

    `log` is a mission's EventLog or None, `since` the last event number the client has, `state()` returns
    {"status": ..., "position": ...} and `alive()` is False once the session has ended."""

    def __init__(self, log, since, state, alive, slots, clock=time.monotonic):
        self._slots, self._released = slots, False
        self._run = self._frames(log, since, state, alive, clock)

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self._run)
        except BaseException:
            self._release()
            raise

    def close(self):  # called by the server when the client goes away, also before the first frame was read
        self._run.close()
        self._release()

    def _release(self):
        if not self._released:
            self._released = True
            self._slots.release()

    @staticmethod
    def _frames(log, since, state, alive, clock):
        sent, checked, wrote_at = {}, None, clock()
        yield f"retry: {RETRY_MS}\n\n"
        while alive():
            wrote = False
            if log is not None:
                for event in log.since(since):
                    yield frame("mission", event.to_dict(), event.seq)
                    since, wrote = event.seq, True
            now = clock()
            if checked is None or now - checked >= STATE_EVERY_S:
                checked = now
                for name, value in state().items():
                    text = json.dumps(value, sort_keys=True)
                    if sent.get(name) != text:
                        sent[name] = text
                        yield frame(name, value)
                        wrote = True
            if wrote:
                wrote_at = clock()
            elif clock() - wrote_at >= KEEPALIVE_S:
                wrote_at = clock()
                yield frame("ping", {})
            elif log is not None:
                log.wait_after(since, WAIT_S)
            else:
                time.sleep(WAIT_S)
