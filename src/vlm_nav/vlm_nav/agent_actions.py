"""Typed actions for the dynamic agent (epic 1: action contract).

The model answers one JSON envelope per step: {"action": "<name>", "args": {...}}. This module is the
only path from that text to a robot action. Unknown actions, unknown or missing arguments, bad values,
and actions that are illegal in the current state are rejected with a reason code. The rejection is
returned to the model as feedback; the robot never receives it.
"""

import json
import re
from dataclasses import dataclass, field

from vlm_nav.reasons import RejectedInput, TOOL_UNKNOWN, TOOL_ARG_INVALID, TOOL_ARG_OUT_OF_BOUNDS

STRATEGIES = ("greedy", "random")
MAX_DEGREES = 720.0
MAX_MESSAGE = 200
_NAME = re.compile(r"^[a-z][a-z0-9 ]{0,59}$")

# Read-only depth tools (plan 10.4): they never move the robot and are offered to the model only when the operating
# envelope lists them. They are not in the approved set of envelope.yaml, so by default they are off.
DEPTH_TOOLS = ("measure_distance", "check_clearance", "query_3d_map")
MAX_CLEARANCE_M = 3.0
DEPTH_TOOL_HELP = {
    "measure_distance": "measure_distance (distance to what is straight ahead)",
    "check_clearance": "check_clearance(meters: 0.2 to 3, is the way ahead that far free)",
    "query_3d_map": "query_3d_map(label: the 3D objects seen with that label, nearest first)",
}

# action -> {argument: kind}. kinds: 'name' (lower-case words), 'strategy', 'degrees', 'metres', 'text'.
ACTIONS = {
    "look": {},
    "search_step": {"strategy": "strategy"},
    "goto_zone": {"zone": "name"},
    "goto_landmark": {"landmark": "name"},
    "rotate": {"degrees": "degrees"},
    "remember": {"name": "name"},
    "measure_distance": {},
    "check_clearance": {"meters": "metres"},
    "query_3d_map": {"label": "name"},
    "ask_user": {"message": "text"},
    "finish": {},
    "stop": {},
}


@dataclass(frozen=True)
class Action:
    """One validated action: `name` is one of ACTIONS, `args` holds its checked arguments."""

    name: str
    args: dict = field(default_factory=dict)


def _check_value(kind, value):
    if kind == "name":
        if not isinstance(value, str) or not _NAME.match(value.strip().lower()):
            raise RejectedInput(
                TOOL_ARG_INVALID, "names are lower-case letters, digits, and spaces, up to 60 characters."
            )
        return value.strip().lower()
    if kind == "strategy":
        if value not in STRATEGIES:
            raise RejectedInput(TOOL_ARG_INVALID, "strategy must be greedy or random.")
        return value
    if kind == "degrees":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RejectedInput(TOOL_ARG_INVALID, "degrees must be a number.")
        if not 0 < value <= MAX_DEGREES:
            raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f"degrees must be above 0 and up to {MAX_DEGREES:g}.")
        return float(value)
    if kind == "metres":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RejectedInput(TOOL_ARG_INVALID, "meters must be a number.")
        if not 0.2 <= value <= MAX_CLEARANCE_M:
            raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f"meters must be from 0.2 to {MAX_CLEARANCE_M:g}.")
        return float(value)
    if kind == "text":
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= MAX_MESSAGE:
            raise RejectedInput(TOOL_ARG_INVALID, f"message must be 1 to {MAX_MESSAGE} characters.")
        return value.strip()
    raise ValueError(kind)


def parse_action(text, zones=(), landmarks=()):
    """Parse one model answer into an Action. Raises RejectedInput with a reason code.

    `zones` and `landmarks` are the names that exist now; goto_zone and goto_landmark must name one.
    """
    clean = (text or "").strip()
    if clean.startswith("```"):
        clean = clean.strip("`")
        clean = clean[clean.find("{") :] if "{" in clean else clean
    try:
        envelope = json.loads(clean)
    except (TypeError, ValueError) as exc:
        raise RejectedInput(TOOL_ARG_INVALID, "The answer is not valid JSON.") from exc
    if not isinstance(envelope, dict) or set(envelope) - {"action", "args"} or "action" not in envelope:
        raise RejectedInput(TOOL_ARG_INVALID, 'The answer must be {"action": ..., "args": {...}}.')
    name = envelope["action"]
    if name not in ACTIONS:
        raise RejectedInput(TOOL_UNKNOWN, f'Action "{name}" is not available.')
    args = envelope.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise RejectedInput(TOOL_ARG_INVALID, "args must be an object.")
    spec = ACTIONS[name]
    extra = set(args) - set(spec)
    if extra:
        raise RejectedInput(TOOL_ARG_INVALID, f'Unexpected arguments: {", ".join(sorted(extra))}.')
    missing = set(spec) - set(args)
    if missing:
        raise RejectedInput(TOOL_ARG_INVALID, f'Missing arguments: {", ".join(sorted(missing))}.')
    checked = {key: _check_value(kind, args[key]) for key, kind in spec.items()}
    if name == "goto_zone" and checked["zone"] not in {z.lower() for z in zones}:
        raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f'Unknown zone "{checked["zone"]}".')
    if name == "goto_landmark" and checked["landmark"] not in {l.lower() for l in landmarks}:
        raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f'No landmark "{checked["landmark"]}" is known yet.')
    return Action(name, checked)


def action_prompt(instruction, zones, landmarks, observation, history, hint="", depth_tools=()):
    """One prompt per step. The model answers with exactly one action envelope."""
    lines = [
        "You control a robot in a warehouse. Choose the single next action toward the instruction.",
        f"Instruction: {instruction}",
        f'Zones: {", ".join(zones) or "none"}',
        f'Known landmarks: {", ".join(landmarks) or "none"}',
        f"Last observation: {observation}",
        "Recent steps: " + ("; ".join(history[-5:]) or "none"),
        ("State hint: " + hint) if hint else "State hint: none",
        "Actions: look; search_step(strategy: greedy|random); goto_zone(zone); goto_landmark(landmark); "
        "rotate(degrees); remember(name); ask_user(message); finish; stop.",
        *([f"Depth tools (they only measure): {'; '.join(DEPTH_TOOL_HELP[t] for t in depth_tools)}."]
          if depth_tools else []),
        'Return only JSON: {"action": "<name>", "args": {...}}.',
    ]
    return "\n".join(lines)
