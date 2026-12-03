"""Operator settings stored on disk (plan tasks 3.3.1 and 8.1.2).

Only non-secret values are stored here: the report recipient and the sending address. The
Gmail app password is never written to this file; it comes from the environment.
"""

import json
import os
import re
from pathlib import Path

from vlm_nav.reasons import RejectedInput, SETTING_INVALID

EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
DEFAULTS = {"report_recipient": "", "sender_address": ""}


class Settings:
    """Non-secret operator settings in a JSON file: report recipient and sender address."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        """Return the settings, using defaults for missing keys. A missing or broken file gives the defaults."""
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stored = {}
        return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}

    def save(self, **values):
        """Validate and save settings atomically. Unknown keys and bad addresses are refused (SETTING_INVALID)."""
        unknown = set(values) - set(DEFAULTS)
        if unknown:
            raise RejectedInput(SETTING_INVALID, f'Unknown setting: {", ".join(sorted(unknown))}.')
        for key in ("report_recipient", "sender_address"):
            if key in values and values[key] and not EMAIL.match(values[key]):
                raise RejectedInput(SETTING_INVALID, f"{key} is not a valid address.")
        current = self.load()
        current.update(values)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        return current


def gmail_app_password():
    """Read the app password from the environment at send time. Never store or log it."""
    value = os.environ.get("GMAIL_APP_PASSWORD", "")
    if not value:
        raise RejectedInput(SETTING_INVALID, "GMAIL_APP_PASSWORD is not set.")
    return value
