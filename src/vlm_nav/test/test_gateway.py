import hashlib
import json

import pytest

from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
PIN = "482913"
WEB = __import__("pathlib").Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


@pytest.fixture
def client(tmp_path):
    executor = MockExecutor([z for z, _ in ZONES], scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "photos")
    service = MissionService(tmp_path, executor)
    app = create_app(
        service,
        Settings(tmp_path / "settings.json"),
        hash_pin(PIN),
        ZONES,
        report_dir=tmp_path / "reports",
        web_root=WEB,
        enforce_lan=True,
        background=False,
    )
    app.config["service"] = service
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    return client


def login(client, pin=PIN):
    return client.post("/api/login", json={"pin": pin})


def test_mission_page_is_served_without_login(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Mission assistant" in response.data
    assert client.get("/static/mission.js").status_code == 200


def test_api_requires_a_session(client):
    assert client.get("/api/status").status_code == 401


def test_wrong_pin_then_throttle(client):
    for _ in range(5):
        assert login(client, "000000").status_code == 401
    response = login(client)
    assert response.status_code == 429
    assert response.get_json()["error"]["code"] == "PIN_RATE_LIMITED"


def test_public_address_is_refused(client):
    client.environ_base["REMOTE_ADDR"] = "8.8.8.8"
    assert login(client).status_code == 403


def test_session_cookie_is_set_on_login(client):
    response = login(client)
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Secure" in cookie


def test_full_mission_over_http(client, tmp_path):
    assert login(client).status_code == 200
    created = client.post("/api/missions", json={"text": "check aisle A and the dock"})
    assert created.status_code == 201
    mission_id = created.get_json()["id"]
    planned = client.post(f"/api/missions/{mission_id}/plan").get_json()
    assert planned["state"] == "approving" and len(planned["stops"]) == 2
    assert client.post(f"/api/missions/{mission_id}/approve").get_json()["state"] == "running"
    assert client.post(f"/api/missions/{mission_id}/run").status_code == 202
    assert client.get(f"/api/missions/{mission_id}").get_json()["state"] == "done"
    lines = client.get(f"/api/missions/{mission_id}/events?since=0").get_data(as_text=True).splitlines()
    events = [json.loads(line) for line in lines]
    assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)
    assert any(e["type"] == "tool.result" and e["payload"].get("tool") == "report" for e in events)
    resumed = client.get(f'/api/missions/{mission_id}/events?since={events[-1]["seq"]}').get_data(as_text=True)
    assert resumed == ""


def test_rejected_transition_returns_reason_code(client):
    login(client)
    mission_id = client.post("/api/missions", json={"text": "x"}).get_json()["id"]
    response = client.post(f"/api/missions/{mission_id}/approve")
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "MISSION_STATE_INVALID"


def test_send_requires_confirmation_and_recipient(client):
    login(client)
    mission_id = client.post("/api/missions", json={"text": "x"}).get_json()["id"]
    response = client.post(f"/api/missions/{mission_id}/send", json={"recipient": "a@b.co"})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "SEND_NOT_CONFIRMED"


def test_report_preview_shows_recipient_file_and_hash(client):
    login(client)
    client.put("/api/settings", json={"report_recipient": "client@example.com"})
    mission_id = client.post("/api/missions", json={"text": "check aisle A and the dock"}).get_json()["id"]
    early = client.get(f"/api/missions/{mission_id}/report/preview")
    assert early.status_code == 409 and early.get_json()["error"]["code"] == "MISSION_STATE_INVALID"
    client.post(f"/api/missions/{mission_id}/plan")
    client.post(f"/api/missions/{mission_id}/approve")
    client.post(f"/api/missions/{mission_id}/run")
    preview = client.get(f"/api/missions/{mission_id}/report/preview").get_json()
    pdf = client.get(f"/api/missions/{mission_id}/report.pdf")
    assert preview["recipient"] == "client@example.com" and preview["pdf"] == f"{mission_id}.pdf"
    assert pdf.mimetype == "application/pdf" and pdf.data.startswith(b"%PDF")
    assert preview["bytes"] == len(pdf.data)
    assert preview["sha256"] == hashlib.sha256(pdf.data).hexdigest()


def test_report_preview_needs_a_session(client):
    assert client.get("/api/missions/x/report/preview").status_code == 401
    assert client.get("/api/missions/x/report.pdf").status_code == 401


def running_mission(client):
    login(client)
    mission_id = client.post("/api/missions", json={"text": "check aisle A and the dock"}).get_json()["id"]
    client.post(f"/api/missions/{mission_id}/plan")
    client.post(f"/api/missions/{mission_id}/approve")  # running, not yet run: the robot has not been sent anywhere
    return mission_id


def test_a_correction_is_only_a_proposal_and_nothing_moves(client):
    mission_id = running_mission(client)
    moved = []
    service = client.application.config["service"]
    service.executor.navigate = lambda stop: moved.append(stop.id) or True
    service.executor.go_home = lambda: moved.append("home")
    reply = client.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"})
    assert reply.status_code == 201
    body = reply.get_json()
    assert (body["proposal"]["action"], body["proposal"]["args"]) == ("skip_stop", {"stop_id": 2})
    assert body["mission"]["correction"]["id"] == body["proposal"]["id"] and body["mission"]["state"] == "running"
    assert moved == [] and [s["status"] for s in body["mission"]["stops"]] == ["pending", "pending"]
    kinds = [json.loads(line)["type"] for line in
             client.get(f"/api/missions/{mission_id}/events?since=0").get_data(as_text=True).splitlines()]
    assert "correction.proposed" in kinds


def test_a_new_correction_replaces_the_one_that_waits(client):
    mission_id = running_mission(client)
    first = client.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 1"}).get_json()
    second = client.post(f"/api/missions/{mission_id}/correction", json={"text": "go to the dock"}).get_json()
    assert second["mission"]["correction"]["id"] == second["proposal"]["id"] != first["proposal"]["id"]
    assert second["proposal"]["action"] == "goto_zone"


def test_a_correction_needs_a_running_or_paused_mission(client):
    login(client)
    idle = client.post("/api/missions", json={"text": "x"}).get_json()["id"]
    refused = client.post(f"/api/missions/{idle}/correction", json={"text": "go home"})
    assert refused.status_code == 409 and refused.get_json()["error"]["code"] == "MISSION_STATE_INVALID"
    mission_id = running_mission(client)
    client.post(f"/api/missions/{mission_id}/stop")  # paused: still takes a correction
    assert client.post(f"/api/missions/{mission_id}/correction", json={"text": "go home"}).status_code == 201


def test_refused_corrections_carry_a_reason_code_and_reach_the_journal(client):
    mission_id = running_mission(client)
    for text, code in (("pick up the box", "TASK_UNSUPPORTED"), ("go to the moon", "TOOL_ARG_OUT_OF_BOUNDS"),
                       ("", "TOOL_ARG_INVALID"), ("x" * 300, "TOOL_ARG_OUT_OF_BOUNDS")):
        reply = client.post(f"/api/missions/{mission_id}/correction", json={"text": text})
        assert reply.status_code == 400 and reply.get_json()["error"]["code"] == code, text
    assert client.get(f"/api/missions/{mission_id}").get_json()["correction"] is None
    journal = client.get(f"/api/journal/{mission_id}").get_json()["entries"]
    corrections = [e for e in journal if (e["detail"] or {}).get("kind") == "correction"]
    assert [e["reason"] for e in corrections] == ["TASK_UNSUPPORTED", "TOOL_ARG_OUT_OF_BOUNDS", "TOOL_ARG_INVALID",
                                                  "TOOL_ARG_OUT_OF_BOUNDS"]
    assert all(e["source"] == "operator" and e["decision"] == "rejected" for e in corrections)
    assert "pick up the box" not in json.dumps(journal)  # the journal keeps a hash of the words, not the words


def test_an_accepted_correction_is_journaled(client):
    mission_id = running_mission(client)
    client.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"})
    entry = [e for e in client.get(f"/api/journal/{mission_id}").get_json()["entries"]
             if (e["detail"] or {}).get("kind") == "correction"][0]
    assert (entry["decision"], entry["detail"]["action"], entry["detail"]["args"]) == ("accepted", "skip_stop",
                                                                                      {"stop_id": 2})


def test_corrections_need_a_session_and_are_rate_limited(client):
    assert client.post("/api/missions/x/correction", json={"text": "go home"}).status_code == 401
    mission_id = running_mission(client)
    codes = [client.post(f"/api/missions/{mission_id}/correction", json={"text": "go home"}).status_code
             for _ in range(8)]
    assert codes[:6] == [201] * 6 and codes[6:] == [429, 429]


def test_settings_round_trip_and_reject_bad_address(client):
    login(client)
    assert client.put("/api/settings", json={"report_recipient": "client@example.com"}).status_code == 200
    assert client.get("/api/settings").get_json()["report_recipient"] == "client@example.com"
    bad = client.put("/api/settings", json={"report_recipient": "not-an-address"})
    assert bad.status_code == 400
    assert bad.get_json()["error"]["code"] == "SETTING_INVALID"


def test_voice_route_forwards_audio_and_refuses_bad_input(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from pathlib import Path

    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.mission_service import MissionService, MockExecutor
    from vlm_nav.settings import Settings

    received = {}

    class Speech(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            received["body"] = self.rfile.read(size)
            received["path"] = self.path
            payload = b'{"text":"find the red chair","language":"en","confidence":0.99}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Speech)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"

    def make(voice_url):
        service = MissionService(tmp_path, MockExecutor(["home dock"]))
        return create_app(
            service,
            Settings(tmp_path / f"s{voice_url is None}.json"),
            hash_pin("000111"),
            [("home dock", (-3.0, -1.0, 0.0))],
            report_dir=tmp_path / "r",
            web_root=web,
            enforce_lan=False,
            voice_url=voice_url,
        ).test_client()

    try:
        client = make(f"http://127.0.0.1:{server.server_port}")
        assert client.post("/api/voice/transcribe", data=b"x", content_type="audio/wav").status_code == 401
        client.post("/api/login", json={"pin": "000111"})
        ok = client.post(
            "/api/voice/transcribe?languages=en,es", data=b"RIFFfake", content_type="audio/webm;codecs=opus"
        )
        assert ok.status_code == 200 and ok.get_json()["text"] == "find the red chair"
        assert received["body"] == b"RIFFfake" and received["path"] == "/transcribe?languages=en,es"
        assert client.post("/api/voice/transcribe", data=b"x", content_type="text/plain").status_code == 415
        big = client.post("/api/voice/transcribe", data=b"0" * (5 * 1024 * 1024 + 1), content_type="audio/wav")
        assert big.status_code == 413
    finally:
        server.shutdown()
    offline = make(None)
    offline.post("/api/login", json={"pin": "000111"})
    assert offline.post("/api/voice/transcribe", data=b"x", content_type="audio/wav").status_code == 503


def test_settings_panel_saves_a_valid_recipient_and_refuses_a_bad_one(tmp_path):
    from pathlib import Path

    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.mission_service import MissionService, MockExecutor
    from vlm_nav.settings import Settings

    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
    client = create_app(
        MissionService(tmp_path, MockExecutor(["home dock"])),
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        [("home dock", (-3.0, -1.0, 0.0))],
        report_dir=tmp_path / "r",
        web_root=web,
        enforce_lan=False,
    ).test_client()
    assert b'id="settings-card"' in client.get("/").data
    client.post("/api/login", json={"pin": "000111"})
    ok = client.put(
        "/api/settings", json={"report_recipient": "reports@example.com", "sender_address": "bot@example.com"}
    )
    assert ok.status_code == 200 and ok.get_json()["report_recipient"] == "reports@example.com"
    assert client.get("/api/settings").get_json()["report_recipient"] == "reports@example.com"
    bad = client.put("/api/settings", json={"report_recipient": "not-an-address", "sender_address": "bot@example.com"})
    assert bad.status_code == 400
    assert client.get("/api/settings").get_json()["report_recipient"] == "reports@example.com"


def test_launcher_refuses_plain_http_on_a_lan_address(tmp_path):
    import importlib.util
    from pathlib import Path

    import pytest

    script = Path(__file__).resolve().parents[3] / "scripts" / "runtime" / "run_gateway.py"
    spec = importlib.util.spec_from_file_location("run_gateway", script)
    run_gateway = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_gateway)
    assert run_gateway.tls_context("127.0.0.1", "", "") is None  # loopback may stay plain
    with pytest.raises(SystemExit) as refused:
        run_gateway.tls_context("192.168.1.50", "", "")
    assert "Refusing plain HTTP" in str(refused.value)
    cert = tmp_path / "lan.pem"
    key = tmp_path / "lan-key.pem"
    cert.write_text("x")
    key.write_text("x")
    assert run_gateway.tls_context("192.168.1.50", str(cert), str(key)) == (str(cert), str(key))


def test_speak_route_returns_wav_and_refuses_bad_input(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from pathlib import Path

    from vlm_nav.auth import hash_pin
    from vlm_nav.gateway import create_app
    from vlm_nav.mission_service import MissionService, MockExecutor
    from vlm_nav.settings import Settings

    received = {}

    class Speech(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            received["body"] = json.loads(self.rfile.read(size))
            payload = b"RIFF....WAVEfake"
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Speech)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    web = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
    client = create_app(
        MissionService(tmp_path, MockExecutor(["home dock"])),
        Settings(tmp_path / "s.json"),
        hash_pin("000111"),
        [("home dock", (-3.0, -1.0, 0.0))],
        report_dir=tmp_path / "r",
        web_root=web,
        enforce_lan=False,
        voice_url=f"http://127.0.0.1:{server.server_port}",
    ).test_client()
    try:
        assert client.post("/api/voice/speak", json={"text": "hola", "language": "es"}).status_code == 401
        client.post("/api/login", json={"pin": "000111"})
        ok = client.post("/api/voice/speak", json={"text": "Busca la silla roja.", "language": "es"})
        assert ok.status_code == 200 and ok.mimetype == "audio/wav" and ok.data.startswith(b"RIFF")
        assert received["body"] == {"text": "Busca la silla roja.", "language": "es"}
        assert client.post("/api/voice/speak", json={"text": "", "language": "en"}).status_code == 400
        assert client.post("/api/voice/speak", json={"text": "hi", "language": "fr"}).status_code == 400
    finally:
        server.shutdown()


def test_status_tells_the_mode_and_whether_the_robot_is_ready(client):
    login(client)
    status = client.get("/api/status").get_json()
    assert status["mode"] == "mock"
    assert status["robot"] == {"ready": True, "reason": ""}


def test_a_localization_fault_is_on_the_status_and_the_robot_is_not_ready(client):
    """30-L: the status bar shows the flag, and the robot is not ready while AMCL and the odometry disagree."""
    login(client)
    service = client.application.config["service"]
    fault = "AMCL has not updated for 2.1 s while the robot moved 0.30 m and turned 0 degrees"
    service.executor.localization_report = lambda: {
        "healthy": False, "fault": fault, "amcl_age_s": 2.1, "spread_m_rad": [0.04, 0.05],
    }
    status = client.get("/api/status").get_json()
    assert status["localization"]["healthy"] is False
    assert status["robot"] == {"ready": False, "reason": fault}


def test_a_mock_run_has_no_localization_flag_and_the_robot_is_ready(client):
    login(client)
    status = client.get("/api/status").get_json()
    assert status["localization"] is None and status["robot"]["ready"] is True


def test_the_page_has_four_tabs_a_status_bar_and_every_mission_control(client):
    """24-S.1, 24-S.2, 24-S.4: the shell and the controls that must stay on the Mission tab."""
    import re

    page = client.get("/").get_data(as_text=True)
    ids = re.findall(r'id="([A-Za-z0-9_-]+)"', page)
    assert len(ids) == len(set(ids)), "an id is used twice"
    for tab in ("mission", "navigator", "reports", "photos"):
        assert f'href="#{tab}"' in page and f'id="tab-{tab}"' in page
    for bar in ("statusbar", "sb-mode", "sb-robot", "sb-mission", "sb-localization", "sb-event"):
        assert f'id="{bar}"' in page
    mission_tab = page[page.index('id="tab-mission"'):page.index('id="tab-navigator"')]
    for control in ("text", "compose", "mic", "flow", "route-card", "approve", "deny", "run", "stop", "resume",
                    "action-approve", "action-deny", "rejections", "timeline", "speak"):
        assert f'id="{control}"' in mission_tab, control
    assert 'id="report-card"' in page and 'id="settings"' in page
    navigator_tab = page[page.index('id="tab-navigator"'):page.index('id="tab-reports"')]
    for part in ("nav-checks", "nav-camera", "nav-prompt", "nav-send", "nav-cancel", "nav-observations",
                 "nav-response", "nav-history", "nav-history-big", "nav-history-text"):
        assert f'id="{part}"' in navigator_tab, part
    assert 'src="/static/navigator.js"' in page
    reports_tab = page[page.index('id="tab-reports"'):page.index('id="tab-photos"')]
    for part in ("preview", "pv-to", "pv-from", "pv-file", "pv-hash", "pv-open", "send-button"):
        assert f'id="{part}"' in reports_tab, part
    assert "/report/preview" in client.get("/static/mission.js").get_data(as_text=True)
    script = client.get("/static/mission.js").get_data(as_text=True)
    assert "hashchange" in script and "/api/journal/" in script


def test_keyboard_shortcuts_are_wired(client):
    script = client.get("/static/mission.js").get_data(as_text=True)
    assert "event.key === 'Escape'" in script and "event.code !== 'Space'" in script
    assert "event.repeat" in script and "typing(event.target)" in script


def test_the_photos_tab_does_not_lock_itself_before_login(client):
    """A request made when the page loads (before the PIN) answers 401; it must not leave the tab locked."""
    script = client.get("/static/photos.js").get_data(as_text=True)
    assert "get('/api/status')" not in script
    assert "photo-locked" in client.get("/static/mission.js").get_data(as_text=True)


def test_a_correction_is_approved_through_the_gateway_and_shows_its_status(client):
    mission_id = running_mission(client)
    reply = client.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"})
    proposal = reply.get_json()["proposal"]
    answered = client.post(f"/api/missions/{mission_id}/correction/{proposal['id']}/approve")
    assert answered.status_code == 200
    shown = answered.get_json()["correction"]
    assert shown["status"] == "approved" and shown["id"] == proposal["id"] and shown["expires_in"] > 0
    again = client.post(f"/api/missions/{mission_id}/correction/{proposal['id']}/approve")
    assert again.status_code == 409


def test_a_correction_is_denied_through_the_gateway(client):
    mission_id = running_mission(client)
    reply = client.post(f"/api/missions/{mission_id}/correction", json={"text": "skip stop 2"})
    proposal = reply.get_json()["proposal"]
    answered = client.post(f"/api/missions/{mission_id}/correction/{proposal['id']}/deny")
    assert answered.get_json()["correction"] is None
    assert client.post(f"/api/missions/{mission_id}/correction/{proposal['id']}/maybe").status_code == 400


def test_answering_a_correction_needs_the_session(client):
    assert client.post("/api/missions/x/correction/y/approve").status_code == 401


def test_the_page_has_the_correction_card_wired_to_the_routes(client):
    page = client.get("/").get_data(as_text=True)
    for element in ("correction-card", "correction-form", "correction-text", "correction-approve", "correction-deny"):
        assert f'id="{element}"' in page
    script = client.get("/static/mission.js").get_data(as_text=True)
    pieces = (
        "/correction'", "'/correction/' + c.id + '/' + answer", "correction.approved",
        "renderCorrection(state.mission)",
    )
    for piece in pieces:
        assert piece in script


def test_the_page_has_a_read_only_map_card_with_layers(client):
    page = client.get("/").get_data(as_text=True)
    for element in ("map-card", "mv-canvas", "mv-in", "mv-out", "mv-reset", "mv-path", "mv-stops", "mv-landmarks",
                    "mv-costmap"):
        assert f'id="{element}"' in page
    assert "/static/mapview.js" in page
    script = client.get("/static/mapview.js").get_data(as_text=True)
    assert "/api/navigator/telemetry" in script and "/api/navigator/map.png" in script
    assert "if (data.target) polyline(context, data.plan" in script  # a finished goal leaves no path
    assert "'POST'" not in script and "method:" not in script  # the map only reads


def test_the_page_offers_the_sighting_choice_and_the_script_sends_it(client):
    page = client.get("/").get_data(as_text=True)
    assert 'id="sighting-ask"' in page and 'id="action-hint"' in page
    script = client.get("/static/mission.js").get_data(as_text=True)
    for piece in ("body.sighting_policy = $('sighting-ask').checked ? 'ask' : 'flag'", "waiting.kind === 'sighting'"):
        assert piece in script


def test_the_status_bar_shows_the_role(client):
    assert 'id="sb-role"' in client.get("/").get_data(as_text=True)
    assert "'role: ' + (status.role" in client.get("/static/mission.js").get_data(as_text=True)


def test_the_page_has_the_manual_drive_card_with_a_deadman_heartbeat(client):
    page = client.get("/").get_data(as_text=True)
    for element in ("manual-card", "manual-start", "manual-pad", "manual-end", "pad-fwd", "pad-back"):
        assert f'id="{element}"' in page
    script = client.get("/static/manualdrive.js").get_data(as_text=True)
    for piece in ("HEARTBEAT_MS = 200", "'pointerleave'", "window.addEventListener('blur', release)", "'pagehide'",
                  "visibilitychange", "/api/manual/drive"):
        assert piece in script


def test_the_page_keeps_its_keyboard_and_contrast_fixes(client):
    css = client.get("/static/mission.css").get_data(as_text=True)
    assert "#mv-canvas:focus-visible" in css
    assert "button.danger { background: var(--danger); color: var(--accent-ink)" in css
    assert ".check input { width: 24px; min-height: 24px" in css
    script = client.get("/static/mapview.js").get_data(as_text=True)
    for key in ("ArrowLeft", "ArrowDown", "event.key === '+'"):
        assert key in script
    assert "$('pin').focus()" in client.get("/static/mission.js").get_data(as_text=True)


def test_the_route_card_states_the_order_that_runs_and_the_saving_without_reordering():
    """31-R.2 on the page: the route card shows the planned order, its length, and a shorter order if one exists."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[3] / "src/vlm_nav_web/web/static/mission.js"
    text = root.read_text(encoding="utf-8")
    assert "function renderRoute(m)" in text
    assert "Order that will run: " in text and "A shorter order exists: " in text
    assert "It is not used: the stops run in the order shown." in text
    html = (Path(root).parents[1] / "templates/mission.html").read_text(encoding="utf-8")
    assert 'id="route-length"' in html and 'id="route-alt"' in html


def test_the_status_shows_the_start_check_of_the_camera(client):
    """34-C: a failed check is on the status with its reason code, and a mock run has none."""
    login(client)
    assert client.get("/api/status").get_json()["camera_check"] is None
    service = client.application.config["service"]
    service.executor.camera_check_report = lambda: {
        "checked_at": "2026-12-12T20:00:00Z", "passed": False, "code": "CAMERA_EXTRINSICS_MISMATCH",
        "floor_verified": True, "floor": None, "problems": []}
    status = client.get("/api/status").get_json()
    assert status["camera_check"]["passed"] is False and status["camera_check"]["code"] == "CAMERA_EXTRINSICS_MISMATCH"
    assert status["robot"]["ready"] is True  # the robot still drives on the lidar; only the depth pipeline is refused


def _events(response):
    return [json.loads(line) for line in response.get_data(as_text=True).splitlines()]


def test_replay_gives_back_the_live_event_list_exactly(client, tmp_path):
    login(client)
    mission_id = client.post("/api/missions", json={"text": "check aisle A and the dock"}).get_json()["id"]
    client.post(f"/api/missions/{mission_id}/plan")
    client.post(f"/api/missions/{mission_id}/approve")
    client.post(f"/api/missions/{mission_id}/run")
    live = _events(client.get(f"/api/missions/{mission_id}/events?since=0"))
    replay = client.get(f"/api/replay/{mission_id}/events")
    assert replay.status_code == 200 and replay.mimetype == "application/x-ndjson"
    assert _events(replay) == live  # the same events, the same order, the same numbers
    listed = client.get("/api/replay").get_json()["missions"]
    assert [m["id"] for m in listed] == [mission_id]
    assert listed[0]["status"] == "done" and listed[0]["text"] == "check aisle A and the dock"
    assert listed[0]["events"] == len(live)


def test_replay_needs_a_session_and_refuses_odd_ids(client):
    assert client.get("/api/replay").status_code == 401
    assert client.get("/api/replay/abc/events").status_code == 401
    login(client)
    assert client.get("/api/replay").get_json() == {"missions": []}
    assert client.get("/api/replay/unknown/events").status_code == 404
    assert client.get("/api/replay/..%2Frecords%2Fx/events").status_code == 404
