"""PDF report built as the mission runs (plan epic 3, tasks 3.2.1-3.2.4).

One page per stop with its photo, labels, and verdicts. A final page carries the English
summary. Each photo's SHA-256 is printed on its page. The hash shows that a photo has not
changed since it was hashed; it does not prove the report is authentic (plan section 13).
"""

import datetime
import hashlib
import io
import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, PageBreak

from vlm_nav import privacy

SUMMARY_PROMPT_HEAD = (
    "Write a short English summary for a client report from these findings. "
    "State only what the findings say. Mention unverified and rejected items separately.\n"
)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def summary_prompt(mission_text, stop_findings):
    """stop_findings: list of {'stop_id', 'reason', 'findings': [Finding.to_dict()]}."""
    lines = [SUMMARY_PROMPT_HEAD, f"Mission: {mission_text}"]
    for stop in stop_findings:
        described = (
            ", ".join(f"{f['label']} ({f['verdict']}, {_confidence_text(f['confidence'])})" for f in stop["findings"])
            or "nothing requested was found"
        )
        lines.append(f"Stop {stop['stop_id']} ({stop['reason'] or 'no reason'}): {described}")
    return "\n".join(lines)


def build_report(path, mission_text, stops, summary, generated=None):
    """Write the PDF.

    stops: list of {'stop_id': int, 'reason': str, 'photo': path, 'findings': [dict], 'time': str}.
    summary: the English summary text (from the LLM, reviewed by the operator).
    """
    generated = generated or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Mission report", styles["Title"]),
        Paragraph(f"Mission: {_escape(mission_text)}", styles["Normal"]),
        Paragraph(f"Generated: {generated}", styles["Normal"]),
        Spacer(1, 0.4 * cm),
        Paragraph(f"Stops: {len(stops)}", styles["Normal"]),
        PageBreak(),
    ]
    for stop in stops:
        story += _stop_page(stop, styles)
        story.append(PageBreak())
    story += [Paragraph("Summary", styles["Heading1"]), Paragraph(_escape(summary), styles["Normal"])]
    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        title="Mission report",
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
    )
    document.build(story)
    return Path(path)


def _confidence_text(value):
    """A model confidence, or '-' when the source measured none (agent landmarks)."""
    return "-" if value is None else f"{value:.2f}"


def _stop_page(stop, styles):
    has_photo = bool(stop.get("photo")) and Path(stop["photo"]).is_file()
    photo = Path(stop["photo"]) if has_photo else None
    if has_photo:
        digest = sha256_file(photo)
    elif stop.get("photo"):
        digest = "photo recorded but not readable by the report (check the agent photo volume)"
    else:
        digest = "no photo was taken"
    rows = [["Label", "Verdict", "Confidence"]]
    for item in stop["findings"]:
        rows.append([item["label"], item["verdict"], _confidence_text(item["confidence"])])
    if len(rows) == 1:
        rows.append(["(none)", "-", "-"])
    table = Table(rows, colWidths=[7 * cm, 4 * cm, 3 * cm])
    table.setStyle(
        TableStyle(
            [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe6ee")), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey)]
        )
    )
    picture, blurred = _picture(photo) if has_photo else (None, 0)
    note = f"; {blurred} face(s) blurred in this copy, the hash is of the original photo" if blurred else ""
    return [
        Paragraph(f"Stop {stop['stop_id']}", styles["Heading1"]),
        Paragraph(_escape(stop.get("reason") or ""), styles["Normal"]),
        Paragraph(f"Time: {_escape(stop.get('time', ''))}", styles["Normal"]),
        Spacer(1, 0.3 * cm),
        (
            Image(picture, width=12 * cm, height=9 * cm, kind="proportional")
            if has_photo
            else Paragraph("(no photo for this item)", styles["Normal"])
        ),
        Paragraph(f"Photo SHA-256: {digest}{note}", styles["Code"]),
        Spacer(1, 0.4 * cm),
        table,
    ]


def _picture(photo):
    """What goes into the report for a photo file: (file or buffer, faces blurred). Faces are blurred unless off."""
    if privacy.enabled():
        data, count = privacy.blurred_png(photo)
        if data is not None:
            return io.BytesIO(data), count
    return str(photo), 0


def _escape(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


UNVERIFIED_NOTE = "; identity not named: the check described the object by colour and shape only"


def photo_identity_named(photo):
    """`identity_named` from the record beside a robot photo: True, False, or None when it is not known."""
    try:
        return json.loads(Path(photo).with_suffix(".json").read_text(encoding="utf-8")).get("identity_named")
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def landmark_stops(landmarks):
    """Turn the agent's landmarks into report stops: one page per landmark, with its photo and position.

    landmarks: {name: {'label', 'x', 'y', 'photo', 'sha256'}}. A landmark without a photo gets a page
    without an image (the report says so); it is never dropped silently.
    """
    stops = []
    for index, (name, lm) in enumerate(sorted(landmarks.items()), start=1):
        unverified = UNVERIFIED_NOTE if photo_identity_named(lm.get("photo")) is False else ""
        stops.append(
            {
                "stop_id": index,
                "reason": f'{name}: found at x {lm["x"]:.2f}, y {lm["y"]:.2f} (map frame){unverified}',
                "photo": lm.get("photo") or "",
                "time": lm.get("time", ""),
                # The agent confirms a landmark by two agreeing sightings; it measures no confidence score.
                "findings": [{"label": lm.get("label", name), "verdict": "confirmed", "confidence": None}],
            }
        )
    return stops
