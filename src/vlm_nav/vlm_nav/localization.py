"""Localization health (plan tasks 30-L.1 and 30-L.2, docs/localization_health.md). No ROS import.

The robot drives on the map pose that AMCL gives. This monitor checks AMCL against the wheel odometry and flags a
fault when they disagree. The stall found on 2026-12-10 is the case it is built for: AMCL stopped publishing while
the robot moved on, and the stop check had to rely on a stale pose.

Uncertainty (plan tasks 33-U.1 and 33-U.2, docs/localization_uncertainty.md): one number says how far the pose in
use may be from the truth. It is AMCL's own spread combined with how far the robot has moved since AMCL last
updated: `hypot(spread, moved)` in metres, and the same for heading. It has three levels: ok, uncertain (a warning
that clears by itself) and lost (the spread rule, a latched fault).

Three rules, with the limits set from the measurements in docs/localization_health.md:
- stale: AMCL has not published for STALE_S while the odometry moved at least MOVED_M or turned TURNED_RAD since
  that update;
- jump: AMCL moved more than JUMP_M between two updates CONSECUTIVE_S apart while the odometry moved less than
  JUMP_ODOM_M;
- spread: the uncertainty above passes SPREAD_M (position) or YAW_SPREAD_RAD (heading). It used to be AMCL's
  covariance alone.

A fault latches. Motion is refused while it is set. The operator's position confirmation clears it, and the baselines
restart from now, so a fault that is still there trips again within STALE_S.
"""

import math
import threading

STALE_S = 2.0
MOVED_M = 0.2
TURNED_RAD = 0.3
CONSECUTIVE_S = 2.0
JUMP_M = 0.5
JUMP_ODOM_M = 0.1
SPREAD_M = 1.0
YAW_SPREAD_RAD = 0.5
# The warning level (33-U), from 3 live legs on 2026-12-12 (1697 samples). In normal driving the robot moved at most
# 0.071 m and turned at most 0.117 rad between two AMCL updates, and the combined position value peaked at 0.287 m.
# The limits are about twice the gaps and 1.4 times the peak value.
WARN_M = 0.4
WARN_GAP_M = 0.15  # below the 0.25 m goal tolerance: the warning comes before the pose in use is wrong
WARN_TURN_RAD = 0.25
OK, UNCERTAIN, LOST = "ok", "uncertain", "lost"


def _wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def _root(variance):
    return math.sqrt(variance) if variance > 0.0 else 0.0


class LocalizationHealth:
    """Thread-safe: the odometry and AMCL callbacks, and the mission thread, all use it."""

    def __init__(self):
        self._lock = threading.Lock()
        self.fault = ""
        self._amcl = None  # (time, x, y, yaw) of the last AMCL update
        self._amcl_odom = None  # (x, y, yaw) of the odometry at that update
        self._odom = None  # (x, y, yaw) of the latest odometry
        self._spread = None  # (position metres, heading radians) from AMCL's covariance

    def observe_odom(self, x, y, yaw):
        with self._lock:
            self._odom = (x, y, yaw)
            if self._amcl is not None and self._amcl_odom is None:
                self._amcl_odom = self._odom  # AMCL's latched pose came first: the first odometry is its baseline

    def observe_amcl(self, now, x, y, yaw, var_x, var_y, var_yaw):
        with self._lock:
            self._spread = (_root(var_x + var_y), _root(var_yaw))
            if self._amcl is not None and self._amcl_odom is not None and self._odom is not None and not self.fault:
                previous_time, previous_x, previous_y, _ = self._amcl
                if now - previous_time <= CONSECUTIVE_S:
                    jump = math.hypot(x - previous_x, y - previous_y)
                    odom_moved = math.hypot(self._odom[0] - self._amcl_odom[0], self._odom[1] - self._amcl_odom[1])
                    if jump > JUMP_M and odom_moved < JUMP_ODOM_M:
                        self.fault = f"AMCL jumped {jump:.2f} m while the odometry moved {odom_moved:.2f} m"
            self._amcl = (now, x, y, yaw)
            self._amcl_odom = self._odom

    def _uncertainty(self):
        """(position metres, heading radians, moved since AMCL's update, turned since it). Call with the lock held."""
        if self._spread is None or self._odom is None or self._amcl_odom is None:
            return None
        moved = math.hypot(self._odom[0] - self._amcl_odom[0], self._odom[1] - self._amcl_odom[1])
        turned = abs(_wrap(self._odom[2] - self._amcl_odom[2]))
        return math.hypot(self._spread[0], moved), math.hypot(self._spread[1], turned), moved, turned

    def uncertainty(self):
        """(position metres, heading radians) of the pose in use, or None before AMCL and the odometry have both run."""
        with self._lock:
            found = self._uncertainty()
            return None if found is None else (found[0], found[1])

    def _level(self):
        if self.fault:
            return LOST
        found = self._uncertainty()
        if found is None:
            return OK
        position, heading, moved, turned = found
        if position > WARN_M or moved > WARN_GAP_M or turned > WARN_TURN_RAD:
            return UNCERTAIN
        return OK

    def check(self, now):
        """The fault reason, or '' while the localization is trusted. Latches once set."""
        with self._lock:
            if self.fault:
                return self.fault
            if self._odom is None:
                return ""  # no odometry yet: nothing to compare with
            if self._amcl is None:
                return "no AMCL pose yet while the odometry runs"  # not latched: it clears when AMCL starts
            if self._amcl_odom is None:
                return ""  # unreachable while observe_odom sets the baseline; never subtract from None
            silent = now - self._amcl[0]
            moved = math.hypot(self._odom[0] - self._amcl_odom[0], self._odom[1] - self._amcl_odom[1])
            turned = abs(_wrap(self._odom[2] - self._amcl_odom[2]))
            if silent > STALE_S and (moved > MOVED_M or turned > TURNED_RAD):
                self.fault = (
                    f"AMCL has not updated for {silent:.1f} s while the robot moved {moved:.2f} m "
                    f"and turned {math.degrees(turned):.0f} degrees"
                )
                return self.fault
            xy, yaw = self._uncertainty()[:2]
            if xy > SPREAD_M or yaw > YAW_SPREAD_RAD:
                self.fault = (f"the pose is uncertain: {xy:.2f} m and {yaw:.2f} rad "
                              "(AMCL spread plus motion since its update)")
            return self.fault

    def verdict(self, clock, pause, wait_s=STALE_S + 0.5):
        """After a failed goal: AMCL may still be catching up, so give the stale rule `wait_s` to decide.

        `clock` and `pause` are injected so the rule can be tested without waiting."""
        deadline = clock() + wait_s
        while True:
            fault = self.check(clock())
            if fault or clock() > deadline:
                return fault
            pause(0.1)

    def acknowledge(self, now):
        """The operator confirmed the position: clear the fault and restart the baselines from now."""
        with self._lock:
            self.fault = ""
            if self._amcl is not None and self._odom is not None:
                self._amcl = (now, self._amcl[1], self._amcl[2], self._amcl[3])
                self._amcl_odom = self._odom

    def report(self, now):
        with self._lock:
            age = None if self._amcl is None else round(now - self._amcl[0], ndigits=2)
            spread = None
            if self._spread is not None:
                spread = [round(self._spread[0], ndigits=3), round(self._spread[1], ndigits=3)]
            found = self._uncertainty()
            uncertainty = None if found is None else [round(found[0], ndigits=3), round(found[1], ndigits=3)]
            return {"healthy": not self.fault, "fault": self.fault, "amcl_age_s": age, "spread_m_rad": spread,
                    "uncertainty_m_rad": uncertainty, "level": self._level()}
