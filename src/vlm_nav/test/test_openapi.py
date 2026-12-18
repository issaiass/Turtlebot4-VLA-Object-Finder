"""docs/openapi.yaml describes the gateway: fails when a route is missing from it or only in it."""

import re
from pathlib import Path

import pytest
import yaml

from vlm_nav import reasons
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

SPEC_FILE = Path(__file__).resolve().parents[3] / "docs" / "openapi.yaml"
PIN, REVIEWER_PIN = "482913", "111111"
METHODS = ("get", "post", "put", "delete", "patch")
PUBLIC = {("get", "/"), ("get", "/static/{name}"), ("get", "/photos"), ("post", "/api/login"), ("post", "/api/logout")}
OPTIONS = {"navigator_url", "robot_photos"}  # the gateway options that add routes
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


@pytest.fixture(scope="module")
def spec():
    return yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8"))


def build(tmp_path, **options):
    executor = MockExecutor(["aisle A"], scene={}, photo_dir=tmp_path / "photos")
    return create_app(
        MissionService(tmp_path, executor), Settings(tmp_path / "settings.json"), hash_pin(PIN),
        [("aisle A", (1.0, 0.0, 0.0))], report_dir=tmp_path / "reports", web_root=WEB, enforce_lan=True,
        background=False, reviewer_pin_hash=hash_pin(REVIEWER_PIN), **options,
    )


def routes_of(app):
    found = set()
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<(?:[a-z]+:)?([a-z_]+)>", r"{\1}", rule.rule)
        found.update((method.lower(), path) for method in rule.methods if method not in ("HEAD", "OPTIONS"))
    return found


def documented(spec):
    return {
        (method, path): op for path, item in spec["paths"].items() for method, op in item.items() if method in METHODS
    }


@pytest.fixture
def every_route(tmp_path):
    app = build(tmp_path, voice_url="http://speech", navigator_url="http://navigator", robot_photos=tmp_path / "p")
    return routes_of(app)


def test_the_file_has_every_gateway_route_and_nothing_else(spec, every_route):
    in_file = set(documented(spec))
    assert sorted(every_route - in_file) == [], "in the gateway, not in docs/openapi.yaml"
    assert sorted(in_file - every_route) == [], "in docs/openapi.yaml, not in the gateway"


def test_a_route_marked_as_needing_an_option_is_missing_without_it_and_only_those(spec, tmp_path):
    plain = routes_of(build(tmp_path))
    marked = {key for key, op in documented(spec).items() if "x-available-when" in op}
    assert {op["x-available-when"] for key, op in documented(spec).items() if key in marked} <= OPTIONS
    in_file = set(documented(spec))
    assert in_file - plain == marked


def test_roles_follow_the_gateway_rule(spec):
    for (method, path), op in documented(spec).items():
        if (method, path) in PUBLIC:
            assert op["x-role"] == "public" and op["security"] == [], (method, path)
        else:
            wanted = "any" if method == "get" else "operator"  # a reviewer reads; only the operator changes anything
            assert op["x-role"] == wanted, (method, path)
            assert "401" in op["responses"], (method, path)
            assert ("403" in op["responses"]) == (wanted == "operator"), (method, path)


def test_every_reference_resolves_and_every_operation_has_a_reply(spec):
    text = SPEC_FILE.read_text(encoding="utf-8")
    for target in set(re.findall(r'\$ref: "#/([^"]+)"', text)):
        node = spec
        for part in target.split("/"):
            node = node[part]
    for key, op in documented(spec).items():
        assert op["responses"] and op["summary"], key
        for path_name in re.findall(r"{([a-z_]+)}", key[1]):
            names = [p.get("name") for p in op.get("parameters", []) if "name" in p]
            refs = [p for p in op.get("parameters", []) if "$ref" in p]
            assert path_name in names or refs, (key, path_name)


def test_the_error_codes_include_every_reason_code(spec):
    listed = set(spec["components"]["schemas"]["ErrorCode"]["enum"])
    assert reasons.ALL_CODES <= listed
    assert listed - reasons.ALL_CODES == {
        "NOT_FOUND", "VOICE_NOT_CONNECTED", "VOICE_FAILED", "AUDIO_TYPE", "AUDIO_SIZE", "EMPTY_QUERY", "BAD_FILTER",
        "NO_MISSION", "NAVIGATOR_UNREACHABLE", "STREAM_LIMIT",
    }


def test_answers_of_a_running_gateway_are_among_the_documented_statuses(spec, tmp_path):
    """The statuses the file promises are the ones the gateway gives, for a handful of refusals and successes."""
    client = build(tmp_path).test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    replies = documented(spec)

    def check(method, template, response):
        listed = replies[(method, template)]["responses"]
        assert str(response.status_code) in listed, (method, template, response.status_code)

    check("get", "/api/status", client.get("/api/status"))  # 401 without a session
    check("post", "/api/login", client.post("/api/login", json={"pin": "000000"}))
    assert client.post("/api/login", json={"pin": PIN}).status_code == 200
    check("get", "/api/status", client.get("/api/status"))
    check("get", "/api/missions/{mission_id}", client.get("/api/missions/nope"))
    check("post", "/api/missions", client.post("/api/missions", json={"text": ""}))
    created = client.post("/api/missions", json={"text": "check aisle A"})
    check("post", "/api/missions", created)
    mission = created.get_json()["id"]
    check("get", "/api/missions/{mission_id}", client.get(f"/api/missions/{mission}"))
    check("post", "/api/missions/{mission_id}/run", client.post(f"/api/missions/{mission}/run"))
    check("post", "/api/missions/{mission_id}/send", client.post(f"/api/missions/{mission}/send", json={}))
    check("put", "/api/settings", client.put("/api/settings", json={"report_recipient": "x"}))
    check("get", "/api/replay", client.get("/api/replay"))
    check("get", "/api/replay/{mission_id}/events", client.get("/api/replay/nothing-here/events"))
    check("post", "/api/agent/missions", client.post("/api/agent/missions", json={"text": "find a chair"}))
    check("post", "/api/voice/speak", client.post("/api/voice/speak", json={"text": "hi"}))
    check("get", "/api/manual", client.get("/api/manual"))
    reviewer = build(tmp_path / "second").test_client()
    reviewer.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    assert reviewer.post("/api/login", json={"pin": REVIEWER_PIN}).status_code == 200
    check("post", "/api/missions", reviewer.post("/api/missions", json={"text": "x"}))
    assert reviewer.post("/api/missions", json={"text": "x"}).get_json()["error"]["code"] == "ROLE_FORBIDDEN"
