import pytest

from vlm_nav.reasons import RejectedInput, SETTING_INVALID
from vlm_nav.settings import Settings, gmail_app_password


def test_defaults_when_no_file(tmp_path):
    assert Settings(tmp_path / "settings.json").load() == {"report_recipient": "", "sender_address": ""}


def test_save_and_reload_recipient(tmp_path):
    store = Settings(tmp_path / "settings.json")
    store.save(report_recipient="client@example.com")
    assert Settings(tmp_path / "settings.json").load()["report_recipient"] == "client@example.com"


@pytest.mark.parametrize("values", [{"report_recipient": "bad"}, {"unknown": "x"}])
def test_invalid_settings_are_rejected(tmp_path, values):
    with pytest.raises(RejectedInput) as error:
        Settings(tmp_path / "settings.json").save(**values)
    assert error.value.code == SETTING_INVALID


def test_app_password_comes_from_environment_only(monkeypatch, tmp_path):
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    with pytest.raises(RejectedInput):
        gmail_app_password()
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh")
    assert gmail_app_password() == "abcd efgh"
    store = Settings(tmp_path / "settings.json")
    store.save(report_recipient="client@example.com")
    assert "abcd" not in (tmp_path / "settings.json").read_text()
