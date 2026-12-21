"""The operating envelope of the agent (plan section 28, task 28-G.3): what it may do, where, how fast, how long.

One file (vlm_nav_bringup/config/envelope.yaml) is read when the agent starts. A missing or invalid file, a zone
outside the area, or a Nav2 speed above the envelope stops the agent from running. Pure logic, no ROS imports.
"""

import math
from dataclasses import dataclass
from pathlib import Path

import yaml

from vlm_nav.agent_actions import ACTIONS
from vlm_nav.controllers import cruise_speed, turn_speed

VERSION = 1
REQUIRED_ACTIONS = frozenset({"look", "ask_user", "finish", "stop"})  # without these a mission cannot end safely
# The approved limits of docs/agent_limits.md. An envelope may tighten them, never raise them.
CEILINGS = {"max_steps": 40, "max_seconds": 2400, "search_seconds": 180, "repeat_limit": 3, "corrections": 2}
MAX_LINEAR_MPS = 0.31  # the TurtleBot 4's top speed in safe mode
MAX_ANGULAR_RPS = 1.9
MAX_BACK_OUT_MPS = 0.1
# The simulated base's own acceleration limits, measured on 2026-12-08 (docs/identification.md, task 32-I): 0.38 m/s^2
# and 0.58 rad/s^2, against the 0.4 and 0.6 set in the robot model. Nav2 may not ask the base for more than it gives.
MAX_LINEAR_ACCEL = 0.4
MAX_ANGULAR_ACCEL = 0.6
KEYS = {
    "version": None,
    "zones": None,
    "area": ("x_min", "x_max", "y_min", "y_max"),
    "speed": ("max_linear_mps", "max_angular_rps", "back_out_mps"),
    "acceleration": ("max_linear_mps2", "max_angular_rps2"),
    "actions": None,
    "limits": tuple(CEILINGS),
}


class EnvelopeError(ValueError):
    """The envelope is missing or invalid, or the robot's configuration does not fit inside it."""


@dataclass(frozen=True)
class Envelope:
    zones: tuple
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    max_linear_mps: float
    max_angular_rps: float
    back_out_mps: float
    max_linear_mps2: float
    max_angular_rps2: float
    actions: tuple
    max_steps: int
    max_seconds: float
    search_seconds: float
    repeat_limit: int
    corrections: int

    def inside(self, x, y):
        return self.x_min <= x <= self.x_max and self.y_min <= y <= self.y_max

    def to_dict(self):
        """The same shape as the file, so that parse() reads it back."""
        data = {"version": VERSION, "zones": list(self.zones), "actions": list(self.actions)}
        for section in ("area", "speed", "acceleration", "limits"):
            data[section] = {key: getattr(self, key) for key in KEYS[section]}
        return data

    def check_zones(self, zone_poses):
        """Every zone of the envelope must exist and lie inside the area."""
        for name in self.zones:
            if name not in zone_poses:
                raise EnvelopeError(f'zone "{name}" of the envelope is not in the zones file')
            x, y = zone_poses[name]
            if not self.inside(x, y):
                raise EnvelopeError(f'zone "{name}" at ({x}, {y}) is outside the envelope area')

    def check_nav2(self, params):
        """Every speed Nav2 is configured with must be within the envelope. `params` is the loaded nav2.yaml."""

        def read(*path):
            value = params
            for key in path:
                if not isinstance(value, dict) or key not in value:
                    raise EnvelopeError("Nav2 setting not found: " + ".".join(path))
                value = value[key]
            return value

        follow = ("controller_server", "ros__parameters", "FollowPath")
        smoother = ("velocity_smoother", "ros__parameters")
        block = read(*follow)  # the controller (plan 32-C): its cruise and turning speed, whichever it is
        try:
            linear = {"FollowPath cruise speed": cruise_speed(block)}
            turning = turn_speed(block)
        except KeyError as error:
            raise EnvelopeError(f"Nav2 setting not found: {error.args[0]}") from error
        angular = {
            "FollowPath turning speed": turning,
            "max_rotational_vel": read("behavior_server", "ros__parameters", "max_rotational_vel"),
        }
        for bound in ("max_velocity", "min_velocity"):
            x, _y, turn = read(*smoother, bound)
            linear[f"velocity_smoother {bound}"] = x
            angular[f"velocity_smoother {bound}"] = turn
        for speeds, limit, unit in ((linear, self.max_linear_mps, "m/s"), (angular, self.max_angular_rps, "rad/s")):
            for name, value in speeds.items():
                if abs(value) > limit:
                    raise EnvelopeError(f"Nav2 {name} is {value} {unit}, above the envelope limit {limit} {unit}")
        # The base limits how fast its speed can rise in the positive direction, which is also how fast a negative
        # speed can fall. The smoother's acceleration, and its deceleration of turns (which run both ways), must fit.
        accel_x, _ay, accel_turn = read(*smoother, "max_accel")
        _dx, _dy, decel_turn = read(*smoother, "max_decel")
        for name, value, limit, unit in (
            ("velocity_smoother max_accel (linear)", accel_x, self.max_linear_mps2, "m/s^2"),
            ("velocity_smoother max_accel (angular)", accel_turn, self.max_angular_rps2, "rad/s^2"),
            ("velocity_smoother max_decel (angular)", decel_turn, self.max_angular_rps2, "rad/s^2"),
        ):
            if abs(value) > limit:
                raise EnvelopeError(f"Nav2 {name} is {value} {unit}, above the envelope limit {limit} {unit}")


def _number(value, name, low, high, whole=False):
    kinds = int if whole else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds) or not math.isfinite(value):
        raise EnvelopeError(f"{name} must be a {'whole ' if whole else ''}number")
    if not low <= value <= high:
        raise EnvelopeError(f"{name} is {value}; it must be from {low} to {high}")
    return value


def _exact_keys(data, expected, name):
    if not isinstance(data, dict):
        raise EnvelopeError(f"{name} must be a mapping")
    missing, extra = sorted(set(expected) - set(data)), sorted(str(key) for key in set(data) - set(expected))
    if missing or extra:
        raise EnvelopeError(f"{name}: missing {missing}, unknown {extra}")


def _names(value, name):
    if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
        raise EnvelopeError(f"{name} must be a list of names")
    if len(set(value)) != len(value):
        raise EnvelopeError(f"{name} has a repeated name")
    return tuple(value)


def parse(data):
    """Validate the content of an envelope file and return the Envelope."""
    _exact_keys(data, KEYS, "envelope")
    for section, keys in KEYS.items():
        if keys is not None:
            _exact_keys(data[section], keys, section)
    if data["version"] != VERSION:
        raise EnvelopeError(f"version must be {VERSION}")
    actions = _names(data["actions"], "actions")
    unknown = sorted(set(actions) - set(ACTIONS))
    if unknown:
        raise EnvelopeError(f"unknown actions: {unknown}")
    if not REQUIRED_ACTIONS <= set(actions):
        raise EnvelopeError(f"actions must include {sorted(REQUIRED_ACTIONS)}")
    area = {key: _number(data["area"][key], key, low=-1000, high=1000) for key in KEYS["area"]}
    if not (area["x_min"] < area["x_max"] and area["y_min"] < area["y_max"]):
        raise EnvelopeError("area is empty")
    speed = {
        key: _number(data["speed"][key], key, low=0.01, high=high)
        for key, high in zip(KEYS["speed"], (MAX_LINEAR_MPS, MAX_ANGULAR_RPS, MAX_BACK_OUT_MPS))
    }
    accel = {
        key: _number(data["acceleration"][key], key, low=0.01, high=high)
        for key, high in zip(KEYS["acceleration"], (MAX_LINEAR_ACCEL, MAX_ANGULAR_ACCEL))
    }
    limits = {
        "max_steps": _number(data["limits"]["max_steps"], "max_steps", low=1, high=CEILINGS["max_steps"], whole=True),
        "repeat_limit": _number(
            data["limits"]["repeat_limit"], "repeat_limit", low=1, high=CEILINGS["repeat_limit"], whole=True
        ),
        "corrections": _number(
            data["limits"]["corrections"], "corrections", low=0, high=CEILINGS["corrections"], whole=True
        ),
    }
    for key in ("max_seconds", "search_seconds"):
        limits[key] = _number(data["limits"][key], key, low=1, high=CEILINGS[key])
    return Envelope(zones=_names(data["zones"], "zones"), actions=actions, **area, **speed, **accel, **limits)


def load(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
        data = yaml.safe_load(text)
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise EnvelopeError(f"cannot read the envelope {path}: {error}") from error
    return parse(data)


def load_checked(envelope_path, zone_poses, nav2_path=None):
    """The envelope, checked against the zones and, when given, the Nav2 parameter file."""
    envelope = load(envelope_path)
    envelope.check_zones(zone_poses)
    if nav2_path is not None:
        try:
            params = yaml.safe_load(Path(nav2_path).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, yaml.YAMLError) as error:
            raise EnvelopeError(f"cannot read the Nav2 parameters {nav2_path}: {error}") from error
        envelope.check_nav2(params)
    return envelope
