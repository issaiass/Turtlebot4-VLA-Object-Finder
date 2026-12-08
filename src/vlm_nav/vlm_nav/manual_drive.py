"""Manual drive with a deadman (plan task 32-D; design in docs/manual_drive_design.md). Pure logic, no ROS import.

The robot drives by hand only after the operator took over, and only while heartbeats keep arriving. Each heartbeat
carries the wanted speed as a share of the cap (-1 to 1). `command` is asked every control tick and gives the velocity
to publish now: zero when the heartbeat is older than `heartbeat_s`, when control was not taken, or when the lidar
sees something close in the direction of travel. The caps are small on purpose; nothing here plans a path.
"""
import math
import threading
import time

MAX_LINEAR_MPS = 0.15
MAX_ANGULAR_RPS = 0.5
HEARTBEAT_S = 0.5  # no heartbeat for this long and the robot stops
IDLE_S = 120.0  # no heartbeat for this long and the takeover ends by itself
STOP_RANGE_M = 0.35  # no motion toward something the lidar sees this close


class ManualDrive:
    """The takeover state and the deadman. Thread-safe: the bridge writes it, the control timer reads it."""

    def __init__(
        self, clock=time.monotonic, max_linear=MAX_LINEAR_MPS, max_angular=MAX_ANGULAR_RPS,
        heartbeat_s=HEARTBEAT_S, idle_s=IDLE_S, stop_range=STOP_RANGE_M,
    ):
        self.clock = clock
        self.max_linear, self.max_angular = max_linear, max_angular
        self.heartbeat_s, self.idle_s, self.stop_range = heartbeat_s, idle_s, stop_range
        self._lock = threading.Lock()
        self._active = False
        self._wanted = (0.0, 0.0)
        self._beat = None
        self._ended = None  # why the last takeover ended

    @property
    def active(self):
        with self._lock:
            return self._active

    def start(self):
        """The operator took over. No velocity is wanted until the first heartbeat."""
        with self._lock:
            self._active = True
            self._wanted = (0.0, 0.0)
            self._beat = self.clock()
            self._ended = None

    def end(self, reason="operator"):
        """Control returns to the system. The next command is zero. True when a takeover was active."""
        with self._lock:
            was = self._active
            self._active = False
            self._wanted = (0.0, 0.0)
            self._ended = reason if was else self._ended
            return was

    def beat(self, linear, angular):
        """A heartbeat with the wanted speeds as shares of the caps. Raises ValueError for anything not in -1..1."""
        for value in (linear, angular):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                    or not -1.0 <= value <= 1.0:
                raise ValueError("linear and angular must be numbers from -1 to 1.")
        with self._lock:
            if not self._active:
                raise PermissionError("Take over first.")
            self._wanted = (float(linear), float(angular))
            self._beat = self.clock()

    def command(self, front_min=None, rear_min=None):
        """(linear m/s, angular rad/s) to publish now. `front_min` and `rear_min` are the lidar's nearest returns in
        metres (None: unknown, which blocks motion in that direction)."""
        with self._lock:
            if not self._active:
                return 0.0, 0.0
            age = self.clock() - self._beat
            if age > self.idle_s:
                self._active, self._wanted, self._ended = False, (0.0, 0.0), "idle"
                return 0.0, 0.0
            if age > self.heartbeat_s:
                return 0.0, 0.0
            linear, angular = self._wanted[0] * self.max_linear, self._wanted[1] * self.max_angular
        if linear > 0 and not (front_min is not None and front_min > self.stop_range):
            linear = 0.0
        if linear < 0 and not (rear_min is not None and rear_min > self.stop_range):
            linear = 0.0
        return linear, angular

    def state(self):
        with self._lock:
            return {"active": self._active, "ended": self._ended, "max_linear": self.max_linear,
                    "max_angular": self.max_angular, "heartbeat_s": self.heartbeat_s, "idle_s": self.idle_s}
