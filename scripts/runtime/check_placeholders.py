#!/usr/bin/env python3
"""Fail fast when a placeholder from docs/plan.md section 8 has no value (task T8.1.2).

Reads `.env` (if present) and the process environment. Exit 0 when all required values are set;
exit 1 and name every missing value otherwise. Values are never printed.
"""

import os
import sys
from pathlib import Path

REQUIRED = (
    "WEB_PORT",
    "LAN_HOST",
    "TLS_CERT",
    "TLS_KEY",
    "PIN_HASH",
    "SESSION_TTL_MIN",
    "RATE_LIMIT_PER_MIN",
    "VLM_MODEL",
    "REASONING_MODEL",
    "STT_MODEL",
    "STT_LANGUAGES",
    "TTS_VOICE",
    "WAYPOINT_CLEARANCE_M",
    "MISSION_STORE",
    "REPORT_DIR",
    "RETENTION_DAYS",
    "LOG_LEVEL",
)
# Needed only when mail is sent or the audio service is used.
OPTIONAL_FOR_SEND = ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD")


def load_env(path):
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    return values


def missing(env, names):
    return [name for name in names if not env.get(name)]


# The script lives in scripts/runtime/, so the repository root is two levels up.
REPO_ROOT = Path(__file__).resolve().parents[2]


def main(argv=None, root=None):
    root = Path(root or REPO_ROOT)
    env = {**load_env(root / ".env"), **os.environ}
    absent = missing(env, REQUIRED)
    if absent:
        print("Missing placeholder values: " + ", ".join(absent) + ". Set them in .env.", file=sys.stderr)
        return 1
    print("All required placeholders are set.")
    if missing(env, OPTIONAL_FOR_SEND):
        print("Note: mail sending is disabled until " + ", ".join(OPTIONAL_FOR_SEND) + " are set.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
