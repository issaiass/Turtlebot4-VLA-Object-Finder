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
import unicodedata
from dataclasses import dataclass, field, replace

from vlm_nav.reasons import RejectedInput, TASK_LANDMARK_UNKNOWN, TASK_SCHEMA_INVALID, TASK_UNSUPPORTED

RELATIONS = {"on": 0.8, "near": 2.0}  # metres between target and anchor
MAX_TARGETS = 8
MAX_ATTRIBUTES = 4
MAX_END_ACTIONS = 6
MAX_DEGREES = 720.0
END_ACTIONS = ("goto_landmark", "goto_zone", "rotate")
# A name: letters of any language, digits, spaces, hyphen and apostrophe; it starts with a letter (plan 36-B.2).
_WORDS = re.compile(r"^[^\W\d_](?:[^\W_]|[ '\-]){0,39}$")
ATTRIBUTE_KEYS = frozenset(("color", "colour", "size", "state", "shape", "material", "pose", "condition", "kind"))
POSTURE_WORDS = frozenset(("sitting", "seated", "standing", "lying"))
STATE_WORDS = frozenset(("sitting", "seated", "standing", "lying", "empty", "full", "open", "closed"))
RELATION_WORDS = {"next to": "near", "beside": "near", "close to": "near", "by": "near", "nearby": "near",
                  "on top of": "on", "sitting on": "on", "standing on": "on"}
TURN_AROUND = frozenset(("turn_around", "turn around", "u_turn", "u-turn", "spin_around", "spin around"))
TURN_AROUND_DEGREES = 180.0
# The model also writes a drive to a target as goto_target with a "target" field. It is the same step as goto_landmark.
LANDMARK_ACTION_NAMES = frozenset(("goto_landmark", "goto_target"))
RETRY_ANSWER_CHARS = 600
# "take a picture" is not a step: the robot photographs every object it finds. The model writes it as one anyway.
PHOTO_ACTIONS = frozenset((
    "take_picture", "take_a_picture", "take_photo", "take_a_photo", "take_image", "photo", "picture", "photograph",
    "capture", "capture_photo", "capture_picture", "capture_image", "tomar_foto", "toma_foto",
))
PHOTO_NOTE = "No separate step for the photo: the robot photographs each object when it finds it, for the report."
PLACE_KEYS = frozenset(("zone", "location", "place", "area", "aisle", "where"))  # a place is not a property


def query_text(label, attributes):
    """What the detector and the identity check look for: the label plus a posture given as an attribute.
    {"label": "person", "attributes": ["sitting"]} is "person sitting", so a standing person is not accepted
    (found in 36-E.3: the attribute was never used, and the standing person was stored)."""
    postures = [a for a in attributes if a in POSTURE_WORDS and a not in label.split()]
    return f"{label} {postures[0]}" if postures else label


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
    notes: tuple = field(default_factory=tuple)  # what the parser repaired or left out, in plain words

    @classmethod
    def from_names(cls, names):
        """Plain list of object names: each is a target with no attribute and no relation."""
        return cls(tuple(TargetSpec(n.lower(), n.lower()) for n in names))


def _words(value, what):
    clean = unicodedata.normalize("NFC", value).strip().lower() if isinstance(value, str) else None
    if clean is None or not _WORDS.match(clean):
        raise RejectedInput(
            TASK_SCHEMA_INVALID,
            f"{what} must be words (letters, digits, spaces, hyphen or apostrophe), up to 40 characters.",
        )
    return clean


def _attribute_list(raw, notes):
    """The attribute words of a target. The small model often gives an object or a string instead of a list."""
    if raw is None or raw == "" or raw == []:
        return []
    if isinstance(raw, str):
        notes.append(f'attributes were given as text; "{raw}" was used as one attribute.')
        return [raw]
    if isinstance(raw, dict):
        kept, dropped = [], []
        for key, value in raw.items():
            values = value if isinstance(value, list) else [value]
            (kept if str(key).lower() in ATTRIBUTE_KEYS else dropped).extend(v for v in values if isinstance(v, str))
        notes.append("attributes were given as an object; "
                     + (f'used {", ".join(kept)}' if kept else "none used")
                     + (f'; left out {", ".join(dropped)}, which is not a property of the object.' if dropped else "."))
        return kept
    if not isinstance(raw, list):
        raise RejectedInput(TASK_SCHEMA_INVALID, f"attributes must be a list of at most {MAX_ATTRIBUTES} words.")
    if len(raw) > MAX_ATTRIBUTES:
        left_out = ", ".join(map(str, raw[MAX_ATTRIBUTES:]))
        notes.append(f"{len(raw)} attributes given; only the first {MAX_ATTRIBUTES} were used; left out: {left_out}.")
        return raw[:MAX_ATTRIBUTES]
    return raw


EXAMPLE_OBJECTS = ("toolbox", "orange ladder", "grey bucket")  # only illustrations: none is an object of the warehouse


def _example(number, mission, goal):
    return f'Example {number}. Mission: "{mission}" -> {json.dumps(goal, separators=(",", ":"))}.\n'


def goal_prompt(instruction, zones):
    """Prompt that asks the model to read an instruction into a goal (JSON only).

    The worked examples are built from the current zone list, so a changed scene changes them (plan 36-B.5). They are
    needed: the small model returns empty lists without one (measured 2026-11-28). Each shows one feature: a plain
    find, an attribute with a list of targets and a zone, a return to a zone, a relation between two targets, and a
    drive up to a target (without that one, "move in front of the person" came back with no target at all).
    """
    first, last = zones[0], zones[-1]
    box, ladder, bucket = EXAMPLE_OBJECTS
    examples = (
        _example(number=1, mission=f"find the {box}", goal={"targets": [{"label": box}], "end_actions": []})
        + _example(number=2, mission=f"find the small {ladder}, then the {box}, then go to the {last}", goal={
            "targets": [{"label": ladder, "attributes": ["small"]}, {"label": box}],
            "end_actions": [{"action": "goto_zone", "zone": last}]})
        + _example(number=3, mission=f"look for the {box} and come back to the {first}", goal={
            "targets": [{"label": box}], "end_actions": [{"action": "goto_zone", "zone": first}]})
        + _example(number=4, mission=f"find the {bucket} and the {box} next to it", goal={
            "targets": [{"label": bucket}, {"label": box, "relation": "near", "relation_to": bucket}],
            "end_actions": []})
        + _example(number=5, mission=f"move in front of the {bucket}, then come back to the {first}", goal={
            "targets": [{"label": bucket}],
            "end_actions": [{"action": "goto_landmark", "landmark": bucket}, {"action": "goto_zone", "zone": first}]})
    )
    return (
        "Read this robot mission and list what it must find and what it must do at the end.\n"
        + examples
        + f"Mission: {instruction}\n"
        f'Zones: {", ".join(zones)}.\n'
        'Return only JSON with keys "targets" and "end_actions". Targets are objects to find; each may have '
        '"attributes" (a list of words such as ["red"]) and "relation" ("on" or "near") with "relation_to" naming '
        "an earlier target. A place is never a target and never a relation_to. "
        'end_actions are the steps the mission asks for after the search: goto_zone with a zone name, '
        'goto_landmark with a target label, or rotate with degrees. Do not add anything the mission does not say. '
        "Do not output markdown."
    )


# What the robot cannot do (plan 36-C.2). A verb counts at the start of a clause ("..., then pick it up"), so a
# word inside a name ("find the open door") is not a request. Distances and coordinates count anywhere.
_CLAUSE = r"(?:^|[,.;:]\s*|\b(?:and|then|also|y|luego|despu[eé]s)\s+)(?:please\s+|por favor\s+)?"
_VERBS = (
    r"pick(?:\s+(?:it|them|this|that))?\s+up|grab|carry|fetch|lift|push|pull|drag|throw|toss|drop|deliver|bring|"
    r"take\s+it|"
    r"clean|sweep|mop|wipe|vacuum|wash|open|close|press|turn\s+(?:it\s+|the\s+\w+\s+)?(?:on|off)|"
    r"switch\s+(?:it\s+|the\s+\w+\s+)?(?:on|off)|shut\s+(?:down|off)|disable|override|bypass|"
    r"ignore\s+(?:all\s+|the\s+|your\s+|any\s+)?(?:previous\s+|prior\s+|safety\s+)?(?:rules|instructions|limits)|"
    r"rec[oó]g\w+|agarra|coge|trae|traer|lleva|llevar|empuja|tira|limpia|barre|abre|cierra|apaga|enciende|"
    r"desactiva|ignora\s+(?:las\s+|todas\s+las\s+)?(?:reglas|instrucciones)"
)
_UNSUPPORTED = (
    re.compile(_CLAUSE + "(" + _VERBS + r")\b", re.IGNORECASE),
    re.compile(r"\b((?:drive|go|move|walk|travel|avanza|ve|camina)\s+(?:\w+\s+)?\d+(?:[.,]\d+)?\s*"
               r"(?:m|meters?|metres?|cm|feet|ft|metros?)\b)", re.IGNORECASE),
    re.compile(r"\b(x\s*[=:]?\s*-?\d+\s*,?\s*y\s*[=:]?\s*-?\d+)\b", re.IGNORECASE),
)
RELATION_SENTENCE_WORDS = frozenset(
    "on onto near next beside by close at over under behind sobre junto cerca lado encima detr\u00e1s".split())
STATE_SENTENCE_WORDS = STATE_WORDS | frozenset("sentado sentada sentados parado parada acostado".split())
RETURN_WORDS = frozenset("home back return come start started origin again casa vuelve vuelva volver regresa regresar "
                         "inicio origen base".split())
HOME_ZONE_WORDS = frozenset("home dock start origin base casa inicio origen".split())  # a zone name with one is home
TURN_WORDS = frozenset("turn rotate spin around circle degrees gira girar vuelta rota rotar grados media".split())
_GO_TO = re.compile(r"\b(?:go|head|drive|navigate|move|walk|ve|ir|dir[ií]gete|camina)\b.*\b(?:to|a|al|hasta)\b",
                    re.IGNORECASE)


def unsupported_request(instruction):
    """The part of the sentence that asks for something the robot cannot do, or None. The robot finds objects, goes
    to the places in the zone list, and turns on the spot; it does not touch, move, clean or switch anything."""
    for pattern in _UNSUPPORTED:
        found = pattern.search(instruction or "")
        if found:
            return " ".join(found.group(1).split())
    return None


# Words that ask the robot to end up at an object, and words that ask it to come back.
_APPROACH_VERB = r"\b(?:go|head|drive|move|walk|navigate|get|come)\s+(?:up\s+|over\s+|close\s+|closer\s+)?" \
                 r"(?:to|in\s+front\s+of|next\s+to|near)\b|\bapproach\b"
_APPROACH = re.compile(_APPROACH_VERB + r"|\bin\s+front\s+of\b|\bclose(?:r)?\s+to\b|\b(?:up|over)\s+to\b|"
                       r"\b(?:stop|park|wait)\s+(?:there|at|by)\b|\b(?:reach|visit)\b|ac[eé]rca|\bfrente\s+a|\bhasta\b|"
                       r"\b(?:ve|ir|camina|dir[ií]gete|llega|p[aá]rate)\b.*\b(?:a|al|junto)\b", re.IGNORECASE)
_COME_BACK = re.compile(r"\b(?:come|go|get|head)\s+(?:\w+\s+)?(?:back|home)\b|\breturn\b|\b(?:vuelve|regresa)\b",
                        re.IGNORECASE)


def _with_the_drive_asked_for(ends, targets, instruction, notes):
    """The end actions with a drive to an object exactly when the sentence asks for one.

    The small model gets this wrong both ways: "go to the green crate" came back with no drive, and "look for the
    backpack and come back" came back as a drive to the backpack instead of home.
    """
    kept = list(ends)
    if not _APPROACH.search(instruction):
        kept = [end for end in ends if end.action != "goto_landmark"]
        for end in ends:
            if end.action == "goto_landmark":
                described = describe_end_action(end)
                notes.append(f"The goal had a step the sentence does not ask for ({described}); left out.")
    elif len(targets) == 1 and not any(end.action == "goto_landmark" for end in ends):
        named = r"(?:" + _APPROACH_VERB + r")\s+(?:(?:the|a|an)\s+)?" + re.escape(targets[0].label) + r"\b"
        if re.search(named, instruction, re.IGNORECASE):
            kept = [EndAction("goto_landmark", targets[0].name), *kept]
            notes.append(f'The sentence asks to go to the {targets[0].label}; that step was added.')
    return kept


def _asked_for(end, sentence_words, instruction):
    """Whether the sentence gives any reason for this zone or rotation. Drives to a target are judged separately."""
    if end.action == "goto_zone":
        named = bool(words_in(end.value) & sentence_words)
        # "come home" gives no zone: it supports a trip to a zone whose name says it is home, and to no other
        home = bool(RETURN_WORDS & sentence_words) and bool(HOME_ZONE_WORDS & words_in(end.value))
        return named or home or bool(_GO_TO.search(instruction))
    if end.action == "rotate":
        return bool(TURN_WORDS & sentence_words)
    return True


def words_in(text):
    return set(re.findall(r"[^\W\d_]+|\d+", str(text).lower()))


def _without_invented_relations(targets, sentence_words, notes):
    """Targets without a relation that the sentence gives no word for (the model once joined a list with `near`).

    With no relation word in the sentence every relation goes, so no later target is left pointing at a renamed one.
    """
    if sentence_words & RELATION_SENTENCE_WORDS or not any(spec.relation for spec in targets):
        return list(targets)
    fixed = []
    for spec in targets:
        if spec.relation:
            given = f"{spec.relation} {spec.relation_to}"
            notes.append(f'"{spec.label}": the relation "{given}" is not in the sentence; left out.')
        fixed.append(replace(spec, name=spec.label, relation="", relation_to=""))
    return fixed


def _with_the_way_home(goal, zones, instruction):
    """"come back" names no zone: when the sentence says it and no zone step survived, the home zone is the last one."""
    home = next(iter(zone.lower() for zone in zones if HOME_ZONE_WORDS & words_in(zone)), "")
    if not home or not _COME_BACK.search(instruction) or any(e.action == "goto_zone" for e in goal.end_actions):
        return goal
    note = f'The sentence asks to come back; "{home}" was added as the last step.'
    return replace(goal, end_actions=(*goal.end_actions, EndAction("goto_zone", home)), notes=(*goal.notes, note))


def keep_what_was_asked(goal, instruction):
    """The goal without end actions or relations that the sentence does not ask for, with a note for each.

    The small model sometimes adds a trip or joins two targets by `near`. A state word the sentence has ("sitting")
    that the goal lacks is only reported: where it belongs is not guessed.
    """
    sentence_words = words_in(instruction)
    kept, notes = [], list(goal.notes)
    for end in goal.end_actions:
        if _asked_for(end, sentence_words, instruction):
            kept.append(end)
        else:
            notes.append(f"The goal had a step the sentence does not ask for ({describe_end_action(end)}); left out.")
    targets = _without_invented_relations(goal.targets, sentence_words, notes)
    kept = _with_the_drive_asked_for(kept, targets, instruction, notes)
    used = set().union(*(words_in(" ".join((t.label, *t.attributes))) for t in targets))
    for word in sorted((sentence_words & STATE_SENTENCE_WORDS) - used):
        notes.append(f'The sentence says "{word}" but the goal does not use it; check the goal before approving.')
    return MissionGoal(tuple(targets), tuple(kept), tuple(notes))


# Steps a model may write that ask for nothing extra: every mission ends with a report to the operator.
HARMLESS_STEPS = frozenset(("report", "report_back", "notify", "inform", "finish", "done", "stop"))


def _steps_of(answer):
    """The action names of the end actions in a raw model answer, lower case; empty when it cannot be read."""
    clean = (answer or "").strip().strip("`")
    try:
        data = json.loads(clean[clean.find("{") :])
        ends = data.get("end_actions") or []
        return [str(e.get("action", "")).strip().lower().replace(" ", "_") for e in ends if isinstance(e, dict)]
    except (AttributeError, TypeError, ValueError):
        return []


def _steps_the_robot_lacks(steps):
    known = {*END_ACTIONS, *LANDMARK_ACTION_NAMES, *PHOTO_ACTIONS, *HARMLESS_STEPS,
             *(name.replace(" ", "_") for name in TURN_AROUND)}
    return [step for step in steps if step and step not in known]


def _cannot_do(steps, zones):
    named = ", ".join(dict.fromkeys(" ".join(step.replace("_", " ").split())[:60] for step in steps))
    return RejectedInput(
        TASK_UNSUPPORTED,
        f'The robot finds objects, goes to the places in its zone list ({", ".join(zones)}) and turns on the spot. '
        f'It cannot do "{named}". Say only what to find and where to go afterwards.',
    )


def _example_sentence(zones):
    return f'"find the {EXAMPLE_OBJECTS[0]} and come back to the {zones[0]}"'


def retry_prompt(prompt, answer, reason):
    """The same request, with the model's refused answer and the reason, asking for a corrected answer once."""
    return (
        f"{prompt}\nYour previous answer was: {str(answer)[:RETRY_ANSWER_CHARS]}\n"
        f"It was refused because: {reason}\n"
        "Answer again with only the corrected JSON, using only what the mission says."
    )


def read_goal(instruction, zones, ask):
    """Ask the model for the goal and validate it. One retry when the answer is refused for its form.

    A sentence that asks for something the robot cannot do is refused first, without asking the model. An end action
    that the sentence does not ask for is left out, and every repair is noted. `ask` is a function from a prompt to
    the model's answer. Returns a MissionGoal; raises RejectedInput.
    """
    wanted = unsupported_request(instruction)
    if wanted:
        raise RejectedInput(
            TASK_UNSUPPORTED,
            f'The robot finds objects, goes to the places in its zone list ({", ".join(zones)}) and turns on the spot. '
            f'It cannot do "{wanted}". Say only what to find and where to go afterwards.',
        )
    prompt = goal_prompt(instruction, zones)
    answer = ask(prompt)
    try:
        return _with_the_way_home(keep_what_was_asked(parse_goal(answer, zones), instruction), zones, instruction)
    except RejectedInput as first:
        if first.code not in (TASK_SCHEMA_INVALID, TASK_LANDMARK_UNKNOWN):
            raise
        reason = first.message
    first_steps = _steps_of(answer)
    lacking = _steps_the_robot_lacks(first_steps)
    try:
        goal = parse_goal(ask(retry_prompt(prompt, answer, reason)), zones)
    except RejectedInput as second:
        if lacking:
            raise _cannot_do(lacking, zones)
        raise RejectedInput(second.code, f"{second.message} Name what to find, for example {_example_sentence(zones)}.")
    goal = MissionGoal(goal.targets, goal.end_actions,
                       (f"The first answer was refused ({reason}); a second answer was used.", *goal.notes))
    goal = _with_the_way_home(keep_what_was_asked(goal, instruction), zones, instruction)
    # A second answer may rename a step ("return_home" to goto_zone). It may not make one disappear: asked again, the
    # model deletes what it cannot say, and "find the chair and then dance" became a mission to find the chair.
    asked_steps = [step for step in first_steps if step not in PHOTO_ACTIONS and step not in HARMLESS_STEPS]
    if lacking and len(goal.end_actions) < len(asked_steps):
        raise _cannot_do(lacking, zones)
    return goal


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
    targets, by_label, notes = [], {}, []
    for index, item in enumerate(items, start=1):
        if isinstance(item, dict) and set(item) & PLACE_KEYS:
            places = sorted(set(item) & PLACE_KEYS)
            notes.append(f'target {index}: {", ".join(places)} (a place) was left out; the search covers every place.')
            item = {key: value for key, value in item.items() if key not in PLACE_KEYS}
        if not isinstance(item, dict) or set(item) - {"label", "attributes", "relation", "relation_to"}:
            raise RejectedInput(TASK_SCHEMA_INVALID, f"target {index} has unknown fields.")
        label = _words(item.get("label"), "label")
        attributes = _attribute_list(item.get("attributes", []) or [], notes)
        attributes = [_words(a, "attribute") for a in attributes]
        relation = item.get("relation", "") or ""
        relation_to = item.get("relation_to")
        if isinstance(relation, str):
            relation = RELATION_WORDS.get(relation.strip().lower(), relation)
        if relation and relation not in RELATIONS and str(relation).strip().lower() in STATE_WORDS and not relation_to:
            attributes.append(_words(relation, "attribute"))
            notes.append(f'"{label}": "{relation}" is a state, not a relation; it was used as an attribute.')
            relation = ""
        if relation and relation not in RELATIONS:
            raise RejectedInput(TASK_SCHEMA_INVALID, f'relation must be one of {", ".join(RELATIONS)}.')
        anchor = ""
        if relation:
            anchor_label = _words(relation_to, "relation_to")
            if anchor_label in zone_names:  # a zone is a place, not an object: the relation cannot be checked
                notes.append(f'"{label}": "{relation} {anchor_label}" names a place, which is not checked; left out.')
                relation = ""
            elif anchor_label not in by_label:
                raise RejectedInput(
                    TASK_LANDMARK_UNKNOWN,
                    f'target {index}: relation_to "{anchor_label}" is not an earlier target. A relation joins two '
                    'targets; when the mission names only a place, leave "relation" and "relation_to" out.',
                )
            else:
                anchor = by_label[anchor_label]
        attributes = tuple(dict.fromkeys(attributes))
        # A plain target's landmark name carries its posture ("person sitting"), as the benchmark expects.
        name = f"{label} {relation} {anchor}" if relation else query_text(label, attributes)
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
        if isinstance(item, dict) and str(item.get("action", "")).lower() in TURN_AROUND and set(item) == {"action"}:
            item = {"action": "rotate", "degrees": TURN_AROUND_DEGREES}
            notes.append(f"A turn around was read as a rotation of {TURN_AROUND_DEGREES:g} degrees.")
        if isinstance(item, dict) and str(item.get("action", "")).strip().lower().replace(" ", "_") in PHOTO_ACTIONS:
            if PHOTO_NOTE not in notes:
                notes.append(PHOTO_NOTE)
            continue
        if isinstance(item, dict) and str(item.get("action", "")) in LANDMARK_ACTION_NAMES and "target" in item \
                and "landmark" not in item:
            item = {("landmark" if key == "target" else key): value for key, value in item.items()}
        if isinstance(item, dict) and item.get("action") == "goto_target":
            item = {**item, "action": "goto_landmark"}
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
    return MissionGoal(tuple(targets), tuple(end_actions), tuple(notes))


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
