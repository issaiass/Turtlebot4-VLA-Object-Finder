"""The navigator page's data and commands through the gateway (plan task 24-N.1; no ROS imports).

The navigator (`web_bridge`) answers on 127.0.0.1:8000 only. These routes let the operator page reach it behind the PIN
session, so port 8000 stays closed to the network. Reading routes pass the navigator's answer through. The two routes
that command the robot are guarded: an instruction is refused while a mission runs or is paused, while the robot's start
position is not trusted, and when too many arrive in a minute. Cancel is never refused.
"""

import collections
import time
import urllib.error
import urllib.request

from flask import Response, jsonify, request

from vlm_nav.mission import State
from vlm_nav.reasons import RejectedInput, MISSION_STATE_INVALID, PIN_RATE_LIMITED, POSITION_UNCONFIRMED

READ_TIMEOUT_S = 5
STREAM_TIMEOUT_S = 120  # an instruction runs for as long as the navigator allows; the navigator ends it itself
INSTRUCTIONS_PER_MINUTE = 6
CHUNK_BYTES = 4096
BUSY_STATES = (State.RUNNING, State.PAUSED)


class InstructionLimit:
    """At most `limit` instructions per client in any `window` seconds."""

    def __init__(self, limit=INSTRUCTIONS_PER_MINUTE, window=60.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._times = {}

    def take(self, client):
        """Count one instruction, or raise PIN_RATE_LIMITED when the client sent too many just now."""
        now = self.clock()
        times = self._times.setdefault(client, collections.deque())
        while times and now - times[0] > self.window:
            times.popleft()
        if len(times) >= self.limit:
            raise RejectedInput(PIN_RATE_LIMITED, "Too many instructions in a minute. Wait a moment and try again.")
        times.append(now)


def register(app, require_session, service, url, limit=None):
    """Add the `/api/navigator/...` routes to the gateway app. `url` is the navigator's address."""
    base = url.rstrip("/")
    limit = limit or InstructionLimit()

    def unreachable(error):
        return jsonify({"error": {"code": "NAVIGATOR_UNREACHABLE",
                                  "message": f"The navigator does not answer: {error}."}}), 502

    def fetch(path, method="GET", body=None):
        """(status, content type, bytes) of one short navigator answer; an error answer is passed on."""
        upstream = urllib.request.Request(base + path, data=body, method=method,
                                          headers={"Content-Type": "application/json"} if body else {})
        try:
            with urllib.request.urlopen(upstream, timeout=READ_TIMEOUT_S) as response:
                return response.status, response.headers.get_content_type(), response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers.get_content_type(), error.read()

    def passed_on(path):
        try:
            status, kind, data = fetch(path)
        except (urllib.error.URLError, OSError) as error:
            return unreachable(error)
        return Response(data, status=status, mimetype=kind, headers={"Cache-Control": "no-store"})

    def stream(upstream_request, kind):
        """Pass a long answer on as it arrives. Closing it closes the navigator's stream, which cancels the goal."""
        try:
            upstream = urllib.request.urlopen(upstream_request, timeout=STREAM_TIMEOUT_S)
        except urllib.error.HTTPError as error:
            return Response(error.read(), status=error.code, mimetype=error.headers.get_content_type())
        except (urllib.error.URLError, OSError) as error:
            return unreachable(error)

        def chunks():
            try:
                while True:
                    piece = upstream.read1(CHUNK_BYTES) if hasattr(upstream, "read1") else upstream.read(CHUNK_BYTES)
                    if not piece:
                        return
                    yield piece
            finally:
                upstream.close()

        return Response(chunks(), mimetype=kind, headers={"Cache-Control": "no-store"})

    @app.get("/api/navigator/status")
    @require_session
    def navigator_status():
        return passed_on("/status")

    @app.get("/api/navigator/telemetry")
    @require_session
    def navigator_telemetry():
        return passed_on("/telemetry")

    @app.get("/api/navigator/detection/<int:number>.jpg")
    @require_session
    def navigator_detection(number):
        return passed_on(f"/detection/{number}.jpg")

    @app.get("/api/navigator/depth.jpg")
    @require_session
    def navigator_depth():
        return passed_on("/depth.jpg")

    @app.get("/api/navigator/map.png")
    @require_session
    def navigator_map():
        return passed_on("/map.png")

    @app.get("/api/navigator/costmap/<name>.png")
    @require_session
    def navigator_costmap(name):
        if name not in ("global", "local"):
            return jsonify({"error": {"code": "TOOL_ARG_INVALID", "message": "Costmap is global or local."}}), 400
        return passed_on(f"/costmap/{name}.png")

    @app.get("/api/navigator/video_feed")
    @require_session
    def navigator_video():
        return stream(urllib.request.Request(base + "/video_feed"), "multipart/x-mixed-replace; boundary=frame")

    @app.post("/api/navigator/infer")
    @require_session
    def navigator_infer():
        active = service.active
        if active and service.get(active).state in BUSY_STATES:
            raise RejectedInput(
                MISSION_STATE_INVALID, "A mission is running. Stop it or wait before sending an instruction."
            )
        report = service.start_position()
        if report is not None and not report.get("trusted"):
            raise RejectedInput(
                POSITION_UNCONFIRMED,
                f"The robot does not move: {report.get('reason', 'its start position is not trusted')}. "
                "Confirm the position on the Mission tab first.",
            )
        limit.take(request.remote_addr or "unknown")
        body = request.get_data(cache=False)[:4096]
        upstream = urllib.request.Request(base + "/infer", data=body, method="POST",
                                          headers={"Content-Type": "application/json"})
        return stream(upstream, "application/x-ndjson")

    @app.post("/api/navigator/cancel")
    @require_session
    def navigator_cancel():
        try:
            status, kind, data = fetch("/cancel", method="POST", body=b"{}")
        except (urllib.error.URLError, OSError) as error:
            return unreachable(error)
        return Response(data, status=status, mimetype=kind)
