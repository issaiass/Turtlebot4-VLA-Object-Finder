"""The gateway lease (docs/watchdog_design.md, layer 2). Pure logic, no ROS import.

While an agent run is active the gateway renews a lease on the agent bridge. When it is not renewed in time, the
bridge stops the robot as the operator's Stop would: the gateway, or the way to it, may be gone.
"""

import threading
import time

LEASE_S = 3.0  # without a renewal for this long the robot is stopped
RENEW_S = 1.0  # how often the gateway renews: two renewals may be lost
LONGEST_LEASE_S = 60.0


class Lease:
    """Inactive until `start`. `check`, called often, calls `on_expire` once when the lease ran out."""

    def __init__(self, on_expire, clock=time.monotonic):
        self._on_expire = on_expire
        self._clock = clock
        self._lock = threading.Lock()
        self._seconds = None
        self._until = None
        self._expired = False

    def start(self, seconds):
        with self._lock:
            self._seconds = float(seconds)
            self._until = self._clock() + self._seconds
            self._expired = False

    def renew(self):
        """Extend a running lease. True when it ran out earlier: an expired lease is not revived."""
        self.check()  # a renewal that arrives too late must not hide the gap
        with self._lock:
            if self._until is not None:
                self._until = self._clock() + self._seconds
            return self._expired

    def end(self):
        """End the lease. True when it ran out before this."""
        self.check()
        with self._lock:
            self._until = None
            return self._expired

    def check(self):
        with self._lock:
            if self._until is None or self._clock() < self._until:
                return
            self._until, self._expired = None, True
        self._on_expire()
