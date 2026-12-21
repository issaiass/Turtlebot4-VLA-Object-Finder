"""Dynamic agent loop (epics 2 and 4): decide, validate, act, observe, correct, stop.

Each step the model proposes one action from the current state. The loop validates it, acts,
records what happened, and goes on until the goal is met, a budget ends, the operator stops,
or the agent asks the operator. The model never moves the robot directly.

With `approve` set (per-action approval, task 28-G.5) every action, and every drive this loop adds to an action to
see better, waits for the operator's answer first; so does each drive the robot itself wants during a `look`
(view_drive). `finish`, `stop`, and `ask_user` start nothing and are not asked.

The goal (agent_goal.MissionGoal) lists targets, each with optional attributes and a relation to
an earlier target, and final actions done in order after every target is found. `finish` is
accepted only when both are complete.
"""

import contextlib
import json
import math
import time
from dataclasses import dataclass, field

from vlm_nav.action_approval import ALLOWS, DENIED, STOPPED
from vlm_nav.agent_actions import DEPTH_TOOLS, Action, action_prompt, parse_action
from vlm_nav.agent_goal import MissionGoal, describe_end_action, end_action_done, relation_holds
from vlm_nav.depth_tools import size_plausible
from vlm_nav.perception import PerceptionError
from vlm_nav.reasons import DEPTH_SIZE_IMPLAUSIBLE, RejectedInput, TOOL_UNKNOWN
from vlm_nav.search_limit import SEARCH_SECONDS

MAX_STEPS = 40  # limit from docs/agent_limits.md (approved)
MAX_SECONDS = 40 * 60  # raised from 20 to 40 minutes: a full-warehouse search with 8-heading looks (2026-11-27)
SEARCH_ACTIONS = ("look", "search_step")  # each one is limited to SEARCH_SECONDS
SEARCH_TIMED_OUT = "search stopped at the"  # the start of the outcome of a search that ran out of time
REPEAT_LIMIT = 3  # approved: identical action repeats
CORRECTIONS = 2  # approved: corrections per failed step
DEFAULT_STUCK = "ask_user"  # approved: never guess silently
CONFIRM_BASELINE_M = 1.5  # two confirming sightings must come from places at least this far apart
CONFIRM_AGREE_M = 0.8  # and must place the object within this distance of each other
MAX_LANDMARK_RANGE_M = 4.0  # a sighting farther than this cannot become a landmark (depth is unreliable)
FAR_SIGHTING_M = 8.0  # a sighting out to here is approached and re-checked from closer (measured reliable at 4 to 6 m)
CLOSE_RANGE_M = 2.0  # on the robot, a landmark is stored only from this close (a far object can be a false match)
APPROACH_STANDOFF_M = 1.5  # the robot moves this far in front of a far sighting, then looks again
SECOND_VIEWS_PER_MISSION = 6  # sighted places the robot drives around to see them a second time
SECOND_VIEW_SPACING_M = 1.0  # sightings closer than this are the same sighted place
SECOND_VIEW_TRIES = 2  # places tried around one sighted place before the search goes on


def _sha256(path):
    import hashlib

    try:
        with open(path, "rb") as stream:
            return hashlib.sha256(stream.read()).hexdigest()
    except OSError:
        return ""


class NotApproved(Exception):
    """An action was not approved: denied, unanswered, or stopped while it waited. It ends the run."""

    def __init__(self, answer, text):
        super().__init__(f"{answer}: {text}")
        self.answer = answer
        self.text = text


@dataclass
class LoopReport:
    """Result of one agent run. `status`: done, asked, budget, stopped, not_approved, or corrected. `log`: all steps."""

    status: str  # done | asked | budget | stopped | not_approved | corrected
    steps: int = 0
    reason: str = ""
    landmarks: dict = field(default_factory=dict)
    log: list = field(default_factory=list)


NAV_REASON = "TASK_NAVIGATION_FAILED"
# Outcomes of a failed move, mapped to the reason codes the journal records.
FAILURE_REASONS = {
    "navigation failed": "TASK_NAVIGATION_FAILED",
    "viewpoint unreachable": "TASK_NAVIGATION_FAILED",
    "rotation failed": "TASK_ROTATION_FAILED",
}


class AgentLoop:
    """Dynamic agent: decides one action per step, validates it, acts, observes, corrects, and stops.

    The model never moves the robot directly. Each action passes through agent_actions.parse_action first.
    Budgets: MAX_STEPS, MAX_SECONDS, SEARCH_SECONDS, REPEAT_LIMIT, CORRECTIONS (see docs/agent_limits.md).
    """

    def __init__(
        self, executor, goal, max_steps=MAX_STEPS, max_seconds=MAX_SECONDS, clock=time.monotonic, landmark_store=None,
        on_log=None, approve=None, correction=None, ask_sighting=None, tracer=None, mission_id=None, size_check=False,
        trust_stored=True,
    ):
        """`goal` is a MissionGoal, or a plain list of object names (targets with no relation).
        `on_log` is called with each log entry as it happens, so the operator sees steps while the mission runs.
        `approve(text, opened)` waits for the operator's answer to one action (action_approval.ApprovalGate.ask).
        None, the default, runs the actions without asking.
        `correction()` returns the operator's approved correction, once, or None. It is asked at the top of each
        step (docs/correction_design.md); the loop reports how it ended through `on_log` (kind "correction").
        `landmark_store` keeps every stored sighting. With `trust_stored` (the default) the landmarks of earlier
        missions count as found and are not searched for. Without it (gateway missions, plan 29-M.4) they are only
        remembered: the agent may drive to the old place, but a target counts as found only when it is seen again.
        """
        self.size_check = size_check  # plan 10.4: refuse a sighting whose measured size cannot be what was asked for
        self.tracer, self.mission_id = tracer, mission_id  # spans for each step, model call and tool (tracing.py)
        self._step_span = None
        self.correction_source = correction
        self.ask_sighting = ask_sighting  # asks before storing a sighting with no named identity; None: store it
        self.on_log = on_log
        self.approve = approve
        self.waited = 0.0  # seconds spent waiting for answers; not part of the mission time
        self._step = 0
        self.executor = executor
        self.goal = goal if isinstance(goal, MissionGoal) else MissionGoal.from_names(goal)
        self.targets = {t.name: t for t in self.goal.targets}
        self.required = [t.name for t in self.goal.targets]
        self.max_steps = max_steps
        self.max_seconds = max_seconds
        self.search_seconds = SEARCH_SECONDS
        self.repeat_limit = REPEAT_LIMIT
        self.corrections = CORRECTIONS
        self.actions = None  # every action of agent_actions, unless the envelope allows fewer
        # The robot's operating envelope (envelope.py) can only tighten these. A robot that cannot give its
        # envelope raises here, so the agent does not run. The mock world has none.
        envelope = executor.envelope() if hasattr(executor, "envelope") else None
        if envelope is not None:
            self.max_steps = min(max_steps, envelope.max_steps)
            self.max_seconds = min(max_seconds, envelope.max_seconds)
            self.search_seconds = envelope.search_seconds
            self.repeat_limit = envelope.repeat_limit
            self.corrections = envelope.corrections
            self.actions = frozenset(envelope.actions)
        self.clock = clock
        self._search_until = None  # the deadline of the running search action
        self.landmarks = {}
        self.landmark_store = landmark_store
        self.remembered = {}  # stored by an earlier mission, not seen in this one: a place to look again, not a find
        self._rechecked = set()  # remembered names the agent has driven to in this mission
        if landmark_store is not None:
            for landmark in landmark_store.all():
                place = {"label": landmark.label, "x": landmark.x, "y": landmark.y, "moved": landmark.moved}
                if trust_stored:  # used directly: no need to search for them again
                    self.landmarks[landmark.name] = place
                else:
                    self.remembered[landmark.name] = place
        self.history = []
        self.last_outcome = "start of mission"
        self.zones = sorted(z for z in executor.world.zones if envelope is None or z in envelope.zones)
        self.log = []
        self.views_seen = set()
        self.pending = {}  # target name -> sighting not yet stored
        self.candidates = {}  # target name -> (first sighting, pose) waiting for confirmation
        self._closer_done = False  # True while a look that follows a move to confirm a far sighting
        self.ambiguous = {}  # target name -> several sightings that all match
        self._second_looking = False  # True during the look made from a second place
        self._second_places = []  # sighted places already driven around for a second view
        self.completed = []  # (action, value) of successful final-type actions after all targets

    # --- bookkeeping --------------------------------------------------------------
    def _log(self, kind, **details):
        entry = {"kind": kind, **details}
        self.log.append(entry)
        if self.on_log is not None:
            self.on_log(entry)

    def _places(self):
        """Where goto_landmark may go: what this mission found, and what an earlier one stored."""
        return {**self.remembered, **self.landmarks}

    def _missing(self):
        return [name for name in self.required if name not in self.landmarks]

    def _remaining_end_actions(self):
        remaining = list(self.goal.end_actions)
        index = 0
        for done in self.completed:
            if index < len(remaining) and end_action_done(remaining[index], done):
                index += 1
        return remaining[index:]

    # --- main loop ------------------------------------------------------------------
    def run(self, instruction):
        """Run the mission from the current state until it is done, asked, out of budget, stopped, or an action
        is not approved.

        Each step: check stop and time, ask the model for one action (with corrections), refuse a repeated
        action, and either finish (only when every target and end action is done) or act and record the result.
        """
        try:
            if self.approve is not None:
                self._ask_for_view_drives(self._allow_view_drive)
            return self._steps(instruction)
        except NotApproved as refusal:
            return self._not_approved(refusal)
        finally:
            self._end_step_span()  # a step cut short by an exception still ends its span
            if self.approve is not None:
                try:
                    self._ask_for_view_drives(None)
                except OSError as error:  # the next run's clear_stop ends it on the robot too
                    self._log("tool_error", action="view_approval", message=str(error))

    def _steps(self, instruction):
        started = self.clock()
        last = None
        repeats = 0
        if not self.views_seen and not self.executor.stop_requested():
            # The start position is a viewpoint like any other: check it before the first search move.
            self._require(self._describe(Action("look")))
            outcome = self._act(Action("look"))
            self.last_outcome = outcome
            self.history.append(f"look : {outcome}")
            self._log(
                "act",
                step=0,
                action="look",
                args={},
                outcome=outcome,
                pose=[round(v, 2) for v in self.executor.pose] if hasattr(self.executor, "pose") else None,
            )
        for step in range(1, self.max_steps + 1):
            self._step = step
            self._end_step_span()
            if self.tracer is not None:
                self._step_span = self.tracer.start("agent.step", self.mission_id, step=step).enter()
            if self.executor.stop_requested():
                self._log("stop", step=step)
                return self._report("stopped", step - 1, "operator stop")
            if self.clock() - started - self.waited > self.max_seconds:
                return self._report("budget", step - 1, "time budget reached")
            corrected = self._corrected(step)
            if corrected == "home":
                return self._report("corrected", step, "operator correction: returned home")
            if corrected == "done":
                last, repeats = None, 0  # an operator's action is not a model loop
                continue
            action = self._decide(instruction, step)
            if action is None:
                self._log("ask", step=step, reason="no valid action after corrections")
                return self._report("asked", step, "the agent could not choose a valid action")
            # A loop is the same action with the same result. Moving to new places is progress.
            key = (action.name, tuple(sorted(action.args.items())), self.last_outcome)
            repeats = repeats + 1 if key == last else 1
            last = key
            if repeats > self.repeat_limit:
                self._log("ask", step=step, reason="repeated action")
                return self._report("asked", step, f'"{action.name}" repeated {self.repeat_limit} times')
            if action.name == "finish":
                missing, remaining = self._missing(), self._remaining_end_actions()
                if missing or remaining:
                    left = missing + [describe_end_action(e) for e in remaining]
                    self._log("rejected", step=step, reason="finish before the goal was met", missing=left)
                    self.last_outcome = "finish refused: still to do " + ", ".join(left)
                    self.history.append(self.last_outcome)
                    continue
                self._log("finish", step=step)
                return self._report("done", step, "goal met")
            if action.name == "stop":
                self.executor.request_stop()
                continue
            if action.name == "ask_user":
                self._log("ask", step=step, reason=action.args["message"])
                return self._report("asked", step, action.args["message"])
            if action.name not in DEPTH_TOOLS:  # a depth tool only reads the sensors: nothing to approve
                self._require(self._describe(action))
            outcome = self._act(action)
            self._record_completion(action, outcome)
            self.last_outcome = outcome
            self.history.append(f'{action.name} {action.args or ""}: {outcome}'.strip())
            self._log(
                "act",
                step=step,
                action=action.name,
                args=action.args,
                outcome=outcome,
                pose=[round(v, 2) for v in self.executor.pose] if hasattr(self.executor, "pose") else None,
            )
        return self._report("budget", self.max_steps, "step budget reached")

    # --- operator corrections -----------------------------------------------------
    def _corrected(self, step):
        """Run the operator's approved correction at this safe point: "done", "home", or None when there is none.

        It passes the same checks as a model action (parse_action, the operating envelope); a refusal means no motion
        and the model goes on. Not asked again under per-action approval: the operator approved this exact effect.
        """
        if self.correction_source is None:
            return None
        correction = self.correction_source()
        if correction is None:
            return None
        name = "goto_zone"
        zone = correction.args.get("zone")
        try:
            if correction.action not in ("goto_zone", "return_home") or not zone:
                raise RejectedInput(TOOL_UNKNOWN, f'A correction "{correction.action}" has no meaning for the agent.')
            answer = json.dumps({"action": name, "args": {"zone": zone}})
            action = parse_action(answer, zones=self.zones, landmarks=sorted(self._places()))
            if self.actions is not None and action.name not in self.actions:
                raise RejectedInput(TOOL_UNKNOWN, f'Action "{action.name}" is outside the operating envelope.')
        except RejectedInput as error:
            self._log("correction", step=step, outcome="failed", reason=error.code, message=error.message)
            self._log("rejected", step=step, reason=error.code, message=error.message)
            return None
        outcome = self._act(action)
        self.last_outcome = outcome
        self.history.append(f"operator correction, goto_zone {action.args}: {outcome}")
        self._log("act", step=step, action=action.name, args=action.args, outcome=outcome, corrected=True)
        self._log(
            "correction", step=step, outcome="done" if outcome == "arrived" else "failed",
            reason=None if outcome == "arrived" else FAILURE_REASONS.get(outcome),
        )
        return "home" if correction.action == "return_home" and outcome == "arrived" else "done"

    # --- per-action approval --------------------------------------------------------
    def _describe(self, action):
        """What the operator is asked to approve, including whether the robot moves."""
        if action.name == "look":
            return "look: the robot turns to see around it and checks for the targets; a drive is asked separately"
        if action.name == "search_step":
            strategy = action.args["strategy"] if self.views_seen else "greedy"  # as _search does
            return f"search_step ({strategy}): drive to a new viewpoint"
        if action.name == "goto_zone":
            return f'goto_zone: drive to the zone "{action.args["zone"]}"'
        if action.name == "goto_landmark":
            landmark = self._places()[action.args["landmark"]]
            where = f'({landmark["x"]:.1f}, {landmark["y"]:.1f})'
            return f'goto_landmark: drive to "{action.args["landmark"]}" at {where}'
        if action.name == "rotate":
            return f'rotate: turn by {action.args["degrees"]:g} degrees'
        if action.name == "remember":
            hit = self.pending.get(action.args["name"])
            where = f' at ({hit["x"]:.1f}, {hit["y"]:.1f})' if hit else ""
            return f'remember: store "{action.args["name"]}"{where}; the robot does not move'
        return f"{action.name} {action.args}"

    def _ask_for_view_drives(self, handler):
        """A robot that drives on its own inside a look (the real one) asks `handler` first. A robot that cannot
        be told to ask raises, and the run does not go on."""
        if hasattr(self.executor, "set_view_drive_handler"):
            self.executor.set_view_drive_handler(handler)

    def _allow_view_drive(self, text):
        """Ask for a drive the robot wants during a look. False skips it: the search ran out of time."""
        self._require(text)
        return not self._search_expired()

    def _require(self, text):
        """Wait until the operator allows what `text` describes; raise NotApproved otherwise.

        Asked in the middle of a search (a drive to see better), the search limit is held while waiting. Nothing is
        asked once the search ran out of time: the caller then starts no drive.
        """
        if self.approve is None:
            return
        left = None
        if self._search_until is not None:
            left = self._search_until - self.clock()
            if left <= 0 or self._lift_robot_limit():
                self._search_until = self.clock()
                return
        asked = self.clock()
        answer = self.approve(text, lambda: self._log("approval", step=self._step, text=text))
        seconds = self.clock() - asked
        self.waited += seconds
        self._log("approval_answer", step=self._step, text=text, answer=answer, seconds=round(seconds, 1))
        if answer not in ALLOWS:
            raise NotApproved(answer, text)
        if self.executor.stop_requested():  # Stop arrived together with the approval: Stop wins
            raise NotApproved(STOPPED, text)
        if left is not None:
            self._search_until = self.clock() + left
            if hasattr(self.executor, "start_search"):
                self.executor.start_search(left)

    def _lift_robot_limit(self):
        """Lift the robot's search limit while an answer is awaited. True when the robot says it was reached."""
        if not hasattr(self.executor, "end_search"):
            return False
        return bool(self.executor.end_search())

    def _not_approved(self, refusal):
        if refusal.answer == STOPPED:
            self._log("stop", step=self._step)
            return self._report("stopped", self._step, "operator stop")
        why = "the operator denied" if refusal.answer == DENIED else "nobody answered in time for"
        reason = f"{why}: {refusal.text}"
        self._log("not_approved", step=self._step, reason=reason)
        return self._report("not_approved", self._step, reason)

    def _record_completion(self, action, outcome):
        """Final actions count only after every target is found, and only when they succeeded."""
        if self._missing() or outcome not in ("arrived", "turned"):
            return
        value = {
            "goto_landmark": action.args.get("landmark"),
            "goto_zone": action.args.get("zone"),
            "rotate": action.args.get("degrees"),
        }.get(action.name)
        if value is not None:
            self.completed.append((action.name, value))

    def _offered_depth_tools(self):
        """The depth tools the model may use: those the operating envelope lists and the robot can do."""
        if self.actions is None:
            return ()
        return tuple(name for name in DEPTH_TOOLS if name in self.actions and hasattr(self.executor, name))

    def _depth_tool(self, action):
        """Run one read-only depth tool and say the answer in words for the model."""
        if action.name == "measure_distance":
            metres = self.executor.measure_distance()
            return "nothing measurable ahead (no valid depth)" if metres is None else f"{metres:.2f} m to what is ahead"
        if action.name == "check_clearance":
            reach = action.args["meters"]
            clear, nearest = self.executor.check_clearance(reach)
            if clear is None:
                return f"clearance unknown: no valid depth in the way ahead for {reach:g} m"
            return (f"the way ahead is clear for {reach:g} m" if clear
                    else f"blocked: something {nearest:.2f} m ahead, within {reach:g} m")
        found = self.executor.query_3d_map(action.args["label"])
        if not found:
            return f'no 3D object "{action.args["label"]}" seen yet'
        return "; ".join(
            f'{o["label"]} at ({o["x"]:.1f}, {o["y"]:.1f}), height {o["z"]:.2f} m, {o["distance_m"]:.1f} m away '
            f'(seen {o["sightings"]}x)' for o in found)

    def _decide(self, instruction, step):
        """Ask for one valid action. On a bad answer or a failed call, retry up to `corrections` times."""
        prompt = action_prompt(
            instruction,
            self.zones,
            sorted(self.landmarks),  # what was found: remembered places are in the hint, not in this list
            self.last_outcome,
            self.history,
            hint=self._next_step_hint(),
            depth_tools=self._offered_depth_tools(),
        )
        for attempt in range(self.corrections + 1):
            try:
                with self._span("vlm.decide", step=step, attempt=attempt):
                    answer = self.executor.decide(prompt)
            except (OSError, TimeoutError) as error:
                # The model server failed (HTTP 500, timeout, refused). Count it as a failed attempt.
                self._log("tool_error", step=step, action="decide", message=str(error))
                continue
            try:
                action = parse_action(answer, zones=self.zones, landmarks=sorted(self._places()))
                if self.actions is not None and action.name not in self.actions:
                    raise RejectedInput(TOOL_UNKNOWN, f'Action "{action.name}" is outside the operating envelope.')
                return action
            except RejectedInput as error:
                self._log("rejected", step=step, attempt=attempt, reason=error.code, message=error.message)
                prompt = prompt + f"\nYour last answer was rejected: {error.code}. {error.message} Answer again."
        return None

    def _remembered_target(self):
        """A missing target that an earlier mission stored and this one has not driven to yet, or None."""
        for name in self._missing():
            if name in self.remembered and name not in self._rechecked:
                return name
        return None

    def _next_step_hint(self):
        """A fact from the state, not a decision: what is still open, in the order it must be done."""
        if self.ambiguous:
            name = next(iter(self.ambiguous))
            return (
                f'{len(self.ambiguous[name])} candidates match "{name}": choose ask_user so the operator '
                "can say which one."
            )
        if self.pending:
            name = next(iter(self.pending))
            return f'"{name}" is in view and not stored yet: choose remember with name "{name}".'
        stale = self._remembered_target()
        if stale:
            place = self.remembered[stale]
            moved = " It was seen to move before." if place.get("moved") else ""
            return (
                f'"{stale}" was stored by an earlier mission at ({place["x"]:.1f}, {place["y"]:.1f}) and may have '
                f'moved.{moved} It is not found until you see it again: choose goto_landmark "{stale}", then look.'
            )
        if not self._missing():
            remaining = self._remaining_end_actions()
            if remaining:
                return f"Every target is stored. Next required step: {describe_end_action(remaining[0])}."
            return "Every target is stored and every final step is done: choose finish."
        if self.last_outcome.startswith(("moved to a new viewpoint", "arrived")):
            return "You are at a position you have not checked yet: choose look."
        if self.last_outcome.startswith("no unexplored viewpoints left"):
            return "Every viewpoint has been searched: choose ask_user to report what was not found."
        if self.last_outcome.startswith(SEARCH_TIMED_OUT):
            return "The last search ran out of time: choose search_step to reach a new position."
        if self.last_outcome.startswith("no target in view"):
            return "Nothing is in view here: choose search_step to reach a new position."
        return ""

    # --- actions --------------------------------------------------------------------
    def _act(self, action):
        # A failed sensor or action is an outcome the agent can react to, not the end of the mission.
        searching = action.name in SEARCH_ACTIONS
        failure = None
        try:
            self._limit_search(searching)
            with self._span(f"tool.{action.name}"):
                outcome = self._perform(action)
        except (PerceptionError, TimeoutError, OSError) as error:
            self._log("tool_error", action=action.name, message=str(error))
            code = getattr(error, "code", None)  # a sensor reason from the robot, when it gave one
            if code:
                self._log("rejected", reason=code, message=str(error))
            failure = outcome = f"{action.name} failed: {error}"
        finally:
            timed_out = self._end_search() if searching else False
        # What a late search still achieved is kept: a sighting to store, or the arrival at the viewpoint.
        if timed_out and not (self.pending or self.ambiguous or outcome == "moved to a new viewpoint"):
            self._log("rejected", reason="TASK_SEARCH_TIMEOUT", message=self._timed_out_outcome())
            return self._timed_out_outcome()
        if failure:
            return failure
        reason = FAILURE_REASONS.get(outcome)
        if reason:
            note = getattr(self.executor, "last_navigate_note", "")  # why the drive did not arrive, when it is known
            said = f"{outcome}: {note}" if note and reason == NAV_REASON else outcome
            self._log("rejected", reason=reason, message=said)
        return outcome

    def _limit_search(self, searching):
        """Start the time limit of a search action, here and on the robot. Any other action first lifts a limit
        that an earlier search could not lift (the robot was unreachable), so that it is not cut short."""
        if not searching:
            if hasattr(self.executor, "end_search"):
                self.executor.end_search()
            return
        self._search_until = self.clock() + self.search_seconds
        if hasattr(self.executor, "start_search"):
            self.executor.start_search(self.search_seconds)

    def _timed_out_outcome(self):
        return f"{SEARCH_TIMED_OUT} {self.search_seconds / 60:g}-minute limit"

    def _search_expired(self):
        return self._search_until is not None and self.clock() >= self._search_until

    def _end_search(self):
        """Lift the limit. True when the search reached it, by this clock or by the robot's."""
        reached = self._search_expired()
        self._search_until = None
        if hasattr(self.executor, "end_search"):
            try:
                reached = bool(self.executor.end_search()) or reached
            except (TimeoutError, OSError) as error:
                self._log("tool_error", action="end_search", message=str(error))
        return reached

    def _perform(self, action):
        if action.name == "look":
            # A failed look (depth or model) is retried once at the same viewpoint before it counts as a miss.
            try:
                return self._look()
            except (PerceptionError, TimeoutError, OSError) as error:
                if self._search_expired():
                    raise
                self._log("tool_error", action="look", message=f"retry after: {error}")
                return self._look()
        if action.name == "search_step":
            return self._search(action.args["strategy"])
        if action.name == "goto_zone":
            target = self.executor.zone(action.args["zone"])
            return "arrived" if target and self.executor.navigate(target) else "navigation failed"
        if action.name == "goto_landmark":
            name = action.args["landmark"]
            landmark = self._places()[name]
            if name in self.remembered and name not in self.landmarks:
                self._rechecked.add(name)
            return "arrived" if self.executor.navigate((landmark["x"], landmark["y"])) else "navigation failed"
        if action.name == "rotate":
            return "turned" if self.executor.rotate(action.args["degrees"]) else "rotation failed"
        if action.name == "remember":
            return self._remember(action.args["name"])
        if action.name in DEPTH_TOOLS:
            if action.name not in self._offered_depth_tools():
                return f"{action.name} is not available on this robot"
            return self._depth_tool(action)
        return "done"

    def _look(self):
        """Check every target still missing whose anchor is known; keep all sightings for remember()."""
        lookable = [
            self.targets[name]
            for name in self._missing()
            if not self.targets[name].relation or self.targets[name].relation_to in self.landmarks
        ]
        if not lookable:
            return "nothing left to look for"
        queries = list(dict.fromkeys((spec.label, tuple(spec.attributes)) for spec in lookable))
        if hasattr(self.executor, "scan"):
            # The robot turns through all headings at this viewpoint: a camera sees only one direction.
            sightings = self.executor.scan(queries)
            for code in getattr(self.executor, "last_reasons", []):
                self._log("rejected", reason=code, message="sensor view skipped")
        else:
            sightings = {query: self.executor.look(query[0], list(query[1])) for query in queries}
        self.pending, self.ambiguous = {}, {}
        unconfirmed = []  # sightings that still need a second view
        stored = [(lm["label"], lm["x"], lm["y"]) for lm in self.landmarks.values()]
        for spec in lookable:
            # Skip sightings of an object already stored under the same label (a chair stored is not a second chair).
            hits = [
                h
                for h in sightings.get((spec.label, tuple(spec.attributes)), [])
                if not any(label == h["label"] and math.hypot(h["x"] - x, h["y"] - y) <= 0.3 for label, x, y in stored)
            ]
            hits = self._plausible(hits)
            if spec.relation:
                anchor = self.landmarks[spec.relation_to]
                hits = [h for h in hits if relation_holds(spec, h, anchor)]
                if len(hits) > 1:
                    self.ambiguous[spec.name] = hits
                    self._log("rejected", reason="TASK_RELATION_AMBIGUOUS", message=spec.name)
                    continue
            # Only sightings close enough to read reliably can become a landmark (depth is unreliable far away).
            pose = self.executor.pose if hasattr(self.executor, "pose") else (0.0, 0.0)
            # On the robot (confirm_sightings) a landmark is stored only from close range; otherwise from the
            # landmark range. A sighting farther than that is checked from closer by moving, then looked at again.
            near_limit = CLOSE_RANGE_M if getattr(self.executor, "confirm_sightings", False) else MAX_LANDMARK_RANGE_M
            near = [h for h in hits if math.hypot(h["x"] - pose[0], h["y"] - pose[1]) <= near_limit]
            far = [
                h for h in hits if near_limit < math.hypot(h["x"] - pose[0], h["y"] - pose[1]) <= FAR_SIGHTING_M
            ]
            if not near and far:
                if self._closer_done:
                    return "a far sighting stays unconfirmed after moving closer"
                best_far = min(far, key=lambda h: (h["x"] - pose[0]) ** 2 + (h["y"] - pose[1]) ** 2)
                return self._closer_look(best_far, pose)
            hits = near
            if hits:
                best = min(hits, key=lambda h: (h["x"] - pose[0]) ** 2 + (h["y"] - pose[1]) ** 2)
                # The robot's sightings are noisy: they need a second agreeing sighting. The mock world is exact.
                if not getattr(self.executor, "confirm_sightings", False) or self._confirms(spec.name, best, pose):
                    self.pending[spec.name] = best
                else:
                    unconfirmed.append(best)
        if unconfirmed and not self.pending and not self.ambiguous:
            outcome = self._second_look(unconfirmed[0])
            if outcome is not None:
                return outcome
        parts = [self._in_view()] if self.pending else []
        parts += [f"{len(hits)} candidates for {name}" for name, hits in self.ambiguous.items()]
        return "; ".join(parts) if parts else "no target in view"

    def _plausible(self, hits):
        """With size_check on, drop a sighting whose measured size cannot be the thing named (plan 10.4)."""
        if not self.size_check:
            return hits
        kept = []
        for hit in hits:
            if size_plausible(hit["label"], hit.get("width_m"), hit.get("height_m")):
                kept.append(hit)
            else:
                self._log("rejected", reason=DEPTH_SIZE_IMPLAUSIBLE,
                          message=f'{hit["label"]} measures {hit["width_m"]:.2f} x {hit["height_m"]:.2f} m')
        return kept

    def _closer_look(self, sighting, pose):
        """Move to a point APPROACH_STANDOFF_M in front of a far sighting, then look again from there (once)."""
        dx, dy = pose[0] - sighting["x"], pose[1] - sighting["y"]
        distance = math.hypot(dx, dy) or 1.0
        target = (
            sighting["x"] + dx / distance * APPROACH_STANDOFF_M,
            sighting["y"] + dy / distance * APPROACH_STANDOFF_M,
        )
        self._require(
            f'move closer to a sighting at ({sighting["x"]:.1f}, {sighting["y"]:.1f}): drive to '
            f"({target[0]:.1f}, {target[1]:.1f}) and look again"
        )
        if self._search_expired():
            return self._timed_out_outcome()
        self._closer_done = True
        try:
            if not self.executor.navigate(target):
                return "moving closer to confirm failed"
            return "moved closer to confirm; " + self._look()
        finally:
            self._closer_done = False

    def _second_look(self, sighting):
        """Drive to another place around a sighting that awaits confirmation, face it and look again; try one more
        place when that look does not confirm it. Without this the confirmation waited for the search to pass the
        object again. None when no such drive is made."""
        if self._second_looking or not getattr(self.executor, "second_views", False):
            return None
        spot = (sighting["x"], sighting["y"])
        if len(self._second_places) >= SECOND_VIEWS_PER_MISSION or any(
            math.dist(spot, place) < SECOND_VIEW_SPACING_M for place in self._second_places
        ):
            return None
        looked_from = [tuple(self.executor.pose)] if hasattr(self.executor, "pose") else []
        outcome = None
        for _try in range(SECOND_VIEW_TRIES):
            if self.executor.stop_requested() or self._search_expired():
                break
            target = self.executor.second_view(spot, avoid=looked_from)
            if target is None:
                break
            if outcome is None:
                self._second_places.append(spot)
            looked_from.append(tuple(target))
            self._require(
                f"second view of a sighting at ({spot[0]:.1f}, {spot[1]:.1f}): drive to "
                f"({target[0]:.1f}, {target[1]:.1f}) and look again"
            )
            if self._search_expired():
                break
            if not self.executor.navigate(target):
                outcome = "no target in view: the drive to a second view failed"
                continue
            if hasattr(self.executor, "face"):
                self.executor.face(spot)  # a drive ends facing along the map's x axis, not toward the sighting
            self._second_looking = True
            try:
                outcome = self._look() + " (from a second place)"
            finally:
                self._second_looking = False
            if self.pending or self.ambiguous:
                break
        return outcome

    def _confirms(self, name, sighting, pose):
        """A sighting becomes usable only after a second, agreeing sighting from a place far enough away.

        A single detection can be a different object at the same distance (seen once, it looked like the
        chair). Two sightings from different places that place the object at the same spot are much harder
        to get by mistake.
        """
        earlier = self.candidates.get(name)
        if earlier is None:
            self.candidates[name] = (sighting, tuple(pose))
            return False
        first, first_pose = earlier
        far_enough = math.hypot(pose[0] - first_pose[0], pose[1] - first_pose[1]) >= CONFIRM_BASELINE_M
        agree = math.hypot(sighting["x"] - first["x"], sighting["y"] - first["y"]) <= CONFIRM_AGREE_M
        if far_enough and agree:
            del self.candidates[name]
            return True
        if not agree:
            self.candidates[name] = (sighting, tuple(pose))  # a new candidate; restart the check
        return False

    def _in_view(self):
        return "; ".join(f'{name} in view at ({hit["x"]:.1f}, {hit["y"]:.1f})' for name, hit in self.pending.items())

    def _remember(self, name):
        hit = self.pending.pop(name, None)
        if hit is None:
            return "nothing to remember"
        photo = hit.get("photo", "") or ""
        declined = self._declined(name, hit, photo)
        if declined:
            return declined
        sha = _sha256(photo) if photo else ""
        stored = time.time()
        self.landmarks[name] = {
            "label": hit["label"], "x": hit["x"], "y": hit["y"], "photo": photo, "sha256": sha,
            "time": time.strftime("%H:%M:%S UTC", time.gmtime(stored)),  # shown on the report page
        }
        if self.landmark_store is not None:
            from vlm_nav.memory import Landmark

            self.landmark_store.add(
                Landmark(
                    name=name, label=hit["label"], x=hit["x"], y=hit["y"], photo=photo, sha256=sha, found_at=stored
                )
            )
        rest = self._in_view()
        return f"{name} stored" + (f"; {rest}" if rest else "")

    def _declined(self, name, hit, photo):
        """With the "ask" policy: ask before storing a sighting whose identity check did not name the object.

        Returns a refusal text when the operator did not allow it, else None. "flag" never asks (the report says so).
        """
        from vlm_nav.report import photo_identity_named

        if self.ask_sighting is None or photo_identity_named(photo) is not False:
            return None
        text = (f"The identity check did not name the {hit['label']}; it described it by colour and shape only. "
                f"Store it as {name}?")
        asked = self.clock()
        answer = self.ask_sighting(text, lambda: self._log("approval", step=self._step, text=text))
        seconds = self.clock() - asked
        self.waited += seconds
        self._log("approval_answer", step=self._step, text=text, answer=answer, seconds=round(seconds, 1))
        if answer in ALLOWS:
            return None
        return f"{name} not stored: the operator did not accept a sighting whose identity was not named"

    def _search(self, strategy):
        if not self.views_seen:
            strategy = "greedy"  # the first move follows the planned route, not a random detour
        target = self.executor.search_step(strategy, self.views_seen)
        if target is None:
            return "no unexplored viewpoints left"
        self.views_seen.add(tuple(target))
        return "moved to a new viewpoint" if self.executor.navigate(target) else "viewpoint unreachable"

    def _end_step_span(self, status=None):
        if self._step_span is not None:
            if status not in (None, "done"):
                self._step_span.set(end=status)
            self._step_span.end()
            self._step_span = None

    def _span(self, name, **attrs):
        return self.tracer.span(name, self.mission_id, **attrs) if self.tracer is not None else contextlib.nullcontext()

    def _report(self, status, steps, reason):
        self._end_step_span(status)
        return LoopReport(status=status, steps=steps, reason=reason, landmarks=dict(self.landmarks), log=self.log)
