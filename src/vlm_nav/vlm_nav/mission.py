"""Mission model: states, stops, typed tool contracts, and the event log (plan epics 1 and 7).

Everything here is pure Python with no ROS import, so it is unit-tested without a robot.
The navigator and the web bridge use it to run missions and to stream events.
"""

import enum
import itertools
import re
import threading
import time
from dataclasses import dataclass, field

from vlm_nav.reasons import RejectedInput, TOOL_ARG_INVALID, TOOL_ARG_OUT_OF_BOUNDS, TOOL_UNKNOWN, MISSION_STATE_INVALID


class State(str, enum.Enum):
    """Mission states. TERMINAL states accept no further change."""

    PENDING = "pending"
    PLANNING = "planning"
    APPROVING = "approving"
    RUNNING = "running"
    PAUSED = "paused"
    REPORTING = "reporting"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL = frozenset({State.DONE, State.FAILED, State.CANCELLED})

# Normal flow. `stop` is handled separately: it pauses any active state (plan: stop never discards).
TRANSITIONS = {
    State.PENDING: {State.PLANNING, State.CANCELLED},
    State.PLANNING: {State.APPROVING, State.FAILED, State.CANCELLED},
    State.APPROVING: {State.RUNNING, State.PLANNING, State.CANCELLED},
    State.RUNNING: {State.REPORTING, State.FAILED, State.CANCELLED, State.PAUSED},  # PAUSED: agent asks the operator
    State.PAUSED: {State.RUNNING, State.CANCELLED},
    State.REPORTING: {State.DONE, State.FAILED},
}
STOPPABLE = frozenset({State.PLANNING, State.APPROVING, State.RUNNING})


def transition(current, target):
    """Return `target` if the move is allowed, else raise RejectedInput."""
    current, target = State(current), State(target)
    if current in TERMINAL:
        raise RejectedInput(MISSION_STATE_INVALID, f"Mission is {current.value}; no further changes.")
    if target in TRANSITIONS.get(current, set()):
        return target
    raise RejectedInput(MISSION_STATE_INVALID, f"Cannot move from {current.value} to {target.value}.")


def stop_mission(current):
    """`stop` is always available while a mission is active: it pauses, it does not discard."""
    current = State(current)
    if current in STOPPABLE:
        return State.PAUSED
    if current is State.PAUSED:
        return State.PAUSED
    raise RejectedInput(MISSION_STATE_INVALID, f"Nothing to stop: mission is {current.value}.")


# Each stop runs these checks in order (plan section 4, step 6).
STOP_CHECKS = ("navigate", "stop", "detect", "photo", "classify")

MAX_LABELS = 8
MAX_LABEL_LEN = 40
_LABEL = re.compile(r"^[a-z][a-z ]{0,%d}$" % (MAX_LABEL_LEN - 1))


def _labels(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_LABELS:
        raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f"labels must be a list of 1 to {MAX_LABELS} items.")
    for label in value:
        if not isinstance(label, str) or not _LABEL.match(label):
            raise RejectedInput(
                TOOL_ARG_INVALID, "each label must be lower-case letters and spaces, up to 40 characters."
            )
    return list(value)


def _stop_id(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise RejectedInput(TOOL_ARG_INVALID, "stop_id must be an integer.")
    if value < 0:
        raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, "stop_id must not be negative.")
    return value


def _zones(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 32:
        raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, "zones must be a list of 1 to 32 names.")
    for zone in value:
        if not isinstance(zone, str) or not 1 <= len(zone) <= 60:
            raise RejectedInput(TOOL_ARG_INVALID, "each zone name must be 1 to 60 characters.")
    return list(value)


# Typed tool contracts: name -> {argument: validator}. Every argument is required.
TOOLS = {
    "plan_route": {"zones": _zones},
    "navigate_to": {"stop_id": _stop_id},
    "detect": {"labels": _labels},
    "classify": {"labels": _labels},
    "photo": {},
    "stop": {},
    "go_home": {},
    "report": {},
}


def validate_tool_call(name, args):
    """Return the validated argument dict for a tool call, or raise RejectedInput."""
    if name not in TOOLS:
        raise RejectedInput(TOOL_UNKNOWN, f'Tool "{name}" is not available.')
    if not isinstance(args, dict):
        raise RejectedInput(TOOL_ARG_INVALID, "Tool arguments must be a JSON object.")
    contract = TOOLS[name]
    extra = set(args) - set(contract)
    if extra:
        raise RejectedInput(TOOL_ARG_INVALID, f'Unexpected arguments: {", ".join(sorted(extra))}.')
    missing = set(contract) - set(args)
    if missing:
        raise RejectedInput(TOOL_ARG_INVALID, f'Missing arguments: {", ".join(sorted(missing))}.')
    return {key: validator(args[key]) for key, validator in contract.items()}


@dataclass
class Event:
    """One entry in a mission event log, with a sequence number for resuming a stream."""

    mission_id: str
    seq: int
    type: str
    payload: dict
    ts: float

    def to_dict(self):
        """Plain dictionary form of the event, for JSON."""
        return {
            "mission_id": self.mission_id,
            "seq": self.seq,
            "type": self.type,
            "payload": self.payload,
            "ts": self.ts,
        }


class EventLog:
    """Append-only event list with sequence numbers, so a reconnecting client can resume."""

    def __init__(self, mission_id, clock=time.time):
        self.mission_id = mission_id
        self._clock = clock
        self._events = []
        self._seq = itertools.count(1)
        self._changed = threading.Condition()

    def append(self, event_type, payload=None):
        """Add an event with the next sequence number.

        The number is taken inside the lock: two threads appending at once must not store 6 before 5, because a reader
        that has seen 6 asks for what comes after it and would never get 5."""
        with self._changed:
            event = Event(self.mission_id, next(self._seq), event_type, dict(payload or {}), self._clock())
            self._events.append(event)
            self._changed.notify_all()
        return event

    def wait_after(self, seq, timeout):
        """Wait until there is an event after `seq`, or `timeout` seconds. Holds no lock while waiting."""
        with self._changed:
            if not self._events or self._events[-1].seq <= seq:
                self._changed.wait(timeout)

    def since(self, seq=0):
        """Return the events after sequence number `seq`, so a reconnecting client misses nothing."""
        return [event for event in self._events if event.seq > seq]

    def __len__(self):
        return len(self._events)


@dataclass
class Stop:
    """One stop of a route: pose, reason, status, and the findings and photo recorded there."""

    id: int
    x: float
    y: float
    yaw: float = 0.0
    reason: str = ""
    status: str = "pending"
    checks: tuple = STOP_CHECKS
    findings: list = None
    photo: str = None
    time: str = ""


@dataclass
class Mission:
    """A mission: text, language, state, stops, labels to classify, goal (agent missions), and landmarks."""

    id: str
    text: str
    language: str = "en"
    state: State = State.PENDING
    stops: list = field(default_factory=list)
    route_summary: dict = None  # the order that runs, its length, and a shorter suggested order (route_order.py)
    labels: list = field(default_factory=list)
    log: EventLog = None
    report_path: str = None
    goal: object = None  # agent_goal.MissionGoal for agent missions
    goal_limits: dict = None  # the agent's limits and the zones it may visit, shown on the goal card (28-G.3)
    landmarks: dict = field(default_factory=dict)
    approve_actions: bool = False  # agent missions: every action waits for the operator (task 28-G.5)
    sighting_policy: str = "flag"  # agent missions: flag = use an unnamed-identity sighting and say so; ask = ask first
    correction: object = None  # the proposed correction that waits for the operator (plan section 22)
    correction_status: str = "proposed"  # proposed, then approved; the slot is empty (None) after any other end
    correction_until: object = None  # when an approved correction stops being valid (a datetime)

    def __post_init__(self):
        if self.log is None:
            self.log = EventLog(self.id)

    def move(self, target):
        """Change state if the transition is allowed; otherwise raise MISSION_STATE_INVALID."""
        before = self.state
        self.state = transition(self.state, target)
        self.log.append("mission.state", {"from": before.value, "to": self.state.value})
        return self.state

    def stop(self):
        """Operator stop: pause an active mission (never discards it)."""
        before = self.state
        self.state = stop_mission(self.state)
        if before != self.state:
            self.log.append("mission.state", {"from": before.value, "to": self.state.value, "cause": "operator stop"})
        return self.state
