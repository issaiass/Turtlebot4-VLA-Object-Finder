"""The time limit of one search action (plan section 28, task 28-G.1; value in docs/agent_limits.md).

A search action is one `look` (turning, and any drive made for a better view) or one `search_step` (the drive
to the next viewpoint). The agent loop starts the limit and ends it; the robot executor, which runs the motion,
asks it how much time is left and cancels a drive or turn that would run past it. Pure logic, no ROS imports.
"""

import math
import threading
import time

SEARCH_SECONDS = 180.0


class SearchDeadline:
    """The deadline of the running search action. Without a running search nothing is limited."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._until = None
        self._reached = False

    def start(self, seconds):
        with self._lock:
            self._until = self._clock() + float(seconds)
            self._reached = False

    def end(self):
        """Lift the limit. True when it was reached while the search ran."""
        with self._lock:
            reached = self._reached or (self._until is not None and self._clock() >= self._until)
            self._until, self._reached = None, False
            return reached

    def remaining(self):
        """Seconds left, never below zero; infinity without a running search."""
        with self._lock:
            if self._until is None:
                return math.inf
            left = self._until - self._clock()
            return left if left > 0.0 else 0.0

    def expired(self):
        with self._lock:
            if self._until is None or self._clock() < self._until:
                return False
            self._reached = True
            return True
