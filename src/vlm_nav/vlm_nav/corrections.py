"""Mid-run corrections (plan section 22, tasks 22-H.1 and 22-H.2): the operator's words become one typed proposal.

A correction is only a proposal. Nothing here moves the robot: the operator must approve it (22-H.3) and it runs at the
next safe point (22-H.4). The words are matched by fixed rules, not by a model, so the same text always gives the same
proposal, and words of the text cannot change what the system is allowed to do. Only three actions exist:

- skip_stop(stop_id): leave one stop of a route out.
- goto_zone(zone): drive to a named zone.
- return_home(): end the route and drive home.

Anything else, or more than one action in one sentence, is refused with a reason code. English and Spanish.
"""
import re
import uuid
from dataclasses import dataclass

from vlm_nav.agent_goal import HOME_ZONE_WORDS
from vlm_nav.reasons import (
    RejectedInput, TASK_RELATION_AMBIGUOUS, TASK_UNSUPPORTED, TOOL_ARG_INVALID, TOOL_ARG_OUT_OF_BOUNDS,
)

SKIP_STOP = "skip_stop"
GOTO_ZONE = "goto_zone"
RETURN_HOME = "return_home"
ACTIONS = (SKIP_STOP, GOTO_ZONE, RETURN_HOME)
MAX_TEXT = 200
_OPEN_STOPS = ("pending",)  # a stop that has not been driven to, checked, or left out yet

_SKIP = re.compile(r"\b(?:skip|omit|leave out|saltar|salta|omite|omitir)\b")
_HOME = re.compile(
    r"\b(?:go|return|come|head|drive|get)(?: back)?(?: to)?(?: the)?(?: home| start| base)\b"
    r"|\bcome back\b|\bgo back\b|\breturn home\b"
    r"|\b(?:vuelve|volver|regresa|regresar|ve|ir) (?:a )?(?:la )?casa\b|\bvuelve\b|\bregresa\b"
)
_GOTO = re.compile(
    r"\b(?:go to|go over to|goto|move to|drive to|head to|head over to|visit|check|ve a|ir a|vamos a|dirigete a)\b"
    r"(?: the| el| la)?\s*(?P<place>.+)$"
)
_STOP_NUMBER = re.compile(r"\b(?:stop|parada)\s*(?:number\s*|no\.?\s*|#)?(\d+)\b")
_NEXT = re.compile(r"\b(?:next|current|this|siguiente|actual|esta)\b")


@dataclass(frozen=True)
class Correction:
    """One proposed action, with what it will do in words, for the operator to approve or deny."""

    id: str
    action: str
    args: dict
    text: str
    effect: str

    def to_dict(self):
        return {"id": self.id, "action": self.action, "args": dict(self.args), "text": self.text, "effect": self.effect}


def home_zone(zones):
    """The first zone whose name has a home word ("home dock"), or None. Agent missions go home through it."""
    for zone in zones:
        if HOME_ZONE_WORDS & set(_normal(zone).split()):
            return zone
    return None


def _make(*, action, args, text, effect):
    return Correction(id=uuid.uuid4().hex[:8], action=action, args=args, text=text, effect=effect)


def _normal(text):
    return re.sub(r"\s+", " ", re.sub(r"[^\w#. ]", " ", text.lower())).strip()


def interpret(text, zones, stops):
    """The one Correction that `text` asks for, or a RejectedInput with the reason.

    `zones` are the names of the zones that exist; `stops` are the route's stops (objects with `id`, `reason`,
    `status`), empty for a mission that has no route.
    """
    if not isinstance(text, str) or not text.strip():
        raise RejectedInput(TOOL_ARG_INVALID, "Type what to change.")
    if len(text) > MAX_TEXT:
        raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f"A correction is at most {MAX_TEXT} characters.")
    words = _normal(text)
    skip, home = bool(_SKIP.search(words)), bool(_HOME.search(words))
    goto = None if skip or home else _GOTO.search(words)
    clauses = re.split(r"\b(?:and|then|luego|despues|y)\b", words)
    asked = sum(1 for part in clauses if _SKIP.search(part) or _HOME.search(part) or _GOTO.search(part))
    if asked > 1 or (skip and home):
        raise RejectedInput(TASK_UNSUPPORTED, "One correction at a time: skip a stop, go to a zone, or go home.")
    if skip:
        return _skip(text, words, zones, stops)
    if home:
        effect = "End the route and drive home at the next safe point."
        return _make(action=RETURN_HOME, args={}, text=text, effect=effect)
    if goto:
        return _goto(text, goto.group("place").strip(), zones)
    raise RejectedInput(
        TASK_UNSUPPORTED, "I can skip a stop, go to a zone, or go home. Try: skip stop 2, go to the dock, or go home."
    )


def _skip(text, words, zones, stops):
    if not stops:
        raise RejectedInput(TASK_UNSUPPORTED, "This mission has no stops to skip. Say go to a zone, or go home.")
    open_stops = [stop for stop in stops if stop.status in _OPEN_STOPS]
    named = _STOP_NUMBER.search(words)
    if named:
        wanted = int(named.group(1))
        found = [stop for stop in stops if stop.id == wanted]
        if not found:
            raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f"There is no stop {wanted}; the route has {len(stops)}.")
        stop = found[0]
        if stop.status not in _OPEN_STOPS:
            raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f"Stop {wanted} is already {stop.status}.")
    elif _NEXT.search(words):
        if not open_stops:
            raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, "No stop is left to skip.")
        stop = open_stops[0]
    else:
        matches = [
            stop for stop in open_stops
            if any(zone.lower() in words and zone.lower() in stop.reason.lower() for zone in zones)
            or (stop.reason and _normal(stop.reason) in words)
        ]
        if not matches:
            raise RejectedInput(TASK_UNSUPPORTED, "Say which stop: skip stop 2, or skip the next stop.")
        if len(matches) > 1:
            raise RejectedInput(TASK_RELATION_AMBIGUOUS, "More than one stop fits; say skip stop 2, for example.")
        stop = matches[0]
    effect = f"Skip stop {stop.id} ({stop.reason}); the route goes on with the next stop."
    return _make(action=SKIP_STOP, args={"stop_id": stop.id}, text=text, effect=effect)


def _goto(text, place, zones):
    by_name = {zone.lower(): zone for zone in zones}
    if place in by_name:
        zone = by_name[place]
    else:
        inside = [name for name in by_name if re.search(rf"\b{re.escape(name)}\b", place)]
        listed = ", ".join(sorted(by_name)) or "none"
        if len(inside) > 1:
            raise RejectedInput(TASK_RELATION_AMBIGUOUS, "More than one zone is named: " + ", ".join(sorted(inside)))
        if not inside:
            raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, f'No zone is called "{place}". Zones: {listed}.')
        zone = by_name[inside[0]]
    effect = f"Drive to {zone} at the next safe point."
    return _make(action=GOTO_ZONE, args={"zone": zone}, text=text, effect=effect)
