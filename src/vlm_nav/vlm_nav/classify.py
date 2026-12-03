"""Classification of objects in a photo, with a fixed schema and verdicts (plan epic 3, tasks 3.1.1-3.1.2).

The VLM returns JSON. This module maps it to a verdict:
- `rejected`: the label is not one the mission asked for.
- `confirmed`: the label is requested and the model's own confidence is at or above the threshold.
- `unverified`: the label is requested but the confidence is below the threshold.

The confidence is self-reported by the model. It is a signal for the operator, not a measurement.
"""

import json
import math
from dataclasses import dataclass, asdict

from vlm_nav.reasons import RejectedInput, CLASSIFY_SCHEMA_INVALID

CONFIRM_THRESHOLD = 0.75
MAX_OBJECTS = 16
VERDICTS = ("confirmed", "unverified", "rejected")


@dataclass(frozen=True)
class Finding:
    """One classified object: label, the model's own confidence, and its verdict.

    Verdicts: confirmed, unverified, or rejected.
    """

    label: str
    confidence: float
    verdict: str

    def to_dict(self):
        """Plain dictionary form of the finding, for JSON and the report."""
        return asdict(self)


def classification_prompt(labels):
    """Prompt that asks for one label and confidence per object, from the requested labels only."""
    return (
        "Classify the objects visible in this image. Only consider these labels: "
        + ", ".join(labels)
        + ". Return only JSON: "
        '{"objects":[{"label":"<one label>","confidence":<number from 0 to 1>}]}. '
        "Use an empty list when none is visible. Do not output markdown."
    )


def parse_classification(text, labels, threshold=CONFIRM_THRESHOLD):
    """Return a list of Finding. Raises RejectedInput(CLASSIFY_SCHEMA_INVALID) on any schema error."""
    clean = text.strip()
    try:
        data = json.loads(clean)
    except (TypeError, ValueError) as exc:
        raise RejectedInput(CLASSIFY_SCHEMA_INVALID, "The classification is not valid JSON.") from exc
    objects = data.get("objects") if isinstance(data, dict) else None
    if not isinstance(objects, list) or len(objects) > MAX_OBJECTS:
        raise RejectedInput(CLASSIFY_SCHEMA_INVALID, f"objects must be a list of at most {MAX_OBJECTS} items.")
    findings = []
    for item in objects:
        if not isinstance(item, dict) or set(item) != {"label", "confidence"}:
            raise RejectedInput(CLASSIFY_SCHEMA_INVALID, 'each object needs exactly "label" and "confidence".')
        label, confidence = item["label"], item["confidence"]
        if not isinstance(label, str) or not label.strip():
            raise RejectedInput(CLASSIFY_SCHEMA_INVALID, "label must be a non-empty string.")
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)
            or not 0.0 <= confidence <= 1.0
        ):
            raise RejectedInput(CLASSIFY_SCHEMA_INVALID, "confidence must be a number from 0 to 1.")
        label = label.strip().lower()
        if label not in labels:
            verdict = "rejected"
        elif confidence >= threshold:
            verdict = "confirmed"
        else:
            verdict = "unverified"
        findings.append(Finding(label, float(confidence), verdict))
    return findings
