"""Mission goal for the dynamic agent (epic 4): targets with attributes and relations, plus final actions.

The model reads the operator's instruction and proposes the goal as JSON. This module validates it.
Relations are checked by geometry against the anchor's stored position, never by asking the model:

- "on": the target is within ON_RADIUS of the anchor (for example a person sitting on a chair);
- "near": the target is within NEAR_RADIUS of the anchor.

Final actions (go to a landmark, go to a zone, rotate) must be done in order after every target is
found. `finish` is accepted only when both parts are complete.
"""

import json
import math
import re
from dataclasses import dataclass, field

from vlm_nav.reasons import RejectedInput, TASK_LANDMARK_UNKNOWN, TASK_SCHEMA_INVALID

RELATIONS = {"on": 0.8, "near": 2.0}  # metres between target and anchor
MAX_TARGETS = 8
MAX_ATTRIBUTES = 4
MAX_END_ACTIONS = 6
MAX_DEGREES = 720.0
END_ACTIONS = ("goto_landmark", "goto_zone", "rotate")
_WORDS = re.compile(r"^[a-z][a-z0-9 ]{0,39}$")


@dataclass(frozen=True)
class TargetSpec:
    """One thing to find: `label` is the detector prompt, `attributes` are words the instruction requires,
    and `relation` ("on" or "near") ties it to an earlier target named by `relation_to`.
    """

    name: str  # landmark name stored when found
    label: str  # what the detector looks for
    attributes: tuple = ()  # words from the instruction, for example ("sitting",)
    relation: str = ""  # '' | 'on' | 'near'
    relation_to: str = ""  # name of an earlier target (the anchor)


@dataclass(frozen=True)
class EndAction:
    """A final step done after every target: goto_landmark (a target name), goto_zone (a zone), or rotate (degrees)."""

    action: str  # goto_landmark | goto_zone | rotate
    value: object  # landmark name, zone name, or degrees


@dataclass(frozen=True)
class MissionGoal:
    """The validated goal of an agent mission: targets to find, then end actions to perform."""

    targets: tuple
    end_actions: tuple = field(default_factory=tuple)

    @classmethod
    def from_names(cls, names):
        """Plain list of object names: each is a target with no attribute and no relation."""
        return cls(tuple(TargetSpec(n.lower(), n.lower()) for n in names))


def _words(value, what):
    if not isinstance(value, str) or not _WORDS.match(value.strip().lower()):
        raise RejectedInput(TASK_SCHEMA_INVALID, f"{what} must be lower-case words, up to 40 characters.")
    return value.strip().lower()


def goal_prompt(instruction, zones):
    """Prompt that asks the model to read an instruction into a goal (JSON only).

    One worked example is included: the small model returns empty lists without it (measured 2026-11-28).
    """
    return (
        "Read this robot mission and list what it must find and what it must do at the end.\n"
        'Example. Mission: "find the blue barrel, then go to the central crossing" with zones '
        '"home dock, central crossing" -> {"targets":[{"label":"blue barrel"}],'
        '"end_actions":[{"action":"goto_zone","zone":"central crossing"}]}.\n'
        f"Mission: {instruction}\n"
        f'Zones: {", ".join(zones)}.\n'
        'Return only JSON with keys "targets" and "end_actions". Targets are objects to find; each may have '
        '"attributes" and "relation" ("on" or "near") with "relation_to" naming an earlier target. '
        'end_actions are the steps the mission asks for after the search: goto_zone with a zone name, '
        'goto_landmark with a target label, or rotate with degrees. Do not add anything the mission does not say. '
        "Do not output markdown."
    )


def parse_goal(text, zones):
    """Validate the model's goal. Returns a MissionGoal; raises RejectedInput with a reason code."""
    clean = (text or "").strip()
    if clean.startswith("```"):
        clean = clean.strip("`")
        clean = clean[clean.find("{") :] if "{" in clean else clean
    try:
        data = json.loads(clean)
    except (TypeError, ValueError) as exc:
        raise RejectedInput(TASK_SCHEMA_INVALID, "The goal is not valid JSON.") from exc
    if not isinstance(data, dict) or set(data) - {"targets", "end_actions"}:
        raise RejectedInput(TASK_SCHEMA_INVALID, 'The goal must have only "targets" and "end_actions".')
    items = data.get("targets")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_TARGETS:
        raise RejectedInput(TASK_SCHEMA_INVALID, f"targets must be a list of 1 to {MAX_TARGETS} items.")
    # A target named like a zone ("home dock") is a navigation step, not an object to find: it becomes a
    # goto_zone end action, placed before the mission's own end actions. A relation makes it a real target.
    zone_names = {z.lower() for z in zones}
    zone_steps = [
        {"action": "goto_zone", "zone": str(item["label"]).strip().lower()}
        for item in items
        if isinstance(item, dict)
        and not item.get("relation")
        and str(item.get("label", "")).strip().lower() in zone_names
    ]
    items = [
        item
        for item in items
        if not (
            isinstance(item, dict)
            and not item.get("relation")
            and str(item.get("label", "")).strip().lower() in zone_names
        )
    ]
    if not items:
        raise RejectedInput(TASK_SCHEMA_INVALID, "targets must name at least one object to find.")
    targets, by_label = [], {}
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict) or set(item) - {"label", "attributes", "relation", "relation_to"}:
            raise RejectedInput(TASK_SCHEMA_INVALID, f"target {index} has unknown fields.")
        label = _words(item.get("label"), "label")
        attributes = item.get("attributes", []) or []
        if not isinstance(attributes, list) or len(attributes) > MAX_ATTRIBUTES:
            raise RejectedInput(TASK_SCHEMA_INVALID, f"attributes must be a list of at most {MAX_ATTRIBUTES} words.")
        attributes = tuple(_words(a, "attribute") for a in attributes)
        relation = item.get("relation", "") or ""
        if relation and relation not in RELATIONS:
            raise RejectedInput(TASK_SCHEMA_INVALID, f'relation must be one of {", ".join(RELATIONS)}.')
        anchor = ""
        if relation:
            anchor_label = _words(item.get("relation_to"), "relation_to")
            if anchor_label not in by_label:
                raise RejectedInput(TASK_LANDMARK_UNKNOWN, f'target {index}: "{anchor_label}" must come earlier.')
            anchor = by_label[anchor_label]
        name = f"{label} {relation} {anchor}" if relation else label
        if any(t.name == name for t in targets):
            raise RejectedInput(TASK_SCHEMA_INVALID, f'target "{name}" is listed twice.')
        targets.append(TargetSpec(name, label, attributes, relation, anchor))
        by_label.setdefault(label, name)
    ends = zone_steps + list(data.get("end_actions", []) or [])
    if not isinstance(ends, list) or len(ends) > MAX_END_ACTIONS:
        raise RejectedInput(TASK_SCHEMA_INVALID, f"end_actions must be a list of at most {MAX_END_ACTIONS} items.")
    zone_names = {z.lower() for z in zones}
    end_actions = []
    for item in ends:
        if not isinstance(item, dict) or item.get("action") not in END_ACTIONS:
            raise RejectedInput(TASK_SCHEMA_INVALID, f'end action must be one of {", ".join(END_ACTIONS)}.')
        kind = item["action"]
        allowed = {
            "goto_landmark": {"action", "landmark"},
            "goto_zone": {"action", "zone"},
            "rotate": {"action", "degrees"},
        }[kind]
        if set(item) - allowed:
            raise RejectedInput(
                TASK_SCHEMA_INVALID, f'{kind} has unknown fields {", ".join(sorted(set(item) - allowed))}.'
            )
        if kind == "goto_landmark" and _words(item.get("landmark"), "landmark") not in by_label:
            # A small model often says "go to the home dock" as a landmark. A name that is a zone and not a
            # target is a zone step: the repair is deterministic, and the zone is still validated below.
            if _words(item.get("landmark"), "landmark") in zone_names:
                kind, item = "goto_zone", {"action": "goto_zone", "zone": item["landmark"]}
        if kind == "goto_landmark":
            label = _words(item.get("landmark"), "landmark")
            if label not in by_label:
                raise RejectedInput(TASK_LANDMARK_UNKNOWN, f'end action names "{label}", which is not a target.')
            end_actions.append(EndAction(kind, by_label[label]))
        elif kind == "goto_zone":
            zone = _words(item.get("zone"), "zone")
            if zone not in zone_names:
                raise RejectedInput(TASK_SCHEMA_INVALID, f'unknown zone "{zone}".')
            end_actions.append(EndAction(kind, zone))
        else:
            degrees = item.get("degrees", 360)
            if isinstance(degrees, bool) or not isinstance(degrees, (int, float)) or not 0 < degrees <= MAX_DEGREES:
                raise RejectedInput(TASK_SCHEMA_INVALID, f"degrees must be above 0 and up to {MAX_DEGREES:g}.")
            end_actions.append(EndAction(kind, float(degrees)))
    return MissionGoal(tuple(targets), tuple(end_actions))


def relation_holds(spec, hit, anchor):
    """True when the sighting `hit` satisfies the target's relation to its anchor landmark."""
    if not spec.relation:
        return True
    return math.hypot(hit["x"] - anchor["x"], hit["y"] - anchor["y"]) <= RELATIONS[spec.relation]


def end_action_done(wanted, done):
    """`done` is (action, value) of a successful action. Rotation counts when it turned at least as far."""
    action, value = done
    if action != wanted.action:
        return False
    if action == "rotate":
        return value >= wanted.value - 1.0
    return value == wanted.value


def describe_end_action(end):
    """Short human-readable text for an end action, used in the approval step and the timeline."""
    if end.action == "goto_landmark":
        return f'goto_landmark with landmark "{end.value}"'
    if end.action == "goto_zone":
        return f'goto_zone with zone "{end.value}"'
    return f"rotate with degrees {end.value:g}"
