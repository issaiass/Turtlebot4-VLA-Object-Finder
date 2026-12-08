"""The operating envelope of the agent (plan task 28-G.3)."""

import copy
from pathlib import Path

import pytest
import yaml

from vlm_nav.agent_bridge import create_bridge, load_zone_poses, main as bridge_main
from vlm_nav.agent_client import RemoteAgentExecutor
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.envelope import EnvelopeError, load, load_checked, parse

CONFIG = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config"
SHIPPED = yaml.safe_load((CONFIG / "envelope.yaml").read_text(encoding="utf-8"))
NAV2 = yaml.safe_load((CONFIG / "nav2.yaml").read_text(encoding="utf-8"))


def changed(section=None, **values):
    data = copy.deepcopy(SHIPPED)
    (data[section] if section else data).update(values)
    return data


class Robot:
    """An executor that answers the model's part from a script and records drives."""

    def __init__(self, answers=(), envelope=None):
        self.answers = list(answers)
        self.world = type("World", (), {"zones": {"home dock": (-3.0, -1.0), "central crossing": (1.0, 0.0)}})()
        self.prompts = []
        self.drives = []
        self._envelope = envelope

    def envelope(self):
        return self._envelope

    def stop_requested(self):
        return False

    def look(self, label, attributes):
        return []

    def decide(self, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else '{"action": "ask_user", "args": {"message": "done"}}'

    def navigate(self, target):
        self.drives.append(target)
        return True

    def zone(self, name):
        return self.world.zones.get(name)


def test_the_shipped_envelope_fits_the_shipped_zones_and_nav2_settings():
    envelope = load_checked(CONFIG / "envelope.yaml", load_zone_poses(CONFIG / "zones.yaml"), CONFIG / "nav2.yaml")
    assert envelope.max_steps == 40 and envelope.search_seconds == 180


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(EnvelopeError, match="cannot read"):
        load(tmp_path / "none.yaml")


@pytest.mark.parametrize("text", ["", "just words", "zones: [", "- a\n- b\n"])
def test_a_file_that_is_not_an_envelope_is_refused(tmp_path, text):
    path = tmp_path / "envelope.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(EnvelopeError):
        load(path)


@pytest.mark.parametrize(
    "data",
    [
        changed(version=2),
        changed(extra=1),
        {key: value for key, value in SHIPPED.items() if key != "limits"},
        changed("limits", max_steps=41),
        changed("limits", search_seconds=600),
        changed("limits", max_steps=True),
        changed("limits", max_seconds=float("nan")),
        changed("limits", search_secs=10),
        changed("speed", max_linear_mps=1.0),
        changed("area", x_min=20.0),
        changed(actions=["look", "ask_user", "finish", "stop", "fly"]),
        changed(actions=["look", "finish", "stop"]),
        changed(zones=[]),
    ],
)
def test_an_invalid_envelope_is_refused(data):
    with pytest.raises(EnvelopeError):
        parse(data)


def test_limits_may_be_tightened():
    assert parse(changed("limits", max_steps=5)).max_steps == 5


def test_a_zone_that_does_not_exist_or_lies_outside_the_area_is_refused():
    envelope = parse(SHIPPED)
    with pytest.raises(EnvelopeError, match="not in the zones file"):
        envelope.check_zones({"home dock": (-3.0, -1.0)})
    with pytest.raises(EnvelopeError, match="outside"):
        envelope.check_zones({"home dock": (-3.0, -1.0), "central crossing": (50.0, 0.0)})


@pytest.mark.parametrize(
    "section", [("speed", "max_linear_mps", 0.2), ("speed", "max_angular_rps", 0.8)], ids=["linear", "angular"]
)
def test_nav2_faster_than_the_envelope_is_refused(section):
    name, key, value = section
    with pytest.raises(EnvelopeError, match="above the envelope limit"):
        parse(changed(name, **{key: value})).check_nav2(NAV2)


def test_a_nav2_file_without_a_speed_setting_is_refused():
    params = copy.deepcopy(NAV2)
    del params["velocity_smoother"]
    with pytest.raises(EnvelopeError, match="not found"):
        parse(SHIPPED).check_nav2(params)


def test_the_loop_takes_its_limits_and_zones_from_the_envelope():
    data = changed("limits", max_steps=3, max_seconds=100, search_seconds=60, repeat_limit=1, corrections=0)
    data["zones"] = ["home dock"]
    loop = AgentLoop(Robot(envelope=parse(data)), ["red chair"])
    assert (loop.max_steps, loop.max_seconds, loop.search_seconds) == (3, 100, 60)
    assert (loop.repeat_limit, loop.corrections) == (1, 0)
    assert loop.zones == ["home dock"]


def test_an_action_outside_the_envelope_never_reaches_the_robot():
    envelope = parse(changed(actions=["look", "ask_user", "finish", "stop"]))
    robot = Robot(answers=['{"action": "goto_zone", "args": {"zone": "home dock"}}'], envelope=envelope)
    report = AgentLoop(robot, ["red chair"], clock=lambda: 0.0).run("find the red chair")
    assert robot.drives == []
    assert any(entry.get("reason") == "TOOL_UNKNOWN" for entry in report.log)


def test_the_loop_does_not_start_when_the_robot_cannot_give_its_envelope():
    class NoEnvelope(Robot):
        def envelope(self):
            raise EnvelopeError("missing")

    with pytest.raises(EnvelopeError):
        AgentLoop(NoEnvelope(), ["red chair"])


def test_the_envelope_reaches_the_gateway_through_the_bridge(monkeypatch):
    envelope = parse(SHIPPED)
    http = create_bridge(Robot(envelope=envelope), token="test-token").test_client()
    client = RemoteAgentExecutor("http://bridge", token="test-token")

    def call(method, path, data=None):
        return http.open(path, method=method, headers={"X-Agent-Token": "test-token"}).get_json()

    monkeypatch.setattr(client, "_call", call)
    assert client.envelope() == envelope


@pytest.mark.parametrize("name", ["none.yaml", "bad.yaml"])
def test_the_bridge_does_not_start_without_a_valid_envelope(tmp_path, monkeypatch, capsys, name):
    (tmp_path / "bad.yaml").write_text("version: 1\n", encoding="utf-8")
    monkeypatch.setenv("AGENT_TOKEN", "test-token")
    argv = ["--zones", str(CONFIG / "zones.yaml"), "--nav2", str(CONFIG / "nav2.yaml"),
            "--envelope", str(tmp_path / name)]
    assert bridge_main(argv) == 2
    assert "AGENT REFUSES TO RUN" in capsys.readouterr().out


@pytest.mark.parametrize(
    "section", [("max_linear_mps2", 0.3), ("max_angular_rps2", 0.5)], ids=["linear", "angular"]
)
def test_nav2_accelerating_more_than_the_envelope_allows_is_refused(section):
    key, value = section
    with pytest.raises(EnvelopeError, match="above the envelope limit"):
        parse(changed("acceleration", **{key: value})).check_nav2(NAV2)


def test_the_shipped_acceleration_matches_the_measured_base_and_cannot_be_raised():
    envelope = parse(SHIPPED)
    assert (envelope.max_linear_mps2, envelope.max_angular_rps2) == (0.4, 0.6)
    for key, value in (("max_linear_mps2", 0.5), ("max_angular_rps2", 0.7)):
        with pytest.raises(EnvelopeError):
            parse(changed("acceleration", **{key: value}))
    assert parse(envelope.to_dict()) == envelope
