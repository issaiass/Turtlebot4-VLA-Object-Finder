"""The CI scenario check (scripts/dev/mock_mission_smoke.py) also runs with the unit tests, and can fail."""
import sys
from pathlib import Path

sys.path = [str(Path(__file__).resolve().parents[3] / "scripts" / "dev")] + sys.path

import mock_mission_smoke  # noqa: E402


def test_the_mock_missions_pass_through_gateway_bridge_and_loop():
    assert mock_mission_smoke.main() == 0


def test_a_mission_that_misses_an_object_fails_the_check(tmp_path):
    scenario = dict(mock_mission_smoke.SCENARIOS[1], state="done")  # nothing to find, yet success expected
    problems = mock_mission_smoke.run_scenario(scenario, folder=tmp_path)
    assert any("expected done" in problem for problem in problems)
