"""HTTP gateway for the mission assistant (plan epics 4, 6, and 7).

Routes (all JSON; errors carry a reason code):
  POST /api/login                     {pin}              -> session cookie
  POST /api/logout
  GET  /api/status
  POST /api/missions                  {text, language}
  POST /api/agent/missions            {text, language, approve_actions, sighting_policy: flag | ask}
  POST /api/missions/<id>/plan
  POST /api/missions/<id>/approve
  POST /api/missions/<id>/run
  POST /api/missions/<id>/stop        always allowed with a session
  POST /api/missions/<id>/actions/<request_id>   {decision: approve | approve_all | deny}
  POST /api/missions/<id>/resume      {confirmed: true}
  POST /api/missions/<id>/correction/<proposal>/approve|deny   answer the proposal; approving runs it at a safe point
  POST /api/missions/<id>/correction  {text}   a proposal only; nothing moves until it is approved (plan section 22)
  POST /api/missions/<id>/report
  POST /api/manual/start | drive | end   take over, heartbeat drive, give control back (operator only, 32-D)
  GET  /api/missions/<id>/audit       who changed the mission and when (27-R.3)
  GET  /api/missions/<id>/trace       spans: steps, model calls, tools, changing requests (27-T)
  GET  /api/missions/<id>/report/preview   who gets it, from whom, file name, size, SHA-256
  GET  /api/missions/<id>/report.pdf       the built PDF, to read before it is sent
  POST /api/missions/<id>/send        {recipient, confirmed: true}
  GET  /api/missions/<id>/events?since=N   NDJSON, one event per line
  GET  /api/stream?mission=ID    server-sent events: mission events (resumable), status and position (plan 38-L)
  GET  /api/journal/<id>
  GET  /api/missions/<id>/debug   zip: mission, events, journal, photo hashes
  GET  /api/replay                 stored missions that can be replayed, newest first
  GET  /api/replay/<id>/events     the stored event list of one mission, NDJSON, as the live feed gave it (plan 12)
  GET  /api/position   POST /api/position/confirm {confirmed}   (the robot's assumed start position)
  GET  /api/settings   PUT /api/settings   {report_recipient, sender_address}
  GET  /api/config/changes            every setting and watched .env change, old and new value (27-U.3)
  GET  /                              the phone-first page
  GET  /photos                        photo and mission search page (read only; /api/photos/...)

The app is created by a factory, so tests drive it with Flask's test client and no network.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file, send_from_directory

from vlm_nav import event_stream, navigator_proxy, photo_pages
from vlm_nav.debug_bundle import build_bundle
from vlm_nav.report import sha256_file
from vlm_nav.mission import State
from vlm_nav.config_log import ConfigLog
from vlm_nav.audit import SAFE_METHODS, UNAUDITED_ROUTES, AuditLog, who
from vlm_nav.auth import OPERATOR, Login, RateLimiter, Sessions, lan_only, session_cookie
from vlm_nav.reasons import (
    RejectedInput, PIN_INVALID, PIN_RATE_LIMITED, MISSION_STATE_INVALID, SEND_NOT_CONFIRMED, POSITION_UNCONFIRMED,
    TOOL_ARG_INVALID, ROLE_FORBIDDEN,
)
from vlm_nav.settings import gmail_app_password

DEFAULT_WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
ERROR_STATUS = {
    PIN_INVALID: 401, PIN_RATE_LIMITED: 429, MISSION_STATE_INVALID: 409, POSITION_UNCONFIRMED: 409, ROLE_FORBIDDEN: 403,
}


STREAM_LIMIT = "STREAM_LIMIT"  # an answer of the gateway only, like NOT_FOUND: it is not a reason a mission rejects
MAX_VOICE_BYTES = 5 * 1024 * 1024
COOKIE_RUN_ALLOWANCE_S = 60 * 60  # longer than the 40-minute mission limit
APPROVE_ACTIONS_UNASKED = False  # per-action approval is off unless a mission asks for it
NO_TIME_LEFT = 0


def create_app(
    service,
    settings,
    pin_hash,
    zones,
    report_dir="reports",
    smtp_factory=None,
    sender=None,
    journal_log=None,
    session_ttl=1800,
    enforce_lan=True,
    web_root=DEFAULT_WEB,
    background=True,
    agent_executor=None,
    voice_url=None,
    robot_photos=None,
    mode="mock",
    navigator_url=None,
    reviewer_pin_hash=None,
):
    app = Flask(__name__, static_folder=None)
    web_root = Path(web_root)
    sessions = Sessions(ttl_seconds=session_ttl)
    # The browser keeps the cookie longer than an idle session lasts, so that a phone that slept through part of a
    # run can still send Stop. The server alone decides whether the session is valid.
    cookie_age = session_ttl + COOKIE_RUN_ALLOWANCE_S

    def start_run(work, *args, **options):
        """Run a mission, in the background unless the app was made without threads, holding the logins meanwhile."""
        key = sessions.hold()

        def held():
            try:
                work(*args, **options)
            finally:
                sessions.release(key)

        if background:
            threading.Thread(target=held, daemon=True).start()
        else:
            held()
    login = Login(pin_hash, sessions, RateLimiter(limit=5, window=60), reviewer_hash=reviewer_pin_hash)
    audit = AuditLog(service.store / "audit.jsonl")
    config_log = ConfigLog(service.store)  # every setting and watched .env change with old and new value (27-U.3)
    config_log.record_start()
    zone_poses = dict(zones)
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    send_log = Path(journal_log or report_dir / "send.log")
    app.config["sessions"] = sessions

    def error(exc):
        status = ERROR_STATUS.get(exc.code, 400)
        return jsonify({"error": exc.to_dict()}), status

    @app.errorhandler(RejectedInput)
    def handle_rejected(exc):
        return error(exc)

    def require_session(handler):
        def wrapper(*args, **kwargs):
            if enforce_lan and not lan_only(request.remote_addr or ""):
                return jsonify({"error": {"code": PIN_INVALID, "message": "Access is limited to the LAN."}}), 403
            token = request.cookies.get("vlm_session")
            if not sessions.valid(token):
                return jsonify({"error": {"code": PIN_INVALID, "message": "Log in with your PIN first."}}), 401
            role = sessions.role(token) or OPERATOR
            changes = request.method not in SAFE_METHODS
            audited = changes and (request.url_rule is None or request.url_rule.rule not in UNAUDITED_ROUTES)
            mission_id = kwargs.get("mission_id")

            def record(*, status, reason=None):
                if audited:
                    audit.record(
                        role=role, client=request.remote_addr or "", session=who(token), method=request.method,
                        route=request.url_rule.rule if request.url_rule else request.path, mission_id=mission_id,
                        status=status, reason=reason,
                    )

            if changes and role != OPERATOR:  # a reviewer reads; it never commands the robot or a mission
                record(status=403, reason=ROLE_FORBIDDEN)
                message = "A reviewer session can only read. Log in with the operator PIN to change anything."
                return jsonify({"error": {"code": ROLE_FORBIDDEN, "message": message}}), 403
            route = request.url_rule.rule if request.url_rule else request.path
            # Only changing requests are traced: the page polls many read routes every second.
            span = service.tracer.start("gateway.request", mission_id, route=route, method=request.method).enter() \
                if audited else None
            try:
                response = app.make_response(handler(*args, **kwargs))
            except RejectedInput as exc:
                if span is not None:
                    span.set(status=ERROR_STATUS.get(exc.code, 400))
                    span.fail(exc.code)
                    span.end()
                record(status=ERROR_STATUS.get(exc.code, 400), reason=exc.code)
                raise
            except Exception as exc:
                if span is not None:
                    span.fail(type(exc).__name__)
                    span.end()
                raise
            if span is not None:
                span.set(status=response.status_code)
                if response.status_code >= 400:
                    span.fail(response.status_code)
                span.end()
            record(status=response.status_code)
            if sessions.held:  # the browser must not drop the cookie while the server keeps the session
                response.headers["Set-Cookie"] = session_cookie(request.cookies["vlm_session"], cookie_age)
            return response

        wrapper.__name__ = handler.__name__
        return wrapper

    @app.get("/")
    def index():
        return send_from_directory(web_root / "templates", "mission.html")

    if robot_photos is not None:  # read-only photo and mission search (plan 21-D)
        def can_unblur():  # only the operator may ask for the original photo (plan 27-P.2)
            return sessions.role(request.cookies.get("vlm_session")) == OPERATOR

        photo_pages.register(app, require_session=require_session, store=service.store, robot_photos=robot_photos,
                             web_root=web_root, can_unblur=can_unblur)

    if navigator_url:  # the navigator through the PIN session (plan 24-N.1); port 8000 stays on localhost
        navigator_proxy.register(app, require_session=require_session, service=service, url=navigator_url)

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(web_root / "static", name)

    @app.post("/api/login")
    def api_login():
        if enforce_lan and not lan_only(request.remote_addr or ""):
            return jsonify({"error": {"code": PIN_INVALID, "message": "Access is limited to the LAN."}}), 403
        pin = (request.get_json(silent=True) or {}).get("pin", "")
        token = login.attempt(request.remote_addr or "unknown", str(pin))
        response = jsonify({"ok": True})
        response.headers["Set-Cookie"] = session_cookie(token, cookie_age)
        return response

    @app.post("/api/logout")
    def api_logout():
        sessions.revoke(request.cookies.get("vlm_session"))
        response = jsonify({"ok": True})
        response.headers["Set-Cookie"] = session_cookie("", 0)
        return response

    def status_body(role):
        report = service.start_position()
        trusted = report is None or bool(report.get("trusted"))
        localization = service.localization()  # 30-L: the robot does not move while AMCL and the odometry disagree
        healthy = localization is None or bool(localization.get("healthy"))
        if not trusted:
            reason = str(report.get("reason", ""))
        elif not healthy:
            reason = str(localization.get("fault", ""))
        else:
            reason = ""
        return {
            "ok": True,
            "active_mission": service.active,
            "missions": [m.id for m in service.missions.values()][-20:],
            "agent": agent_executor is not None,
            "mode": mode,
            "role": role,
            "robot": {"ready": trusted and healthy, "reason": reason},
            "localization": localization,
            "camera_check": service.camera_check(),  # 34-C: the start check of the camera (None for a mock run)
        }

    @app.get("/api/status")
    @require_session
    def api_status():
        return jsonify(status_body(sessions.role(request.cookies.get("vlm_session"))))

    @app.get("/api/missions/<mission_id>/audit")
    @require_session
    def api_audit(mission_id):
        """Who changed this mission and when: role, client, session hash, route and result (never a request body)."""
        service.get(mission_id)
        return jsonify({"mission_id": mission_id, "entries": audit.read(mission_id)})

    @app.get("/api/missions/<mission_id>/trace")
    @require_session
    def api_trace(mission_id):
        """The spans of this mission in the order they ended; no prompt text or secret is ever in one."""
        service.get(mission_id)
        return jsonify({"mission_id": mission_id, "spans": service.tracer.read(mission_id)})

    # Manual takeover with a deadman (plan task 32-D, docs/manual_drive_design.md). The robot side keeps the deadman:
    # it zeroes the velocity when heartbeats stop. Only the operator role gets past require_session on a POST.
    def manual_robot():
        if agent_executor is None or not hasattr(agent_executor, "manual_start"):
            raise RejectedInput(MISSION_STATE_INVALID, "Manual drive needs the robot to be connected.")
        return agent_executor

    def manual_call(work):
        try:
            return work()
        except OSError as exc:  # the bridge was not reached, or refused (for example: still moving)
            status = 409 if "HTTP 409" in str(exc) else 502
            return jsonify({"error": {"code": MISSION_STATE_INVALID, "message": str(exc)}}), status

    @app.get("/api/manual")
    @require_session
    def api_manual_state():
        return manual_call(lambda: jsonify(manual_robot().manual_state()))

    @app.post("/api/manual/start")
    @require_session
    def api_manual_start():
        """Take over: pause a running mission, stop the robot, and allow heartbeat-driven manual drive."""
        robot = manual_robot()
        mission = service.get(service.active) if service.active else None
        if mission is not None and mission.state is State.RUNNING:
            service.stop(mission.id)
        try:
            robot.request_stop()  # cancels any goal in flight and tells a running agent loop to end
        except OSError:
            pass  # the takeover below reports an unreachable robot
        if service.executing:
            raise RejectedInput(MISSION_STATE_INVALID, "The agent is still stopping; try again in a moment.")
        state = manual_call(robot.manual_start)
        if not isinstance(state, dict):
            return state
        service.journal.record(
            mission.id if mission is not None else "-", "operator", "accepted", detail={"kind": "manual_takeover_start"}
        )
        return jsonify(state)

    @app.post("/api/manual/drive")
    @require_session
    def api_manual_drive():
        """A heartbeat: the wanted speeds as shares of the caps (-1 to 1). Not audited (it comes 5 times a second)."""
        body = request.get_json(silent=True) or {}
        linear, angular = body.get("linear"), body.get("angular")
        for value in (linear, angular):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not -1 <= value <= 1:
                raise RejectedInput(TOOL_ARG_INVALID, "linear and angular must be numbers from -1 to 1.")
        reply = manual_call(lambda: manual_robot().manual_drive(float(linear), float(angular)))
        return jsonify({"ok": True}) if reply is None else reply

    @app.post("/api/manual/end")
    @require_session
    def api_manual_end():
        """Give control back. The mission stays paused; the operator resumes it."""
        was = manual_call(manual_robot().manual_end)
        if isinstance(was, tuple):
            return was
        service.journal.record(
            service.active or "-", "operator", "accepted", detail={"kind": "manual_takeover_end", "was_active": was}
        )
        return jsonify({"ended": True, "was_active": was})

    def position_body():
        report = service.start_position()
        return {"supported": False, "trusted": True} if report is None else {"supported": True, **report}

    @app.get("/api/position")
    @require_session
    def api_position():
        """Whether the robot's assumed start position is trusted. `supported` is False without that check."""
        return jsonify(position_body())

    stream_slots = app.config["stream_slots"] = event_stream.Slots()  # how many are open: the tests wait for zero

    @app.get("/api/stream")
    @require_session
    def api_stream():
        """Server-sent events (plan 38-L): the events of one mission, and the status and position when they change.

        `mission` is optional. A reconnecting browser sends Last-Event-ID, which wins over `since`."""
        mission = service.get(request.args["mission"]) if request.args.get("mission") else None
        header = request.headers.get("Last-Event-ID", "")
        since = int(header) if header.isdigit() else int(request.args.get("since", 0))
        if not stream_slots.take():
            message = "Too many live streams are open. The page falls back to asking every second."
            return jsonify({"error": {"code": STREAM_LIMIT, "message": message}}), 429
        token = request.cookies.get("vlm_session")
        role = sessions.role(token)
        feed = event_stream.Feed(
            mission.log if mission else None, since,
            state=lambda: {"status": status_body(role), "position": position_body()},
            alive=lambda: sessions.valid(token), slots=stream_slots,
        )
        return Response(feed, mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/position/confirm")
    @require_session
    def api_position_confirm():
        body = request.get_json(silent=True) or {}
        return jsonify({"supported": True, **service.confirm_start_position(body.get("confirmed"))})

    @app.post("/api/missions")
    @require_session
    def api_create():
        body = request.get_json(silent=True) or {}
        mission = service.create(body.get("text", ""), body.get("language", "en"))
        return jsonify(_summary(mission)), 201

    @app.post("/api/agent/missions")
    @require_session
    def api_agent_create():
        """Create an agent mission from the instruction; the model proposes the goal, the operator approves it."""
        if agent_executor is None:
            return jsonify({"error": {"code": MISSION_STATE_INVALID, "message": "The agent is not connected."}}), 503
        body = request.get_json(silent=True) or {}
        allowed = None
        envelope = None
        if hasattr(agent_executor, "envelope"):
            try:
                envelope = agent_executor.envelope()  # asked first: without it no mission is created
            except (OSError, ValueError):
                message = "The agent cannot give its operating envelope."
                return jsonify({"error": {"code": MISSION_STATE_INVALID, "message": message}}), 503
            allowed = None if envelope is None else envelope.zones
        approve_actions = body.get("approve_actions", APPROVE_ACTIONS_UNASKED)
        mission = service.create(
            body.get("text", ""), body.get("language", "en"), approve_actions=approve_actions,
            sighting_policy=body.get("sighting_policy", "flag"),
        )
        service.plan_agent(mission.id, list(zone_poses), allowed=allowed)
        if envelope is not None:  # the goal card shows what the agent may do before the operator approves it
            mission.goal_limits = {
                "max_steps": envelope.max_steps,
                "max_minutes": round(envelope.max_seconds / 60.0, ndigits=1),
                "search_minutes": round(envelope.search_seconds / 60.0, ndigits=1),
                "zones": list(envelope.zones),
            }
        return jsonify(_summary(mission, service)), 201

    @app.post("/api/missions/<mission_id>/agent/run")
    @require_session
    def api_agent_run(mission_id):
        if agent_executor is None:
            return jsonify({"error": {"code": MISSION_STATE_INVALID, "message": "The agent is not connected."}}), 503
        mission = service.get(mission_id)
        if mission.state.value != "running":
            raise RejectedInput(MISSION_STATE_INVALID, "Approve the goal before running the agent.")
        service.check_start_position(mission_id)  # before any motion
        service.check_model_device(mission_id, agent_executor)
        service.claim_agent_run(mission_id)
        start_run(service.run_agent, mission_id, agent_executor, report_dir, claimed=True)
        return jsonify(_summary(mission, service)), 202

    @app.get("/api/missions/<mission_id>")
    @require_session
    def api_get(mission_id):
        return jsonify(_summary(service.get(mission_id), service))

    @app.post("/api/missions/<mission_id>/cancel")
    @require_session
    def api_cancel(mission_id):
        return jsonify(_summary(service.cancel(mission_id), service))

    @app.post("/api/missions/<mission_id>/plan")
    @require_session
    def api_plan(mission_id):
        mission = service.plan(mission_id, list(zone_poses), zone_poses)
        return jsonify(_summary(mission))

    @app.post("/api/missions/<mission_id>/approve")
    @require_session
    def api_approve(mission_id):
        return jsonify(_summary(service.approve(mission_id), service))

    @app.post("/api/missions/<mission_id>/run")
    @require_session
    def api_run(mission_id):
        mission = service.get(mission_id)
        if mission.state.value != "running":
            raise RejectedInput(MISSION_STATE_INVALID, "Approve the route before running it.")
        service.check_start_position(mission_id)  # before any motion
        start_run(_run_safely, service, mission_id, report_dir)
        return jsonify(_summary(mission)), 202

    @app.post("/api/missions/<mission_id>/stop")
    @require_session
    def api_stop(mission_id):
        agent_stop = moving = None
        try:
            mission = service.stop(mission_id)
        finally:
            # The agent is stopped even when the mission record refuses the stop, and at once, while a navigation
            # goal runs. An unreachable bridge is reported.
            if agent_executor is not None:
                try:
                    moving = agent_executor.request_stop()
                    agent_stop = "sent"
                except OSError:
                    agent_stop = "unreachable"
        if isinstance(moving, bool):
            text = "Stop cancelled a motion." if moving else "Stop reached the robot while it was not driving."
            mission.log.append("agent.decision", {"text": text, "kind": "stop_sent", "motion": moving})
        summary = _summary(mission, service)
        if agent_stop is not None:
            summary["agent_stop"] = agent_stop
        return jsonify(summary)

    @app.post("/api/missions/<mission_id>/actions/<request_id>")
    @require_session
    def api_action(mission_id, request_id):
        """The operator's answer to the action that waits (per-action approval)."""
        body = request.get_json(silent=True) or {}
        mission = service.answer_action(mission_id, request_id, body.get("decision"))
        return jsonify(_summary(mission, service))

    @app.post("/api/missions/<mission_id>/resume")
    @require_session
    def api_resume(mission_id):
        body = request.get_json(silent=True) or {}
        mission = service.resume(mission_id, body.get("confirmed"))
        if mission.goal is None:  # a route: its stop loop ended at the pause, so resuming starts it again
            start_run(_run_safely, service, mission_id, report_dir)
        return jsonify(_summary(mission, service))

    corrections_limit = navigator_proxy.InstructionLimit()

    @app.post("/api/missions/<mission_id>/correction")
    @require_session
    def api_correction(mission_id):
        """The operator's words for a running or paused mission, as one proposal. It does not move the robot."""
        corrections_limit.take(request.remote_addr or "")
        body = request.get_json(silent=True) or {}
        proposal = service.propose_correction(mission_id, body.get("text"), list(zone_poses))
        return jsonify({"proposal": proposal.to_dict(), "mission": _summary(service.get(mission_id), service)}), 201

    @app.post("/api/missions/<mission_id>/correction/<proposal_id>/<answer>")
    @require_session
    def api_correction_answer(mission_id, proposal_id, answer):
        """Approve or deny the waiting proposal. Approving moves nothing: it runs at the mission's next safe point."""
        if answer not in ("approve", "deny"):
            raise RejectedInput(TOOL_ARG_INVALID, "Answer approve or deny.")
        if answer == "approve":
            corrections_limit.take(request.remote_addr or "")
        service.answer_correction(mission_id, proposal_id, answer == "approve")
        return jsonify(_summary(service.get(mission_id), service))

    @app.post("/api/missions/<mission_id>/report")
    @require_session
    def api_report(mission_id):
        out = service.report(mission_id, report_dir)
        return jsonify({"ok": True, "pdf": out.name, "mission": _summary(service.get(mission_id))})

    def _built_report(mission_id):
        mission = service.get(mission_id)
        if not mission.report_path or not Path(mission.report_path).is_file():
            raise RejectedInput(MISSION_STATE_INVALID, "Build the report before previewing it.")
        return mission, Path(mission.report_path)

    @app.get("/api/missions/<mission_id>/report/preview")
    @require_session
    def api_report_preview(mission_id):
        """What a send would do: the recipient, the sender, and the exact file with its hash."""
        mission, path = _built_report(mission_id)
        current = settings.load()
        return jsonify({
            "recipient": current["report_recipient"],
            "sender": sender or current["sender_address"],
            "pdf": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "stops": len([s for s in mission.stops if s.findings is not None]),
            "mission_text": mission.text,
        })

    @app.get("/api/missions/<mission_id>/report.pdf")
    @require_session
    def api_report_pdf(mission_id):
        _, path = _built_report(mission_id)
        return send_file(path, mimetype="application/pdf", download_name=path.name)

    @app.post("/api/missions/<mission_id>/send")
    @require_session
    def api_send(mission_id):
        body = request.get_json(silent=True) or {}
        recipient = body.get("recipient") or settings.load()["report_recipient"]
        if body.get("confirmed") is not True:
            raise RejectedInput(SEND_NOT_CONFIRMED, "Confirm the recipient before sending.")
        ok = service.send(
            mission_id,
            recipient,
            True,
            sender or settings.load()["sender_address"],
            gmail_app_password(),
            send_log,
            smtp_factory=smtp_factory or _smtp(),
        )
        return jsonify({"ok": ok})

    @app.get("/api/missions/<mission_id>/events")
    @require_session
    def api_events(mission_id):
        since = int(request.args.get("since", 0))
        mission = service.get(mission_id)
        lines = (json.dumps(e.to_dict()) + "\n" for e in mission.log.since(since))
        return Response(lines, mimetype="application/x-ndjson")

    @app.get("/api/missions/<mission_id>/rejections")
    @require_session
    def api_rejections(mission_id):
        """Rejected inputs of a mission, counted by reason code, with the source and time of each."""
        service.get(mission_id)
        rejected = [e for e in service.journal.read(mission_id) if e.get("decision") == "rejected"]
        counts = Counter(entry["reason"] for entry in rejected)
        rows = [{"ts": e["ts"], "source": e["source"], "reason": e["reason"]} for e in rejected]
        return jsonify({"counts": dict(counts), "rejections": rows})

    @app.get("/api/missions/<mission_id>/debug")
    @require_session
    def api_debug_bundle(mission_id):
        """Zip with the mission, its event log, its journal, and each photo's current SHA-256."""
        mission = service.get(mission_id)
        payload = build_bundle(
            mission=mission,
            summary=_summary(mission),
            events=mission.log.since(0),
            journal=service.journal.read(mission_id),
        )
        return Response(
            payload,
            mimetype="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{mission_id}-debug.zip"'},
        )

    replay_id = re.compile(r"[A-Za-z0-9_-]{1,64}")
    replay_listed = 30

    @app.get("/api/replay")
    @require_session
    def api_replay_list():
        """The stored missions that have an event list, newest first (read only)."""
        folder = service.store / "events"
        files = sorted(folder.glob("*.ndjson"), key=lambda path: path.stat().st_mtime, reverse=True)
        rows = []
        for path in files[:replay_listed]:
            row = {"id": path.stem, "text": "", "status": "", "created_at": None, "mode": None}
            try:
                record = json.loads((service.store / "records" / f"{path.stem}.json").read_text(encoding="utf-8"))
                row.update({key: record.get(key) for key in ("text", "status", "created_at", "mode")})
            except (OSError, ValueError):
                pass  # an event list without its record is still replayable
            row["events"] = sum(1 for _ in path.open(encoding="utf-8"))
            rows.append(row)
        return jsonify({"missions": rows})

    @app.get("/api/replay/<mission_id>/events")
    @require_session
    def api_replay_events(mission_id):
        """The event list exactly as it was written when the mission was saved (a mission still running is not here)."""
        path = service.store / "events" / f"{mission_id}.ndjson"
        if not replay_id.fullmatch(mission_id) or not path.is_file():
            return jsonify({"error": {"code": "NOT_FOUND", "message": "No stored events for that mission."}}), 404
        return Response(path.read_text(encoding="utf-8"), mimetype="application/x-ndjson")

    @app.get("/api/journal/<mission_id>")
    @require_session
    def api_journal(mission_id):
        return jsonify({"entries": service.journal.read(mission_id)})

    @app.post("/api/voice/speak")
    @require_session
    def api_speak():
        """Text to speech for the page: returns WAV audio from the speech service. Nothing is stored here."""
        if voice_url is None:
            return jsonify({"error": {"code": "VOICE_NOT_CONNECTED", "message": "Voice output is not connected."}}), 503
        body = request.get_json(silent=True) or {}
        text, language = body.get("text"), body.get("language", "en")
        if not isinstance(text, str) or not text.strip() or len(text) > 1000:
            return (
                jsonify({"error": {"code": "TOOL_ARG_INVALID", "message": "Text must be 1 to 1000 characters."}}),
                400,
            )
        if language not in ("en", "es"):
            return jsonify({"error": {"code": "TOOL_ARG_INVALID", "message": "Language must be en or es."}}), 400
        upstream = urllib.request.Request(
            f"{voice_url.rstrip('/')}/speak",
            data=json.dumps({"text": text, "language": language}).encode(),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(upstream, timeout=120) as response:
                return Response(response.read(), mimetype="audio/wav")
        except urllib.error.HTTPError as error:
            return (
                jsonify({"error": {"code": "VOICE_FAILED", "message": f"Speech service refused ({error.code})."}}),
                502,
            )
        except OSError:
            return (
                jsonify({"error": {"code": "VOICE_NOT_CONNECTED", "message": "Speech service is not reachable."}}),
                503,
            )

    @app.post("/api/voice/transcribe")
    @require_session
    def api_voice():
        """Speech to text for the mission box. The audio is sent to the audio service and not stored here."""
        if voice_url is None:
            return jsonify({"error": {"code": "VOICE_NOT_CONNECTED", "message": "Voice input is not connected."}}), 503
        content_type = request.headers.get("Content-Type", "")
        if not content_type.startswith("audio/"):
            return jsonify({"error": {"code": "AUDIO_TYPE", "message": "Send audio/* content."}}), 415
        audio = request.get_data(cache=False)
        if not audio or len(audio) > MAX_VOICE_BYTES:
            return jsonify({"error": {"code": "AUDIO_SIZE", "message": "Recording is empty or longer than 5 MB."}}), 413
        languages = [lang for lang in request.args.get("languages", "en,es").split(",") if lang in ("en", "es")]
        url = f"{voice_url.rstrip('/')}/transcribe?languages={','.join(languages or ['en'])}"
        upstream = urllib.request.Request(url, data=audio, method="POST", headers={"Content-Type": content_type})
        try:
            with urllib.request.urlopen(upstream, timeout=120) as response:
                return jsonify(json.loads(response.read()))
        except urllib.error.HTTPError as error:
            return (
                jsonify(
                    {"error": {"code": "VOICE_FAILED", "message": f"Speech service refused the audio ({error.code})."}}
                ),
                502,
            )
        except OSError:
            return (
                jsonify({"error": {"code": "VOICE_NOT_CONNECTED", "message": "Speech service is not reachable."}}),
                503,
            )

    @app.get("/api/settings")
    @require_session
    def api_settings_get():
        return jsonify(settings.load())

    @app.put("/api/settings")
    @require_session
    def api_settings_put():
        values = request.get_json(silent=True) or {}
        before = settings.load()
        saved = settings.save(**values)
        token = request.cookies.get("vlm_session")
        for key in sorted(values):
            config_log.record(source="settings", key=key, old=before.get(key), new=saved.get(key),
                              role=sessions.role(token), session=who(token))
        return jsonify(saved)

    @app.get("/api/config/changes")
    @require_session
    def api_config_changes():
        """Every logged configuration change, oldest first; secrets only ever as [secret]."""
        return jsonify({"changes": config_log.read()})

    return app


def _correction(mission, service):
    if service is not None:
        return service.correction_view(mission)
    return None if mission.correction is None else mission.correction.to_dict()


def _summary(mission, service=None):
    from vlm_nav.agent_goal import describe_end_action

    goal = mission.goal
    summary = {
        "id": mission.id,
        "state": mission.state.value,
        "text": mission.text,
        "kind": "route" if goal is None else "agent",
        "route": mission.route_summary,
        "stops": [
            {
                "id": s.id,
                "reason": s.reason,
                "x": s.x,
                "y": s.y,
                "status": s.status,
                "findings": s.findings or [],
                "photo": bool(s.photo),
                "time": s.time,
            }
            for s in mission.stops
        ],
        "labels": mission.labels,
        "executing": service is not None and mission.id in service.executing,
        "last_seq": len(mission.log),
        "correction": _correction(mission, service),
    }
    if goal is not None:
        summary["targets"] = [t.name for t in goal.targets]
        summary["end_actions"] = [describe_end_action(e) for e in goal.end_actions]
        summary["goal_limits"] = mission.goal_limits
        summary["goal_notes"] = list(goal.notes)  # what the goal reading repaired or left out (plan 36-C.1)
        summary["landmarks"] = mission.landmarks
        summary["approve_actions"] = mission.approve_actions
        summary["sighting_policy"] = mission.sighting_policy
        waiting = None if service is None else service.pending_action(mission.id)
        summary["pending_action"] = None
        if waiting is not None:
            left = max(NO_TIME_LEFT, round(waiting.expires - time.time()))
            summary["pending_action"] = {
                "id": waiting.id, "text": waiting.text, "seconds_left": left,
                "kind": "sighting" if waiting.sighting else "action",
            }
    return summary


def _run_safely(service, mission_id, report_dir):
    try:
        mission = service.run(mission_id)
        if mission.state.value == "reporting":
            service.report(mission_id, report_dir)
    except RejectedInput:
        pass


def _smtp():
    import smtplib

    return smtplib.SMTP
