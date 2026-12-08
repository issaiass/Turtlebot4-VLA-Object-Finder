"""Read-only photo and mission search for the gateway web page (plan task 21-D.1; no ROS imports).

Every route needs the PIN session, none changes anything, and none sends a command to the robot. Image similarity
is not offered here: it needs the `search` container, which has no network. Text, label and mission search are
the same code as `python3 -m vlm_nav.photosearch` and `missionsearch`.
"""

import datetime
import re
from pathlib import Path

from flask import Response, abort, jsonify, redirect, request, send_file

from vlm_nav import missionsearch, photosearch, privacy

MIN_SHOWN = 1
MAX_SHOWN = 50
_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.png$")
_MISSION = re.compile(r"^[A-Za-z0-9_-]+$")


def register(app, require_session, store, robot_photos, web_root, can_unblur=lambda: False):
    """Add the `/photos` page and the `/api/photos/...` routes to the gateway app."""
    store = Path(store)
    folders = {"robot": Path(robot_photos), "store": store / "photos"}

    def url_of(path):
        """The URL of a photo file, or None for a file outside the two photo folders."""
        path = Path(path)
        for root, folder in folders.items():
            if path.parent == folder and _NAME.match(path.name):
                return f"/api/photos/file/{root}/{path.name}"
        return None

    def public(data):
        """The same data without server paths: a photo becomes a URL and a report becomes a URL."""
        if isinstance(data, list):
            return [public(item) for item in data]
        if not isinstance(data, dict):
            return data
        shown = {key: public(value) for key, value in data.items() if key not in ("photo", "report")}
        if "photo" in data:
            shown["photo_url"] = url_of(data["photo"]) if data["photo"] else None
        if "report" in data:
            mission = data.get("mission_id") or data.get("id")
            shown["report_url"] = f"/api/photos/report/{mission}" if data["report"] and mission else None
        return shown

    def day(name):
        text = text_arg(name)
        return None if text is None else datetime.date.fromisoformat(text).isoformat()

    def count():
        try:
            return min(max(int(request.args.get("k", photosearch.TOP)), MIN_SHOWN), MAX_SHOWN)
        except ValueError:
            return photosearch.TOP

    def text_arg(name):
        return (request.args.get(name) or "").strip()[:200] or None

    @app.get("/photos")
    def photos_page():
        """The photos page is a tab of the operator page (plan section 24); the old address goes there."""
        return redirect("/#photos")

    @app.get("/api/photos/search")
    @require_session
    def api_photo_search():
        """Photos by words (`q`) or by one exact label (`label`), confirmed first."""
        photos, skipped = photosearch.collect(store, robot_photos=folders["robot"])
        label, query = text_arg("label"), text_arg("q")
        if label:
            answer = photosearch.search_label(photos, label=label, k=count())
        elif query:
            answer = photosearch.search_text(photos, query=query, k=count())
        else:
            return jsonify({"error": {"code": "EMPTY_QUERY", "message": "Type words or a label."}}), 400
        return jsonify(public(dict(answer, skipped=skipped, searched=len(photos))))

    @app.get("/api/photos/missions")
    @require_session
    def api_photo_missions():
        try:
            answer = missionsearch.list_missions(
                store, mission=text_arg("mission"), since=day("since"), until=day("until"),
                label=text_arg("label"), verdict=text_arg("verdict"), k=count())
        except ValueError as problem:
            return jsonify({"error": {"code": "BAD_FILTER", "message": str(problem)}}), 400
        return jsonify(public(answer))

    @app.get("/api/photos/missions/<mission_id>")
    @require_session
    def api_photo_mission(mission_id):
        try:
            return jsonify(public(missionsearch.open_mission(store, wanted=mission_id)))
        except ValueError as problem:
            return jsonify({"error": {"code": "NO_MISSION", "message": str(problem)}}), 404

    @app.get("/api/photos/file/<root>/<name>")
    @require_session
    def api_photo_file(root, name):
        folder = folders.get(root)
        path = None if folder is None or not _NAME.match(name) else folder / name
        if path is None or not path.is_file():
            abort(404)
        if privacy.enabled() and not (request.args.get("faces") == "show" and can_unblur()):
            data, _ = privacy.blurred_png(path)
            if data is None:
                abort(404)  # an unreadable image is not sent unblurred
            return Response(data, mimetype="image/png", headers={"Cache-Control": "private, max-age=3600"})
        return send_file(path, mimetype="image/png", max_age=3600)

    @app.get("/api/photos/report/<mission_id>")
    @require_session
    def api_photo_report(mission_id):
        path = photosearch.report_path(store, mission_id) if _MISSION.match(mission_id) else None
        if path is None:
            abort(404)
        return send_file(path, mimetype="application/pdf", max_age=0)

