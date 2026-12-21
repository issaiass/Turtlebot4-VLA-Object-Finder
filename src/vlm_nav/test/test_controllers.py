"""The local controller is a launch choice (plan 32-C.1): the three blocks must carry the same limits, the default must
be untouched, and the code that reads the controller's speed must still work for each."""
from pathlib import Path

import pytest
import yaml

from vlm_nav import areas, controllers as c
from vlm_nav.envelope import EnvelopeError, load

BRINGUP = Path(__file__).resolve().parents[2] / "vlm_nav_bringup"


def nav2():
    return yaml.safe_load((BRINGUP / "config/nav2.yaml").read_text())


def follow(config):
    return config["controller_server"]["ros__parameters"]["FollowPath"]


def test_the_default_is_the_file_itself():
    config = nav2()
    assert c.DEFAULT_CONTROLLER == "rpp" and c.with_controller(config, "rpp") is config
    assert follow(config)["plugin"] == c.RPP_PLUGIN


@pytest.mark.parametrize("name,plugin", [("dwb", c.DWB_PLUGIN), ("mppi", c.MPPI_PLUGIN)])
def test_only_the_controller_block_changes(name, plugin):
    config = nav2()
    changed = c.with_controller(config, name)
    assert follow(changed)["plugin"] == plugin and follow(config)["plugin"] == c.RPP_PLUGIN  # the original is kept
    rest = {k: v for k, v in changed.items() if k != "controller_server"}
    assert rest == {k: v for k, v in config.items() if k != "controller_server"}  # smoother, monitor, costmaps...
    server = dict(changed["controller_server"]["ros__parameters"])
    server["FollowPath"] = follow(config)
    assert server == config["controller_server"]["ros__parameters"]  # and the checkers beside it


@pytest.mark.parametrize("name", c.CONTROLLERS)
def test_every_controller_has_the_same_speed_and_acceleration_limits(name):
    config = nav2()
    block = follow(c.with_controller(config, name))
    smoother = config["velocity_smoother"]["ros__parameters"]
    assert c.cruise_speed(block) == follow(config)["desired_linear_vel"] == 0.2
    assert c.turn_speed(block) == follow(config)["rotate_to_heading_angular_vel"]
    assert c.cruise_speed(block) <= smoother["max_velocity"][0] and c.turn_speed(block) <= smoother["max_velocity"][2]
    if name == "dwb":
        assert (block["acc_lim_x"], block["acc_lim_theta"]) == (smoother["max_accel"][0], smoother["max_accel"][2])
        assert (block["decel_lim_x"], block["decel_lim_theta"]) == (smoother["max_decel"][0], smoother["max_decel"][2])
    if name == "mppi":
        assert (block["ax_max"], block["az_max"]) == (smoother["max_accel"][0], smoother["max_accel"][2])
        assert block["ax_min"] == smoother["max_decel"][0] and block["vx_min"] == -c.REVERSE_MPS


def test_mppi_takes_the_controller_period_as_its_step():
    """MPPI refuses to configure when model_dt is shorter than the period of the controller server (found in the
    simulator, 2026-12-20), and its look-ahead should not depend on the period."""
    config = nav2()
    block = follow(c.with_controller(config, "mppi"))
    period = 1.0 / config["controller_server"]["ros__parameters"]["controller_frequency"]
    assert block["model_dt"] >= period
    assert block["time_steps"] * block["model_dt"] == pytest.approx(c.HORIZON_S, abs=period)


def test_an_unknown_controller_is_refused():
    with pytest.raises(ValueError):
        c.with_controller(nav2(), "pid")


def test_a_block_without_a_speed_says_which_plugin():
    with pytest.raises(KeyError, match="x.Y"):
        c.cruise_speed({"plugin": "x.Y"})


@pytest.mark.parametrize("name", c.CONTROLLERS)
def test_the_speed_readers_work_for_every_controller(name):
    config = c.with_controller(nav2(), name)
    assert areas.cruise_mps(config) == 0.2
    load(BRINGUP / "config/envelope.yaml").check_nav2(config)  # raises if a speed is missing or too high


def test_the_envelope_still_refuses_a_fast_controller():
    config = c.with_controller(nav2(), "dwb")
    follow(config)["max_vel_x"] = 2.0
    with pytest.raises(EnvelopeError, match="above the envelope limit"):
        load(BRINGUP / "config/envelope.yaml").check_nav2(config)


def test_the_envelope_names_a_controller_block_without_a_speed():
    config = nav2()
    del follow(config)["desired_linear_vel"]
    with pytest.raises(EnvelopeError, match="Nav2 setting not found"):
        load(BRINGUP / "config/envelope.yaml").check_nav2(config)


def test_the_launch_file_offers_the_argument_and_compose_passes_it():
    text = (BRINGUP / "launch/navigation.launch.py").read_text()
    assert "DeclareLaunchArgument('controller'" in text and "with_chosen_controller(" in text
    assert "'controller:=${CONTROLLER:-rpp}'" in (BRINGUP.parents[1] / "compose.yaml").read_text()
