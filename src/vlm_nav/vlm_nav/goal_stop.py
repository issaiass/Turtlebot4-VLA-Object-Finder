"""Holding a Nav2 goal so that an operator stop cannot miss it (plan task 28-G.4). Pure logic, no ROS imports.

A stop cancels the goal the robot executor holds. A stop that arrived while a goal was still being accepted
found nothing to cancel, and the goal then ran on. So the stop flag is read again once the goal is held: the stop
request sets the flag before it looks for a goal, and one of the two therefore always cancels it.
"""

CANCEL_WAIT_S = 10.0


def hold_goal(owner, handle):
    """Keep an accepted goal as the one a stop cancels, and cancel it now if a stop is already requested.

    `owner` is the robot executor: it has `_lock`, `_goal`, `_stop`, and `_wait_for(future, timeout)`.
    """
    with owner._lock:
        owner._goal = handle
    if owner._stop:
        owner._wait_for(handle.cancel_goal_async(), timeout=CANCEL_WAIT_S)
