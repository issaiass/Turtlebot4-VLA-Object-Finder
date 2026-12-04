"""Simulated warehouse for the agent (epic 2 test bed). No ROS, no model, no network.

Viewpoints are points on a plane. Objects are visible within SIGHT metres of a viewpoint and only
when their attributes include every attribute asked for. Some viewpoints can be blocked, so a move
fails the way a Nav2 goal can fail. The agent uses this world through the same action names as the
real robot, so the loop is tested before any robot motion.
"""

import math
import random
from dataclasses import dataclass, field

SIGHT = 2.5


@dataclass
class WorldObject:
    """An object in the simulated world: label, position, and attributes."""

    label: str
    x: float
    y: float
    attributes: frozenset = frozenset()


@dataclass
class MockWorld:
    """Simulated warehouse: zones, search viewpoints, objects, and blocked points."""

    zones: dict  # zone name -> (x, y)
    viewpoints: list  # candidate search points (x, y)
    objects: list = field(default_factory=list)
    blocked: set = field(default_factory=set)  # points that cannot be reached
    home: tuple = (0.0, 0.0)

    def visible(self, pose, label, attributes):
        """Objects with this label and attributes within SIGHT metres of the pose."""
        found = []
        for obj in self.objects:
            if obj.label != label or not set(attributes) <= obj.attributes:
                continue
            if math.hypot(obj.x - pose[0], obj.y - pose[1]) <= SIGHT:
                found.append({"label": obj.label, "x": obj.x, "y": obj.y, "attributes": sorted(obj.attributes)})
        return found


class WorldExecutor:
    """Implements the executor interface the agent loop needs, on top of a MockWorld."""

    def __init__(self, world, start, decide, seed=0):
        self.world = world
        self.pose = tuple(start)
        self.decide_fn = decide  # callable(prompt) -> model text (scripted in tests)
        self.rng = random.Random(seed)
        self.visited = set()
        self.stop_flag = False
        self.trail = []

    # --- model -----------------------------------------------------------
    def decide(self, prompt):
        """Model stand-in for tests: returns the scripted answer for the prompt."""
        return self.decide_fn(prompt)

    # --- stop ------------------------------------------------------------
    def request_stop(self):
        """Ask the running mission to stop at its next step."""
        self.stop_flag = True

    def stop_requested(self):
        """True after request_stop."""
        return self.stop_flag

    def clear_stop(self):
        """Clear the stop request so a paused mission can resume."""
        self.stop_flag = False

    # --- actions -----------------------------------------------------------
    def _move(self, target):
        if tuple(target) in self.world.blocked:
            return False
        self.pose = tuple(target)
        self.trail.append(self.pose)
        self.visited.add(self.pose)
        return True

    def look(self, label, attributes):
        """Objects in view from the current pose."""
        return self.world.visible(self.pose, label, attributes)

    def scan(self, queries):
        """Look for every (label, attributes) query. The mock has no camera heading, so one look sees all around."""
        return {(label, attributes): self.look(label, list(attributes)) for label, attributes in queries}

    def zone(self, name):
        """Position of a named zone, or None."""
        return self.world.zones.get(name)

    def navigate(self, target):
        """Move to the target if it is not blocked. Returns False for a blocked target."""
        return self._move(target)

    def search_step(self, strategy, visited_points):
        """Next viewpoint: greedy = nearest unvisited, random = any unvisited. None when exhausted."""
        candidates = [
            p
            for p in self.world.viewpoints
            if p not in visited_points and p not in self.world.blocked and p != self.pose
        ]
        if not candidates:
            return None
        if strategy == "random":
            return self.rng.choice(candidates)
        return min(candidates, key=lambda p: math.hypot(p[0] - self.pose[0], p[1] - self.pose[1]))

    def rotate(self, degrees):
        """Turn in place (always succeeds in the mock)."""
        return True

    def go_home(self):
        """Move to the home point."""
        return self._move(self.world.home)
