"""Which Host headers the dashboard answers (src/vlm_nav_web/vlm_nav_web/hosts.py)."""
import sys
from pathlib import Path

import pytest

sys.path = [str(Path(__file__).resolve().parents[2] / "vlm_nav_web" / "vlm_nav_web")] + sys.path

from hosts import host_allowed  # noqa: E402


@pytest.mark.parametrize("header,allowed", [
    ("127.0.0.1:8000", True),
    ("localhost:8000", True),
    ("LOCALHOST", True),
    ("[::1]:8000", True),
    ("attacker.example", False),
    ("attacker.example:8000", False),
    ("127.0.0.1.attacker.example:8000", False),
    ("192.168.1.50:8000", False),
    ("", False),
    (None, False),
])
def test_a_local_dashboard_answers_local_names_only(header, allowed):
    assert host_allowed(header=header, bind="127.0.0.1") is allowed


def test_a_bound_address_is_answered_and_binding_everywhere_is_not_filtered():
    assert host_allowed(header="192.168.1.50:8000", bind="192.168.1.50")
    assert host_allowed(header="robot.local:8000", bind="0.0.0.0")
