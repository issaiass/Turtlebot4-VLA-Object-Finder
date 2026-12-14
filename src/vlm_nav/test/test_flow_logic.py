"""The flow graph logic of the Mission page (static/flow.js), run with node: live and replay share it."""

import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CANDIDATES = (HERE.parents[1] / "vlm_nav_web/web/static/flow.js", Path("/ws/src/vlm_nav_web/web/static/flow.js"))
FLOW = next(path for path in CANDIDATES if path.exists())


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_flow_statuses_and_handoff_from_events():
    done = subprocess.run(["node", str(HERE / "flow_logic_check.js"), str(FLOW)], capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"
