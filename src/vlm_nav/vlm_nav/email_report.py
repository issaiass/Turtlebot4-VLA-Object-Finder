"""Email delivery of a mission report (plan epic 3, tasks 3.3.2-3.3.4).

Sending is gated: `send_report` refuses unless the operator confirmed the exact recipient and
attachment in the UI. The SMTP connection is injected, so tests use a fake server and nothing
leaves the machine during testing. Gmail: smtp.gmail.com with TLS. Port 587 uses STARTTLS;
port 465 uses implicit TLS (SMTP_SSL).
"""

import datetime
import json
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path

from vlm_nav.reasons import RejectedInput, RECIPIENT_INVALID, SEND_NOT_CONFIRMED

EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def build_message(sender, recipient, pdf_path, mission_id):
    """Build the email with the PDF attached. An invalid recipient is refused with RECIPIENT_INVALID."""
    if not EMAIL.match(recipient or ""):
        raise RejectedInput(RECIPIENT_INVALID, "The recipient address is not valid.")
    pdf = Path(pdf_path)
    message = EmailMessage()
    message["Subject"] = f"Mission report {mission_id}"
    message["From"] = sender
    message["To"] = recipient
    message.set_content("The mission report is attached. Photos are included in the PDF.")
    message.add_attachment(pdf.read_bytes(), maintype="application", subtype="pdf", filename=pdf.name)
    return message


def send_report(
    sender,
    password,
    recipient,
    pdf_path,
    mission_id,
    confirmed,
    log_path,
    smtp_factory=smtplib.SMTP,
    host="smtp.gmail.com",
    port=465,
    clock=None,
):
    """Send the report. Returns True on success. Every attempt is appended to `log_path` (JSON lines)."""
    clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    if confirmed is not True:
        _log(log_path, clock, mission_id, recipient, Path(pdf_path).name, "refused", "not confirmed")
        raise RejectedInput(SEND_NOT_CONFIRMED, "Send requires an explicit confirmation of the recipient.")
    message = build_message(sender, recipient, pdf_path, mission_id)
    implicit_tls = port == 465
    factory = smtplib.SMTP_SSL if implicit_tls and smtp_factory is smtplib.SMTP else smtp_factory
    try:
        with factory(host, port, timeout=30) as server:
            if not implicit_tls:
                server.starttls()  # port 587: upgrade the plain connection before login
            server.login(sender, password)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        _log(log_path, clock, mission_id, recipient, Path(pdf_path).name, "failed", type(exc).__name__)
        return False
    _log(log_path, clock, mission_id, recipient, Path(pdf_path).name, "sent", "")
    return True


def _log(log_path, clock, mission_id, recipient, attachment, status, detail):
    record = {
        "ts": clock(),
        "mission_id": mission_id,
        "recipient": recipient,
        "attachment": attachment,
        "status": status,
        "detail": detail,
    }
    with open(log_path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(record) + "\n")
