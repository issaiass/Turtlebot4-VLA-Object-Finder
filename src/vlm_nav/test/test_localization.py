"""30-L.1 and 30-L.2: the localization health rules (docs/localization_health.md)."""

from vlm_nav.localization import LocalizationHealth

VAR = (0.04, 0.045, 0.058)  # the covariance AMCL reported while the robot stood still on 2026-12-10


def amcl(h, *, now, x, y, yaw=0.0, var=VAR):
    h.observe_amcl(now, x, y, yaw, *var)


def test_a_normal_drive_with_amcl_keeping_up_raises_nothing():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    for step in list(range(40))[1:]:  # 2 m in 5 cm steps, AMCL updating with each step
        h.observe_odom(x=step * 0.05, y=0.0, yaw=0.0)
        amcl(h, now=step * 0.1, x=step * 0.05, y=0.0)
        assert h.check(step * 0.1) == ""


def test_a_stalled_amcl_while_the_robot_moves_is_a_fault():
    """The 2026-12-10 stall: AMCL stopped publishing and the robot drove on."""
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.3, y=0.0, yaw=0.0)
    assert h.check(1.0) == ""  # silent for 1 s is still within the limit
    fault = h.check(3.0)
    assert "has not updated for 3.0 s" in fault and "moved 0.30 m" in fault


def test_a_silent_amcl_with_the_robot_still_is_not_a_fault():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.02, y=0.0, yaw=0.0)  # odometry drift, below the movement limit
    assert h.check(30.0) == ""


def test_a_turn_counts_as_movement_too():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.0, y=0.0, yaw=0.5)  # turned about 29 degrees on the spot
    assert "turned" in h.check(3.0)


def test_a_jump_without_odometry_motion_is_a_fault():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.05, y=0.0, yaw=0.0)
    amcl(h, now=0.5, x=1.0, y=0.0)  # 1 m jump while the odometry moved 5 cm
    assert h.check(0.6).startswith("AMCL jumped 1.00 m")


def test_a_jump_the_odometry_also_made_is_not_a_fault():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=1.0, y=0.0, yaw=0.0)
    amcl(h, now=0.5, x=1.0, y=0.0)
    assert h.check(0.6) == ""


def test_a_jump_after_a_long_gap_is_not_judged_as_a_jump():
    """After a silence the first update may legitimately differ; the stale rule covers the silence itself."""
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.02, y=0.0, yaw=0.0)
    amcl(h, now=10.0, x=1.0, y=0.0)
    assert h.check(10.1) == ""


def test_a_wide_covariance_is_a_fault_even_when_the_pose_is_still_consistent():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0, var=(0.6, 0.6, 0.058))  # sqrt(1.2) = 1.10 m
    assert "the pose is uncertain" in h.check(0.1)


def test_a_fault_latches_until_the_operator_acknowledges_it():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.3, y=0.0, yaw=0.0)
    fault = h.check(3.0)
    h.observe_odom(x=0.3, y=0.0, yaw=0.0)
    amcl(h, now=3.1, x=0.3, y=0.0)  # AMCL recovers on its own
    assert h.check(3.2) == fault  # still latched


def test_acknowledging_clears_the_fault_and_restarts_the_silence_clock():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.3, y=0.0, yaw=0.0)
    assert h.check(3.0)
    h.acknowledge(3.0)
    assert h.check(3.1) == ""  # the silence is counted from the acknowledgement
    h.observe_odom(x=0.6, y=0.0, yaw=0.0)
    assert h.check(5.5)  # still silent and moving: the fault comes back, so acknowledging does not hide it


def test_no_pose_before_amcl_refuses_without_latching():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    assert h.check(0.0) == "no AMCL pose yet while the odometry runs"
    amcl(h, now=1.0, x=0.0, y=0.0)
    assert h.check(1.1) == ""  # it cleared when AMCL started


def test_without_odometry_there_is_nothing_to_compare():
    h = LocalizationHealth()
    amcl(h, now=0.0, x=0.0, y=0.0)
    assert h.check(50.0) == ""


def test_the_report_gives_the_state_the_health_topic_publishes():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    report = h.report(now=0.5)
    assert report == {"healthy": True, "fault": "", "amcl_age_s": 0.5, "spread_m_rad": [0.292, 0.241],
                      "uncertainty_m_rad": [0.292, 0.241], "level": "ok"}


def test_a_failed_goal_waits_for_the_stale_rule_before_it_is_called_a_navigation_failure():
    """Live (2026-12-10): the goal failed about a second after AMCL stopped; the stale rule needs STALE_S."""
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    h.observe_odom(x=0.5, y=0.0, yaw=0.0)  # the robot went on after AMCL stopped
    clock = [1.0]

    def pause(seconds):
        clock[0] += seconds

    fault = h.verdict(lambda: clock[0], pause)
    assert fault.startswith("AMCL has not updated for")
    assert clock[0] < 4.0  # decided once the silence passed STALE_S, not after the whole wait


def test_a_failed_goal_with_amcl_alive_is_a_navigation_failure_after_the_wait():
    h = LocalizationHealth()
    h.observe_odom(x=0.0, y=0.0, yaw=0.0)
    amcl(h, now=0.0, x=0.0, y=0.0)
    clock = [0.0]

    def pause(seconds):
        clock[0] += seconds
        h.observe_odom(x=0.0, y=0.0, yaw=0.0)
        amcl(h, now=clock[0], x=0.0, y=0.0)  # AMCL keeps publishing

    assert h.verdict(lambda: clock[0], pause) == ""


def test_the_latched_amcl_pose_arriving_before_any_odometry_is_not_a_crash():
    """After a restart AMCL's latched pose can come first; the first odometry then becomes the baseline."""
    h = LocalizationHealth()
    amcl(h, now=0.0, x=0.0, y=0.0)
    assert h.check(0.1) == ""  # no odometry yet
    h.observe_odom(x=5.0, y=5.0, yaw=0.0)
    assert h.check(0.2) == ""  # the odometry's own origin is not a movement since the pose
    h.observe_odom(x=5.4, y=5.0, yaw=0.0)
    assert "moved 0.40 m" in h.check(3.0)  # and a later stall is still caught
