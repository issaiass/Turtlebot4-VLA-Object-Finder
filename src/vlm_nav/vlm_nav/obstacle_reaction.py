"""How the robot reacted to a moving obstacle on its route (plan 30-D.2). No ROS: it reads the recorded samples.

A sample is {"t", "v", "x", "y", "monitor"}: seconds since the goal was sent, speed in m/s, map position, and the
collision monitor's action ("do_nothing", "approach", "stop", ...). The end of the drive is left out: the robot
slows by itself when it nears its goal, and that is not a reaction to the obstacle.
"""
WARM_UP_S = 3.0  # the robot is still speeding up
END_ZONE_M = 1.2  # within this distance of the goal the robot slows down by itself
STOPPED_MPS = 0.05
RESUMED_FRACTION = 0.9  # of the cruise speed
SLOW_FRACTION = 0.5


def judge(samples, goal, reached):
    """What happened: reacted (slowed or stopped), stopped_s, resumed, reached, and the monitor actions seen."""
    cruise = max((s["v"] for s in samples), default=0.0)
    drive = [s for s in samples if s["t"] > WARM_UP_S and _far(s, goal)]
    slow = [s for s in drive if s["v"] < SLOW_FRACTION * cruise]
    stopped = [s for s in drive if s["v"] < STOPPED_MPS]
    reacted = bool(slow)
    resumed = False
    if reacted:
        last = slow[-1]["t"]
        resumed = any(s["t"] > last and s["v"] >= RESUMED_FRACTION * cruise for s in drive)
    period = _period(samples)
    return {
        "reacted": reacted,
        "stopped_s": round(len(stopped) * period, ndigits=1),
        "slowed_s": round(len(slow) * period, ndigits=1),
        "resumed": resumed,
        "reached": bool(reached),
        "monitor_actions": sorted({s["monitor"] for s in drive if s["monitor"] != "do_nothing"}),
        "cruise_mps": cruise,
    }


def _far(sample, goal):
    return ((sample["x"] - goal[0]) ** 2 + (sample["y"] - goal[1]) ** 2) ** 0.5 > END_ZONE_M


def _period(samples):
    if len(samples) < 2:
        return 0.0
    return (samples[-1]["t"] - samples[0]["t"]) / (len(samples) - 1)
