"""Whether the position the robot assumes after a start can be trusted (docs/watchdog_design.md). No ROS import.

Localization in simulation always begins at the home pose, which is where the simulation spawns the robot and where
its odometry reads zero. When the application restarts on its own, the robot may stand anywhere and still believe it
is at home. The first odometry message tells the two apart. An untrusted position stays untrusted until the operator
confirms it or the whole stack is restarted.
"""

import json
import math

CHECK = "start_position"  # the readiness check of this name
RADIUS_M = 0.3  # farther than this from the odometry origin, the assumed home pose is not trusted
TURN_RAD = 0.3  # the same for the heading


class StartPosition:
    """Decided once, from the first odometry pose. `required` is False where the start pose is not assumed."""

    def __init__(self, required, radius=RADIUS_M, turn=TURN_RAD):
        self.required = bool(required)
        self.radius = radius
        self.turn = turn
        self.moved_m = None
        self.turned_rad = None
        self.confirmed = False

    @property
    def observed(self):
        return self.moved_m is not None

    def observe(self, x, y, yaw):
        """The odometry pose now. Only the first call counts: it is where the robot stood when this start began."""
        if not self.observed:
            self.moved_m = math.hypot(x, y)
            self.turned_rad = abs(math.atan2(math.sin(yaw), math.cos(yaw)))

    @property
    def trusted(self):
        if not self.required or self.confirmed:
            return True
        return self.observed and self.moved_m <= self.radius and self.turned_rad <= self.turn

    def confirm(self):
        """The operator says the assumed position is right. False before any odometry: nothing to confirm yet."""
        if self.required and not self.observed:
            return False
        self.confirmed = True
        return True

    def reason(self):
        """Why the position is not trusted, for the operator; empty when it is."""
        if self.trusted:
            return ""
        if not self.observed:
            return "start position not checked yet: no odometry"
        return (
            f"start position unconfirmed: the application started with the robot {self.moved_m:.1f} m and "
            f"{math.degrees(self.turned_rad):.0f} degrees from its start pose, so its map position may be wrong"
        )

    def report(self):
        return {
            "trusted": self.trusted,
            "confirmed": self.confirmed,
            "moved_m": None if self.moved_m is None else round(self.moved_m, ndigits=2),
            "turned_deg": None if self.turned_rad is None else round(math.degrees(self.turned_rad)),
            "reason": self.reason(),
        }


def parse_report(status_json):
    """The start position part of the navigator's readiness reply. Raises OSError when it cannot be read."""
    try:
        report = json.loads(status_json)[CHECK]
        if not isinstance(report["trusted"], bool):
            raise ValueError("trusted is not true or false")
    except (KeyError, TypeError, ValueError) as error:
        raise OSError(f"the navigator gave no start position: {error}") from None
    return report
