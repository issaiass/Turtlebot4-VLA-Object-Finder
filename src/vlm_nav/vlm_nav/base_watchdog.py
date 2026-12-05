"""Base command watchdog of the simulated robot (plan task 32-W.1, docs/watchdog_design.md).

The Gazebo drive plugin keeps the last velocity it was given. This node runs in the simulation container, stands in
for base firmware, and is the only publisher the base listens to: it relays /cmd_vel to /cmd_vel_base and sends zero
when a moving command is not followed by another in time. ROS is imported in `main` only.
"""

import sys
import threading
import time

TIMEOUT_S = 0.5  # normal commands arrive every 0.1 s; the longest gap measured before a drive was cut was 0.197 s
ZEROS_S = 1.0  # zero is repeated this long after a trip, so that one lost message does not leave the base moving
CHECK_S = 0.05
STILL = 1e-4  # a command smaller than this does not move the base


class CommandWatchdog:
    """The timing rule: trips once when the last command moved the base and nothing followed within `timeout`."""

    def __init__(self, timeout=TIMEOUT_S, zeros=ZEROS_S, clock=time.monotonic):
        self.timeout = timeout
        self.zeros = zeros
        self._clock = clock
        self._lock = threading.Lock()
        self._last = None  # time of the last command, while it moves the base
        self._tripped = None  # time of the trip, while zeros are being sent

    def command(self, *velocities):
        """Note one command; any non-zero component means it moves the base."""
        with self._lock:
            moving = any(abs(v) > STILL for v in velocities)
            self._last = self._clock() if moving else None
            self._tripped = None

    def check(self):
        """(send_zero, silence): whether to send zero now, and the seconds of silence when this call trips."""
        with self._lock:
            now = self._clock()
            if self._tripped is not None:
                return now - self._tripped < self.zeros, None
            if self._last is None or now - self._last <= self.timeout:
                return False, None
            silence, self._last, self._tripped = now - self._last, None, now
            return True, silence


def main(argv=None):
    import rclpy
    from geometry_msgs.msg import Twist
    from rclpy.clock import Clock, ClockType
    from std_msgs.msg import String

    rclpy.init(args=argv)
    node = rclpy.create_node("base_watchdog")
    watchdog = CommandWatchdog(timeout=node.declare_parameter("timeout_s", TIMEOUT_S).value)
    base = node.create_publisher(Twist, "/cmd_vel_base", qos_profile=10)
    events = node.create_publisher(String, "/vlm_nav/watchdog", qos_profile=10)

    def relay(message):
        linear, angular = message.linear, message.angular
        watchdog.command(linear.x, linear.y, linear.z, angular.x, angular.y, angular.z)
        base.publish(message)

    def check():
        send_zero, silence = watchdog.check()
        if send_zero:
            base.publish(Twist())
        if silence is not None:
            text = f"BASE_WATCHDOG: no velocity command for {silence:.2f} s while moving; the base is stopped"
            node.get_logger().warning(text)
            events.publish(String(data=text))

    node.create_subscription(Twist, "/cmd_vel", relay, qos_profile=10)
    # A steady clock: the rule must hold also when simulation time or the system clock stands still or jumps.
    node.create_timer(CHECK_S, check, clock=Clock(clock_type=ClockType.STEADY_TIME))
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
