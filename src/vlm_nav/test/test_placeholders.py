import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "runtime" / "check_placeholders.py"
spec = importlib.util.spec_from_file_location("check_placeholders", SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_missing_required_values_are_named_without_values():
    env = {"WEB_PORT": "8443", "PIN_HASH": "scrypt$secret$secret"}
    absent = checker.missing(env, checker.REQUIRED)
    assert "LAN_HOST" in absent and "WEB_PORT" not in absent
    assert "secret" not in " ".join(absent)


def test_env_file_is_parsed_and_comments_ignored(tmp_path):
    (tmp_path / ".env").write_text("# comment\nWEB_PORT=8443\nLAN_HOST = 192.168.1.20\n", encoding="utf-8")
    env = checker.load_env(tmp_path / ".env")
    assert env == {"WEB_PORT": "8443", "LAN_HOST": "192.168.1.20"}
