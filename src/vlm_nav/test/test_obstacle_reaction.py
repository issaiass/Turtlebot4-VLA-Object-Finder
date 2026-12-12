"""30-D.2: the rules that read a drive with a moving obstacle (src/vlm_nav/vlm_nav/obstacle_reaction.py)."""
from vlm_nav.obstacle_reaction import judge

GOAL = (10.0, 0.0)


def drive(speed_at):
    """A straight drive along x at 10 samples a second for 40 s; speed_at(t) gives the speed, the monitor follows it."""
    samples, x = [], 0.0
    for step in range(400):
        t = step * 0.1
        v = speed_at(t)
        x += v * 0.1
        monitor = "approach" if v < 0.05 and t > 3 else "do_nothing"
        samples.append({"t": t, "v": v, "x": x, "y": 0.0, "monitor": monitor})
    return samples


def test_a_stop_and_resume_is_a_reaction_that_resumed():
    result = judge(drive(lambda t: 0.0 if 10 <= t < 14 else (0.2 if t > 1 else 0.1)), GOAL, reached=True)
    assert result["reacted"] and result["resumed"] and result["reached"]
    assert 3.5 <= result["stopped_s"] <= 4.5 and result["monitor_actions"] == ["approach"]


def test_a_drive_that_never_slows_did_not_react():
    result = judge(drive(lambda t: 0.2), GOAL, reached=True)
    assert not result["reacted"] and result["stopped_s"] == 0.0 and not result["resumed"]


def test_a_stop_that_never_ends_has_not_resumed():
    result = judge(drive(lambda t: 0.0 if t >= 10 else 0.2), GOAL, reached=False)
    assert result["reacted"] and not result["resumed"] and not result["reached"]


def test_the_slowing_near_the_goal_is_not_a_reaction():
    samples = drive(lambda t: 0.2)
    for sample in samples:  # the robot crawls in the last metres by itself
        if sample["x"] > GOAL[0] - 1.0:
            sample["v"] = 0.02
    assert not judge(samples, GOAL, reached=True)["reacted"]


def test_the_start_up_is_not_a_reaction():
    assert not judge(drive(lambda t: 0.0 if t < 2 else 0.2), GOAL, reached=True)["reacted"]
