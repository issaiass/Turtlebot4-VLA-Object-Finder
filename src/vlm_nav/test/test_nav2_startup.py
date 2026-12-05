"""Nav2 must come up when the application restarts while the simulation keeps running (task 32-W.4)."""

from pathlib import Path

import pytest
import yaml

CONFIG = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "nav2.yaml"
LONGEST_SIMULATION_S = 30 * 24 * 3600  # a month of simulation time, far beyond a demo run


@pytest.mark.parametrize("costmap", ["local_costmap", "global_costmap"])
def test_a_costmap_outwaits_the_clock_jump_of_a_restart(costmap):
    """The wait for the first transform is counted in simulation time, which jumps from 0 to the simulation's age."""
    parameters = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))[costmap][costmap]["ros__parameters"]
    timeout = parameters["initial_transform_timeout"]
    assert isinstance(timeout, float) and timeout > LONGEST_SIMULATION_S
    assert timeout <= 1.0e9  # seconds that still fit a ROS duration when added to a wall-clock time
