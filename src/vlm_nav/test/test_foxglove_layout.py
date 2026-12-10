"""Plan 26-F: the Foxglove layout uses only topics the bridge offers; the bridge is off and read-only by default."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LAUNCH = ROOT / "src/vlm_nav_bringup/launch/navigation.launch.py"
LAYOUT = ROOT / "foxglove/reviewer_layout.json"


def whitelist():
    for node in ast.parse(LAUNCH.read_text()).body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "FOXGLOVE_TOPICS":
            return ast.literal_eval(node.value)
    raise AssertionError("FOXGLOVE_TOPICS not found")


def layout_topics(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("cameraTopic", "topicPath", "topic") and isinstance(item, str):
                found.add(item)
            if key == "topics" and isinstance(item, dict):
                found.update(item)
            layout_topics(item, found)
    elif isinstance(value, list):
        for item in value:
            layout_topics(item, found)
    return found


def test_the_layout_reads_only_topics_the_bridge_offers():
    patterns = [re.compile(pattern) for pattern in whitelist()]
    reads = {t for t in layout_topics(json.loads(LAYOUT.read_text())) if t != "/cmd_vel_teleop"}
    assert reads, "the layout names no topics"
    assert [t for t in reads if not any(p.match(t) for p in patterns)] == []


def test_the_teleop_panel_points_at_the_topic_no_base_driver_reads():
    panels = json.loads(LAYOUT.read_text())["configById"]
    assert [v["topic"] for k, v in panels.items() if k.startswith("Teleop")] == ["/cmd_vel_teleop"]
    assert "/cmd_vel" not in whitelist() and not any(re.match(p, "/cmd_vel") for p in whitelist())


def test_the_bridge_is_off_and_read_only_by_default():
    text = LAUNCH.read_text()
    assert "DeclareLaunchArgument('foxglove', default_value='false'" in text
    assert "DeclareLaunchArgument('foxglove_teleop', default_value='false'" in text
    assert "'address': '127.0.0.1'" in text
    compose = (ROOT / "compose.yaml").read_text()
    assert "foxglove:=${FOXGLOVE:-false}" in compose and "foxglove_teleop:=${FOXGLOVE_TELEOP:-false}" in compose
