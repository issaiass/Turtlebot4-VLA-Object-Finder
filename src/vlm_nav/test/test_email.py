import smtplib

import pytest

from vlm_nav.email_report import send_report, build_message
from vlm_nav.reasons import RejectedInput, RECIPIENT_INVALID, SEND_NOT_CONFIRMED


class FakeSMTP:
    sent = []
    fail = False

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, bool(password)))

    def send_message(self, message):
        if FakeSMTP.fail:
            raise smtplib.SMTPException("boom")
        FakeSMTP.sent.append(message)


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(b"%PDF-1.4 test")
    return path


@pytest.fixture(autouse=True)
def reset():
    FakeSMTP.sent = []
    FakeSMTP.fail = False


def test_unconfirmed_send_is_refused_and_logged(pdf, tmp_path):
    log = tmp_path / "send.log"
    with pytest.raises(RejectedInput) as error:
        send_report("me@gmail.com", "secret", "client@example.com", pdf, "m1", False, log, smtp_factory=FakeSMTP)
    assert error.value.code == SEND_NOT_CONFIRMED
    assert FakeSMTP.sent == []
    assert '"refused"' in log.read_text()


def test_confirmed_send_uses_starttls_and_attaches_the_pdf(pdf, tmp_path):
    log = tmp_path / "send.log"
    assert send_report("me@gmail.com", "secret", "client@example.com", pdf, "m1", True, log, smtp_factory=FakeSMTP)
    (message,) = FakeSMTP.sent
    assert message["To"] == "client@example.com"
    attachments = [part.get_filename() for part in message.iter_attachments()]
    assert attachments == ["report.pdf"]
    assert '"sent"' in log.read_text() and "secret" not in log.read_text()


def test_smtp_failure_is_logged_without_the_password(pdf, tmp_path):
    FakeSMTP.fail = True
    log = tmp_path / "send.log"
    assert (
        send_report("me@gmail.com", "secret", "client@example.com", pdf, "m1", True, log, smtp_factory=FakeSMTP)
        is False
    )
    text = log.read_text()
    assert '"failed"' in text and "SMTPException" in text and "secret" not in text


def test_invalid_recipient_is_rejected(pdf):
    with pytest.raises(RejectedInput) as error:
        build_message("me@gmail.com", "not-an-address", pdf, "m1")
    assert error.value.code == RECIPIENT_INVALID


def test_port_465_uses_implicit_tls_without_starttls(pdf, tmp_path, monkeypatch):
    import vlm_nav.email_report as mod

    seen = {}

    class ImplicitSMTP(FakeSMTP):
        def starttls(self):
            seen["starttls"] = True

    monkeypatch.setattr(mod.smtplib, "SMTP_SSL", ImplicitSMTP)
    FakeSMTP.sent = []
    assert send_report(
        "me@gmail.com",
        "secret",
        "client@example.com",
        pdf,
        "m2",
        True,
        tmp_path / "l.log",
        smtp_factory=smtplib.SMTP,
        port=465,
    )
    assert "starttls" not in seen and len(FakeSMTP.sent) == 1
