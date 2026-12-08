"""Plan 27-U.3: every configuration change is logged with its old and new value, and never a secret."""
import json
from pathlib import Path

from vlm_nav.auth import hash_pin
from vlm_nav.config_log import ConfigLog, SECRET
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


def test_the_first_start_only_stores_and_a_changed_value_is_logged_once(tmp_path):
    log = ConfigLog(tmp_path)
    assert log.record_start(environ={"RETENTION_DAYS": "30", "VISION_MODEL": "qwen3-vl"}) == []
    assert log.record_start(environ={"RETENTION_DAYS": "30", "VISION_MODEL": "qwen3-vl"}) == []
    written = log.record_start(environ={"RETENTION_DAYS": "7", "VISION_MODEL": "qwen3-vl"})
    assert [(e["key"], e["old"], e["new"], e["source"]) for e in written] == [("RETENTION_DAYS", "30", "7", "env")]
    assert log.record_start(environ={"RETENTION_DAYS": "7", "VISION_MODEL": "qwen3-vl"}) == []
    assert len(log.read()) == 1


def test_a_secret_change_is_logged_without_its_value_or_a_fingerprint(tmp_path):
    log = ConfigLog(tmp_path)
    log.record_start(environ={"PIN_HASH": "scrypt$aaa", "AGENT_TOKEN": "tok-one"})
    written = log.record_start(environ={"PIN_HASH": "scrypt$bbb", "AGENT_TOKEN": ""})
    got = {(e["key"], e["old"], e["new"]) for e in written}
    assert got == {("PIN_HASH", SECRET, SECRET), ("AGENT_TOKEN", SECRET, None)}
    everything = (tmp_path / "config.jsonl").read_text() + (tmp_path / "config_state.json").read_text()
    for leaked in ("scrypt$aaa", "scrypt$bbb", "tok-one"):
        assert leaked not in everything


def test_an_unchanged_value_writes_nothing(tmp_path):
    assert ConfigLog(tmp_path).record(source="settings", key="x", old="a", new="a") is None


def test_changing_a_setting_through_the_gateway_logs_who_old_and_new(tmp_path):
    executor = MockExecutor([z for z, _ in ZONES], scene={}, photo_dir=tmp_path / "p")
    app = create_app(
        MissionService(tmp_path, executor), Settings(tmp_path / "s.json"), hash_pin("482913"), ZONES,
        report_dir=tmp_path / "r", web_root=WEB, enforce_lan=True, background=False,
    )
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    client.post("/api/login", json={"pin": "482913"})
    assert client.put("/api/settings", json={"report_recipient": "boss@example.com"}).status_code == 200
    assert client.put("/api/settings", json={"report_recipient": "boss@example.com"}).status_code == 200  # no change
    assert client.put("/api/settings", json={"report_recipient": "other@example.com"}).status_code == 200
    changes = client.get("/api/config/changes").get_json()["changes"]
    assert [(c["old"], c["new"], c["role"]) for c in changes] == [
        (None, "boss@example.com", "operator"), ("boss@example.com", "other@example.com", "operator")]
    assert all(len(c["session"]) == 8 and c["source"] == "settings" for c in changes)
    assert "482913" not in json.dumps(changes)
