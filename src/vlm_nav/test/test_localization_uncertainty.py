"""33-U.1 to 33-U.3: the localization uncertainty value, its levels and the early warning.

Design and measurements: docs/localization_uncertainty.md."""
import json
import math
from pathlib import Path

import pytest
import yaml

from vlm_nav.localization import (STALE_S, WARN_GAP_M, WARN_M, WARN_TURN_RAD, LocalizationHealth)

FIXTURE = Path(__file__).parent / "fixtures" / "localization_normal_drive.json"
NAV2 = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "nav2.yaml"
VAR = (0.04, 0.045, 0.058)  # AMCL's covariance while standing still on 2026-12-10: spread 0.29 m, 0.24 rad


def amcl(h, *, now, x, y, yaw=0.0, var=VAR):
    h.observe_amcl(now, x, y, yaw, *var)


def standing():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    return h


def test_there_is_no_value_before_amcl_and_the_odometry_have_both_run():
    h = LocalizationHealth()
    assert h.uncertainty() is None and h.report(now=0.0)["uncertainty_m_rad"] is None
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    assert h.uncertainty() is None
    amcl(h, now=0.0, x=0.0, y=0.0)
    assert h.uncertainty() is not None


def test_standing_still_the_value_is_amcls_own_spread():
    position, heading = standing().uncertainty()
    assert position == pytest.approx(expected=math.sqrt(0.04 + 0.045), abs=1e-9)
    assert heading == pytest.approx(expected=math.sqrt(0.058), abs=1e-9)


def test_the_value_grows_with_the_distance_moved_since_amcl_last_updated():
    h = standing()
    h.observe_odom(x=0.3, y=0.0, yaw=0.0)
    assert h.uncertainty()[0] == pytest.approx(expected=math.sqrt(0.085 + 0.3**2), abs=1e-9)


def test_the_value_grows_with_the_turn_since_amcl_last_updated():
    h = standing()
    h.observe_odom(x=0.0, y=0.0, yaw=0.4)
    assert h.uncertainty()[1] == pytest.approx(expected=math.sqrt(0.058 + 0.4**2), abs=1e-9)


def test_an_amcl_update_brings_the_value_back_down():
    h = standing()
    h.observe_odom(x=0.3, y=0.0, yaw=0.0)
    high = h.uncertainty()[0]
    amcl(h, now=1.0, x=0.3, y=0.0)
    assert h.uncertainty()[0] < high and h.uncertainty()[0] == pytest.approx(expected=math.sqrt(0.085), abs=1e-9)


def test_a_turn_since_amcl_updated_is_a_warning_not_a_fault():
    h = standing()
    h.observe_odom(x=0.0, y=0.0, yaw=WARN_TURN_RAD + 0.05)
    assert h.report(now=0.5)["level"] == "uncertain" and h.check(0.5) == ""


@pytest.mark.parametrize("moved, level", [(0.05, "ok"), (WARN_GAP_M - 0.01, "ok"), (WARN_GAP_M + 0.01, "uncertain")])
def test_levels_by_the_gap_since_amcl_updated(moved, level):
    h = standing()
    h.observe_odom(x=moved, y=0.0, yaw=0.0)
    assert h.report(now=0.5)["level"] == level


def test_a_wide_spread_alone_is_uncertain_between_the_warning_and_the_fault():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0, var=(0.15, 0.15, 0.01))  # 0.55 m
    assert 0.5 < h.uncertainty()[0] < 1.0 and h.report(now=0.1)["level"] == "uncertain" and h.check(0.1) == ""
    assert h.report(now=0.1)["healthy"] is True  # the warning does not stop the robot


def test_the_warning_clears_by_itself_and_the_fault_does_not():
    h = standing()
    h.observe_odom(x=0.2, y=0.0, yaw=0.0)
    assert h.report(now=0.5)["level"] == "uncertain"
    amcl(h, now=0.6, x=0.2, y=0.0)
    assert h.report(now=0.6)["level"] == "ok"
    h.observe_odom(x=0.5, y=0.0, yaw=0.0)
    assert h.check(3.0) != "" and h.report(now=3.0)["level"] == "lost"
    amcl(h, now=3.1, x=0.5, y=0.0)
    assert h.report(now=3.1)["level"] == "lost"  # latched until the operator confirms
    h.acknowledge(now=3.2)
    assert h.report(now=3.2)["level"] == "ok"


def test_the_fault_comes_from_the_combined_value_not_the_spread_alone():
    """33-U.2: the spread rule now sees the motion since AMCL's update as well."""
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0, var=(0.3, 0.3, 0.01))  # 0.77 m on its own: below the limit
    assert h.check(0.1) == ""
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    h.observe_odom(x=0.0, y=0.65, yaw=0.0)  # moved 0.65 m with AMCL silent for under 2 s: stale rule not yet
    assert "the pose is uncertain" in h.check(0.5)


def test_early_warning_comes_before_the_pose_in_use_is_wrong_and_before_the_stale_fault():
    """33-U.3. AMCL stops while the robot drives at 0.2 m/s. The pose in use is the stale AMCL pose, so its error is
    the distance moved since. The warning must come before that error passes the goal tolerance, and before the
    stale rule (which needs STALE_S of silence)."""
    tolerance = yaml.safe_load(NAV2.read_text())["controller_server"]["ros__parameters"]["general_goal_checker"][
        "xy_goal_tolerance"]
    h = standing()
    speed, warned_at, faulted_at = 0.2, None, None
    for step in list(range(100))[1:]:
        now = step * 0.1
        h.observe_odom(x=speed * now, y=0.0, yaw=0.0)
        if warned_at is None and h.report(now)["level"] == "uncertain":
            warned_at = now
        if faulted_at is None and h.check(now):
            faulted_at = now
    error_at_warning = speed * warned_at
    assert error_at_warning < tolerance, "the pose is already wrong when the flag rises"
    assert warned_at < faulted_at and faulted_at >= STALE_S
    assert warned_at < 1.0  # under a second at 0.2 m/s


def test_a_normal_recorded_drive_never_raises_the_warning():
    """The rule limits come from this drive, so this is a regression check on them, not an independent test.
    3 legs, 7.4 + 12.4 + 5.0 m, replayed as recorded (fixtures/localization_normal_drive.json)."""
    rows = json.loads(FIXTURE.read_text())["rows"]
    h = LocalizationHealth()
    seen, peak, levels = None, 0.0, set()
    for t, ox, oy, oyaw, count, ax, ay, ayaw, vx, vy, vyaw in rows:
        h.observe_odom(x=ox, y=oy, yaw=oyaw)
        if count != seen:
            seen = count
            h.observe_amcl(t, ax, ay, ayaw, vx, vy, vyaw)
        assert h.check(t) == ""
        report = h.report(t)
        levels.add(report["level"])
        peak = max(peak, report["uncertainty_m_rad"][0] if report["uncertainty_m_rad"] else 0.0)
    assert levels == {"ok"}
    assert peak < WARN_M
