"""Mission service: runs one mission at a time through an executor (plan epics 1-3, 7).

The service owns the mission state machine, the approval gate, the per-stop checks, the
classification, the PDF, and the email gate. It reaches the robot only through an executor:
`MockExecutor` for tests and mock mode, and a ROS-backed executor in the running system.
"""

import contextlib
import dataclasses
import datetime
import functools
import hashlib
import json
import logging
import os
import sqlite3
import threading
import uuid
from pathlib import Path

from vlm_nav import runindex
from vlm_nav.action_approval import ApprovalGate
from vlm_nav.classify import parse_classification
from vlm_nav.corrections import RETURN_HOME, home_zone, interpret as interpret_correction
from vlm_nav.email_report import send_report
from vlm_nav.mission import Mission, State, Stop, validate_tool_call
from vlm_nav.model_device import MIN_GPU_SHARE
from vlm_nav.observability import Journal
from vlm_nav.tracing import Tracer
from vlm_nav.photos import unused_path
from vlm_nav.plan import labels_prompt, parse_labels, planning_prompt, parse_plan
from vlm_nav.route_order import route_summary
from vlm_nav.reasons import (
    ALL_CODES,
    RejectedInput,
    MISSION_STATE_INVALID,
    MODEL_NOT_ON_GPU,
    POSITION_UNCONFIRMED,
    TOOL_ARG_INVALID,
    TOOL_ARG_OUT_OF_BOUNDS,
    WAYPOINT_OUT_OF_BOUNDS,
    WAYPOINT_UNREACHABLE,
)
from vlm_nav.report import build_report, summary_prompt
from vlm_nav.run_record import RunRecorder

LOG = logging.getLogger(__name__)


SIGHTING_POLICIES = ("flag", "ask")
CORRECTION_SECONDS = 300  # an approved correction not reached in this time is dropped (docs/correction_design.md)
LEASE_LOST = "The gateway lease ran out: the robot lost contact with the gateway and stopped itself."


class MockExecutor:
    """Deterministic stand-in for the robot and the model. Used by tests and mock mode."""

    def __init__(self, zones, scene=None, photo_dir=None, labels=("red chair",)):
        self.zones = zones  # name -> (x, y, yaw)
        self.scene = scene or {}  # zone name -> labels visible there
        self.labels = list(labels)  # what the mock model says the mission asks for
        self.photo_dir = Path(photo_dir) if photo_dir else None
        self.cancelled = False

    def plan(self, prompt):
        """Turn the mission text into an ordered route, check it with the executor, and wait for approval."""
        if prompt.startswith("List the objects"):
            return json.dumps({"labels": self.labels})
        if prompt.startswith("Read this robot mission"):
            return json.dumps({"targets": [{"label": label} for label in self.labels], "end_actions": []})
        return json.dumps({"stops": [{"zone": zone, "reason": f"check {zone}"} for zone in self.zones]})

    def check_route(self, proposed):
        return proposed  # the mock map accepts every stop

    def navigate(self, stop):
        self.cancelled = False
        return True

    def classify(self, stop, labels):
        visible = self.scene.get(stop.reason.replace("check ", ""), [])
        return json.dumps({"objects": [{"label": label, "confidence": 0.9} for label in visible if label in labels]})

    def photo(self, stop):
        if self.photo_dir is None:
            return None
        import cv2
        import numpy as np

        self.photo_dir.mkdir(parents=True, exist_ok=True)
        path = unused_path(self.photo_dir, f"stop{stop.id}")
        cv2.imwrite(str(path), np.full((120, 160, 3), 60 + 20 * stop.id, np.uint8))
        return path

    def summarize(self, prompt):
        return "Mock summary: " + prompt.splitlines()[-1][:200]

    def go_home(self):
        return True

    def cancel(self):
        self.cancelled = True


def _describe_entry(entry):
    kind = entry["kind"]
    if kind == "act":
        return f"{entry['action']}: {entry.get('outcome', '')}"
    if kind == "finish":
        return "Goal met; finished."
    if kind == "ask":
        return f"Asking you: {entry.get('reason', '')}"
    if kind == "approval":
        return f"Waiting for your approval: {entry.get('text', '')}"
    if kind == "approval_answer":
        words = {
            "approve": "Approved", "approve_all": "Approved, with all that follow", "automatic": "Approved earlier",
            "deny": "Denied", "timeout": "Not answered", "stopped": "Stopped while waiting",
        }
        word = words.get(entry["answer"], entry["answer"])
        after = "" if entry["answer"] == "automatic" else f" (after {entry['seconds']:.0f} s)"
        return f"{word}{after}: {entry.get('text', '')}"
    if kind == "not_approved":
        return f"Mission paused: {entry.get('reason', '')}"
    if kind == "tool_error":
        return f"Tool error: {entry.get('message', '')}"
    if kind == "rejected":
        return f"Rejected: {entry.get('reason', '')}"
    return kind


def _recorded(method):
    """Save the mission after the call, also when it is refused or fails (the record, then the run index)."""

    @functools.wraps(method)
    def wrapper(self, mission_id, *args, **kwargs):
        try:
            return method(self, mission_id, *args, **kwargs)
        finally:
            self._save(mission_id)

    return wrapper


class MissionService:
    """Runs missions one at a time: intake, planning, approval, per-stop checks, report, and email.

    The robot is reached only through an executor (MockExecutor in tests, the ROS executor in the container).
    """

    def __init__(self, store, executor, journal=None, clock=None, recording=None, landmark_store=None):
        self.store = Path(store)
        self.executor = executor
        self.journal = journal or Journal(self.store / "journal")
        self.tracer = Tracer(self.store / "traces")  # spans, journal first (plan 27-T)
        self.recorder = RunRecorder(self.store, self.journal)
        self.recording = recording  # mission id -> RunRecording (plan 29-B), or None: runs are not recorded
        # A LandmarkStore (plan 29-M.4), or None: no sighting is kept between missions and no mission looks at one.
        self.landmark_store = landmark_store
        self._camera_check_recorded = None  # checked_at of the last start check of the camera kept in the store
        self.missions = {}
        self.clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))
        self.active = None
        self.executing = set()  # agent missions whose run thread has not finished yet
        self.gates = {}  # mission id -> ApprovalGate of its current run, when every action needs approval
        self.approval_gate = ApprovalGate  # replaced in tests
        self._claim = threading.Lock()
        self._correction_lock = threading.Lock()

    # --- intake -------------------------------------------------------------
    def create(self, text, language="en", approve_actions=False, sighting_policy="flag"):
        """Create a mission from typed text. Empty text is rejected with TRANSCRIPT_EMPTY and journaled.

        `approve_actions` makes every action of an agent run wait for the operator. `sighting_policy` is "flag" (use a
        sighting whose identity was not named and say so in the report) or "ask" (ask the operator before storing it).
        """
        if sighting_policy not in SIGHTING_POLICIES:
            raise RejectedInput(TOOL_ARG_INVALID, "sighting_policy must be flag or ask.")
        if not isinstance(approve_actions, bool):
            raise RejectedInput(TOOL_ARG_INVALID, "approve_actions must be true or false.")
        text = (text or "").strip()
        if not text:
            self.journal.record("-", "typed", "rejected", input_text=text, reason="TRANSCRIPT_EMPTY")
            raise RejectedInput("TRANSCRIPT_EMPTY", "Type or speak a mission first.")
        mission = Mission(
            uuid.uuid4().hex[:12], text, language, approve_actions=approve_actions, sighting_policy=sighting_policy
        )
        self.missions[mission.id] = mission
        created = {"text": text, "language": language}
        if approve_actions:
            created["approve_actions"] = True
        if sighting_policy != "flag":
            created["sighting_policy"] = sighting_policy
        mission.log.append("mission.created", created)
        self.journal.record(mission.id, "typed", "accepted", input_text=text)
        self.recorder.save(mission)
        return mission

    def get(self, mission_id):
        """Return the mission with this id. Unknown ids raise MISSION_STATE_INVALID."""
        if mission_id not in self.missions:
            raise RejectedInput("MISSION_STATE_INVALID", "Unknown mission.")
        return self.missions[mission_id]

    def _save(self, mission_id):
        mission = self.missions.get(mission_id)
        if mission is not None:
            self.recorder.save(mission)

    # --- planning and approval ----------------------------------------------
    @_recorded
    def plan(self, mission_id, zones, zone_poses):
        mission = self.get(mission_id)
        mission.move(State.PLANNING)
        zone_names = {name.lower() for name in zones}
        # A zone is a place, not something to classify: drop any label the model takes from a zone name.
        mission.labels = [
            label for label in parse_labels(self.executor.plan(labels_prompt(mission.text))) if label not in zone_names
        ]
        if mission.labels:
            mission.log.append("agent.decision", {"text": "Looking for: " + ", ".join(mission.labels) + "."})
        else:
            mission.log.append(
                "agent.decision", {"text": "No object named in the mission; nothing will be classified."}
            )
        try:
            text = self.executor.plan(planning_prompt(mission.text, zones, mission.language))
            proposed = parse_plan(text, zone_poses)
        except RejectedInput as error:
            mission.move(State.FAILED)
            self.journal.record(mission.id, "agent", "rejected", reason=error.code, detail={"message": error.message})
            mission.log.append("agent.decision", {"text": error.message, "reason": error.code})
            raise
        try:
            proposed = self.executor.check_route(proposed)  # map and reachability checks (plan section 4)
        except RejectedInput as error:
            mission.move(State.FAILED)
            self.journal.record(mission.id, "robot", "rejected", reason=error.code, detail={"message": error.message})
            mission.log.append("agent.decision", {"text": error.message, "reason": error.code})
            raise
        mission.stops = [Stop(i + 1, p.x, p.y, p.yaw, p.reason) for i, p in enumerate(proposed)]
        mission.route_summary = route_summary(proposed)  # 31-R.2: the order shown, its length, a shorter order if any
        mission.move(State.APPROVING)
        mission.log.append(
            "handoff.request",
            {"kind": "approve_route", "stops": [s.__dict__ | {"checks": list(s.checks)} for s in mission.stops],
             "route": mission.route_summary},
        )
        return mission

    @_recorded
    def plan_agent(self, mission_id, zones, allowed=None):
        """Agent mission: the model reads the instruction into a goal, which the operator approves.

        `allowed` holds the zones of the agent's operating envelope; a goal that sends the robot to another zone is
        refused here, before anyone approves it. None means every zone.
        """
        from vlm_nav.agent_goal import describe_end_action, read_goal

        mission = self.get(mission_id)
        mission.move(State.PLANNING)
        try:
            goal = read_goal(mission.text, zones, ask=self.executor.plan)
            for end in goal.end_actions:
                if allowed is not None and end.action == "goto_zone" and end.value not in allowed:
                    message = f'zone "{end.value}" is outside the operating envelope.'
                    raise RejectedInput(WAYPOINT_OUT_OF_BOUNDS, message)
        except RejectedInput as error:
            mission.move(State.FAILED)
            self.journal.record(mission.id, "agent", "rejected", reason=error.code, detail={"message": error.message})
            mission.log.append("agent.decision", {"text": error.message, "reason": error.code})
            raise
        mission.goal = goal
        for note in goal.notes:  # nothing the parser repaired or left out is silent
            mission.log.append("agent.decision", {"text": f"Goal reading: {note}", "kind": "note"})
        mission.move(State.APPROVING)
        mission.log.append(
            "handoff.request",
            {
                "kind": "approve_goal",
                "targets": [t.name for t in goal.targets],
                "end_actions": [describe_end_action(e) for e in goal.end_actions],
                "notes": list(goal.notes),
            },
        )
        return mission

    def claim_agent_run(self, mission_id):
        """Reserve the mission for one agent run. Two loops must never drive the robot for the same mission."""
        mission = self.get(mission_id)
        with self._claim:
            if mission.state is not State.RUNNING or getattr(mission, "goal", None) is None:
                raise RejectedInput(MISSION_STATE_INVALID, "Approve the goal before running the agent.")
            if self.executing:
                raise RejectedInput(MISSION_STATE_INVALID, "An agent run is still working or stopping; try again.")
            self.executing.add(mission_id)
            if mission.approve_actions or mission.sighting_policy == "ask":  # made here: a Stop right after finds it
                self.gates[mission_id] = self.approval_gate()
        return mission

    def pending_action(self, mission_id):
        """The action of this mission that waits for the operator, or None."""
        gate = self.gates.get(mission_id)
        return None if gate is None else gate.pending

    def answer_action(self, mission_id, request_id, decision):
        """The operator's answer to the waiting action: approve, approve_all, or deny."""
        mission = self.get(mission_id)
        gate = self.gates.get(mission_id)
        if gate is None or mission.state is not State.RUNNING:
            raise RejectedInput(MISSION_STATE_INVALID, "No action of this mission is waiting for an answer.")
        gate.answer(request_id, decision)
        return mission

    @_recorded
    def run_agent(self, mission_id, agent_executor, report_dir=None, claimed=False):
        """Run the approved agent goal; the agent's decisions are copied into the mission's event log.

        A finished agent mission builds its PDF from the landmarks (one page each, with the photo) before it is done.
        `claimed` is True when the caller already reserved the run with claim_agent_run.
        """
        mission = self.get(mission_id) if claimed else self.claim_agent_run(mission_id)
        try:
            return self._run_agent(mission, agent_executor, report_dir)
        finally:
            if mission_id in self.gates:
                del self.gates[mission_id]
            self.executing.discard(mission_id)
            if mission.state is not State.PAUSED:  # a paused mission keeps an approved correction for its Resume
                self.clear_correction(mission)
            mission.log.append("agent.idle", {})  # tells the page that Run may be offered again

    def _run_agent(self, mission, agent_executor, report_dir):
        from vlm_nav.agent_loop import AgentLoop
        from vlm_nav.report import build_report, landmark_stops

        try:
            # A new run starts clean: the robot side clears an earlier stop and resets its per-mission allowances
            # (back-out, better looks, diagnostic frames) and the dashboard marks.
            agent_executor.clear_stop()
            if mission.state is not State.RUNNING:
                agent_executor.request_stop()  # stopped while the allowances were being reset: keep the stop
            gate = self.gates.get(mission.id)

            def ask_operator(text, opened):
                return gate.ask(text, opened=opened, abandoned=lambda: mission.state is not State.RUNNING)

            def ask_sighting(text, opened):
                return gate.ask(
                    text, opened=opened, abandoned=lambda: mission.state is not State.RUNNING, sighting=True
                )

            taken = []

            def take_correction():
                correction = self.take_correction(mission.id)
                if correction is not None:
                    taken.append(correction)
                return correction

            loop = AgentLoop(
                agent_executor, mission.goal, approve=ask_operator if mission.approve_actions else None,
                correction=take_correction, ask_sighting=ask_sighting if mission.sighting_policy == "ask" else None,
                tracer=self.tracer, mission_id=mission.id,
                size_check=os.environ.get("DEPTH_SIZE_CHECK", "0") == "1",  # plan 10.4, off unless chosen
                landmark_store=self.landmark_store,
                trust_stored=False,  # an earlier find may have moved: it is looked at again, never taken as found
            )
            loop.landmarks.update(mission.landmarks)  # a resumed mission keeps what it already found

            def publish(entry):
                if entry["kind"] == "correction" and taken:
                    self.correction_result(mission, taken[-1], entry["outcome"], entry.get("reason"))
                found = len(mission.landmarks)
                mission.landmarks = dict(loop.landmarks)
                self._publish_step(mission, entry)
                if len(mission.landmarks) != found:
                    self.recorder.save(mission)  # a landmark is kept even if the run never ends cleanly

            loop.on_log = publish
            held = None
            try:
                with self._lease(agent_executor) as held, self._run_recorded(mission):
                    report = loop.run(mission.text)
            finally:
                if held is not None and held.lost:
                    mission.log.append("agent.decision", {"text": LEASE_LOST, "kind": "lease_lost"})
        except Exception as error:  # the agent runs in a background thread: never let it fail silently
            mission.log.append("agent.decision", {"text": f"Agent stopped with an error: {error}", "kind": "error"})
            if mission.state is State.RUNNING:
                mission.move(State.PAUSED)
            return None
        # The operator's own choices (stop, no approval, a correction) are not refused inputs.
        if report.status not in ("stopped", "not_approved", "corrected"):
            self.journal.record(
                mission.id,
                "agent",
                "accepted" if report.status == "done" else "rejected",
                reason=None if report.status == "done" else "TASK_TARGET_NOT_FOUND",
                detail={"status": report.status, "steps": report.steps},
            )
        mission.landmarks = report.landmarks
        if mission.state is not State.RUNNING:
            return report  # the operator stopped or ended the mission while the loop was finishing
        if report.status == "done":
            mission.move(State.REPORTING)
            if report_dir is None:
                raise RejectedInput(MISSION_STATE_INVALID, "An agent mission needs a report folder.")
            names = sorted(report.landmarks)
            summary = (
                "The agent confirmed "
                + (", ".join(names) if names else "nothing")
                + ". Positions are in the map frame."
            )
            Path(report_dir).mkdir(parents=True, exist_ok=True)
            out = Path(report_dir) / f"{mission.id}.pdf"
            build_report(out, mission.text, landmark_stops(report.landmarks), summary)
            digest = hashlib.sha256(out.read_bytes()).hexdigest()
            mission.report_path = str(out)
            mission.log.append("tool.result", {"tool": "report", "pdf": out.name, "sha256": digest})
            mission.move(State.DONE)
            self.active = None  # a finished mission releases the one-mission-at-a-time lock
        else:
            mission.move(State.PAUSED)
        return report

    @contextlib.contextmanager
    def _run_recorded(self, mission):
        """Record the run to MCAP when a recorder is set. A recorder that fails is noted in the event log; the run goes
        on."""
        recording = None
        try:
            recording = self.recording(mission.id) if self.recording is not None else None
            if recording is not None:
                recording.start()
        except Exception as error:  # a recorder must never stop a mission
            mission.log.append("recording.failed", {"reason": f"{type(error).__name__}: {error}"})
            recording = None
        try:
            yield
        finally:
            if recording is not None:
                try:
                    saved = recording.stop()
                except Exception as error:
                    saved, recording.error = None, f"{type(error).__name__}: {error}"
                if saved is not None:
                    mission.log.append("recording.saved", {"path": saved["path"], "sha256": saved["sha256"],
                                                           "bytes": saved["bytes"]})
                if saved is None or recording.error:
                    mission.log.append("recording.failed", {"reason": recording.error or "no file"})

    @staticmethod
    def _lease(agent_executor):
        """The gateway lease for one run. A robot reached in the same process (the mock world) needs none."""
        if hasattr(agent_executor, "hold_lease"):
            return agent_executor.hold_lease()
        return contextlib.nullcontext()

    def _publish_step(self, mission, entry):
        """Copy one agent log entry into the mission's event log while the agent runs."""
        if entry["kind"] == "correction":
            return  # the event log has its own correction.result line
        mission.log.append("agent.decision", {"text": _describe_entry(entry), "kind": entry["kind"]})
        if entry["kind"] == "rejected" and entry.get("reason") in ALL_CODES:
            # Every rejected step with a known reason code goes to the journal, not only the final result.
            self.journal.record(
                mission.id,
                "agent",
                "rejected",
                reason=entry["reason"],
                detail={"message": entry.get("message", "")},
            )

    def check_model_device(self, mission_id, agent_executor):
        """Refuse to start an agent run while a model that should be on the GPU is mostly on the CPU.

        Only for an executor with `require_gpu` set (the GPU profile). When the device cannot be read, the run
        is allowed and the timeline says so: this check must not block a robot that would otherwise work.
        """
        if not getattr(agent_executor, "require_gpu", False):
            return
        mission = self.get(mission_id)
        try:
            share = agent_executor.gpu_share()
        except OSError as error:
            share, problem = None, str(error)
        else:
            problem = "no model is loaded yet"
        if share is None:
            mission.log.append("agent.decision", {"text": f"Model device not checked: {problem}", "kind": "warning"})
            return
        if share >= MIN_GPU_SHARE:
            return
        message = (
            f"The model has only {share:.0%} of its memory on the GPU, so replies would be very slow. "
            "Restart the inference service, then run the mission again."
        )
        mission.log.append("agent.decision", {"text": message, "kind": "rejected"})
        self.journal.record(mission.id, "agent", "rejected", reason=MODEL_NOT_ON_GPU, detail={"message": message})
        raise RejectedInput(MODEL_NOT_ON_GPU, message)

    def start_position(self):
        """What the robot says about the position it assumed at its start; None for a robot without that check."""
        if not hasattr(self.executor, "start_position"):
            return None
        try:
            return self.executor.start_position()
        except OSError as error:
            return {"trusted": False, "reason": f"the start position cannot be read: {error}"}

    def check_start_position(self, mission_id):
        """Refuse to run a mission while the robot's start position is not trusted."""
        report = self.start_position()
        if report is None or report["trusted"]:
            return
        mission = self.get(mission_id)
        message = (
            f"The robot does not move: {report['reason']}. Confirm the position if the robot is really where the map "
            "shows it; otherwise restart the whole stack."
        )
        mission.log.append("agent.decision", {"text": message, "kind": "rejected"})
        detail = {"message": message}
        self.journal.record(mission.id, "position", "rejected", reason=POSITION_UNCONFIRMED, detail=detail)
        raise RejectedInput(POSITION_UNCONFIRMED, message)

    def localization(self):
        """30-L: the localization health report, or None for an executor without one (mock runs)."""
        if not hasattr(self.executor, "localization_report"):
            return None
        return self.executor.localization_report()

    def camera_check(self):
        """34-C: the start check of the camera, or None for an executor without one (mock runs) or before it is known.

        The first time a check is seen it is also kept in the store and indexed (plan 34-C.2)."""
        if not hasattr(self.executor, "camera_check_report"):
            return None
        report = self.executor.camera_check_report()
        if report and report.get("checked_at") != self._camera_check_recorded:
            self._camera_check_recorded = report.get("checked_at")
            try:
                runindex.add_camera_check(self.store, report)
            except (ValueError, OSError, sqlite3.Error) as error:  # a check that cannot be kept never stops a request
                LOG.warning("the camera check was not indexed: %s", error)
        return report

    def confirm_start_position(self, confirmed):
        """The operator confirms the assumed position. Needs an explicit yes."""
        if confirmed is not True:
            raise RejectedInput(TOOL_ARG_INVALID, "Confirm that you have checked where the robot is.")
        if not hasattr(self.executor, "confirm_start_position"):
            raise RejectedInput(MISSION_STATE_INVALID, "This robot has no start position to confirm.")
        before = self.start_position()
        try:
            self.executor.confirm_start_position()
        except OSError as error:
            raise RejectedInput(MISSION_STATE_INVALID, f"The position was not confirmed: {error}") from None
        self.journal.record("robot", "position", "accepted", detail={"confirmed_position": before})
        return self.start_position()

    @_recorded
    def approve(self, mission_id):
        """Approve a proposed route or goal. Only one mission may run at a time."""
        mission = self.get(mission_id)
        if mission.state is not State.APPROVING:
            raise RejectedInput(MISSION_STATE_INVALID, "Only a proposed route can be approved.")
        if self.active is not None and self.active != mission.id:
            raise RejectedInput(MISSION_STATE_INVALID, "Another mission is running; this one is queued.")
        self.active = mission.id
        mission.move(State.RUNNING)
        text = "Goal approved." if mission.goal is not None else f"Route approved with {len(mission.stops)} stops."
        mission.log.append("agent.decision", {"text": text})
        return mission

    # --- execution ----------------------------------------------------------
    @_recorded
    def run(self, mission_id):
        """Execute every stop: navigate, stop, detect, photo, classify. Stops on operator stop."""
        mission = self.get(mission_id)
        if mission.state is not State.RUNNING:
            raise RejectedInput(MISSION_STATE_INVALID, "Mission is not running.")
        queue = [stop for stop in mission.stops if stop.status == "pending"]  # a resumed run skips finished stops
        home = False
        while queue and not home:
            if mission.state is not State.RUNNING:
                break  # paused by stop
            queue, home = self._apply_correction(mission, queue)
            if not queue or home:
                continue
            pause = self._check_stop(mission, queue.pop(0))
            self.recorder.save(mission)
            if pause is not None:  # the operator decides: Resume goes on, Cancel ends the mission
                text, reason = pause
                mission.log.append("agent.decision", {"text": text, "reason": reason})
                mission.move(State.PAUSED)
        if mission.state is State.RUNNING:
            got_home = self.executor.go_home()
            timeout = getattr(self.executor, "last_navigate_timeout", "")
            if timeout and mission.state is State.RUNNING:  # it may still be moving: the operator decides
                mission.log.append("agent.decision", {"text": f"On the way home: {timeout}. The mission waits for "
                                                      "the operator.", "reason": WAYPOINT_UNREACHABLE})
                mission.move(State.PAUSED)
            fault = getattr(self.executor, "last_navigate_fault", "")
            if fault and not got_home and mission.state is State.RUNNING:
                note = getattr(self.executor, "last_navigate_note", "")
                mission.log.append("agent.decision", {"text": f"Localization lost on the way home: {note}. The mission "
                                                      "waits for the operator.", "reason": fault})
                mission.move(State.PAUSED)
        if mission.state is State.RUNNING:
            mission.move(State.REPORTING)
        if mission.state is not State.PAUSED:  # a correction approved before Stop still runs after Resume
            self.clear_correction(mission)
        return mission

    def _apply_correction(self, mission, queue):
        """At the top of a stop: run the approved correction on the route. Returns (the stops left, go home now)."""
        correction = self.take_correction(mission.id)
        if correction is None:
            return queue, False
        if correction.action == RETURN_HOME:
            self.correction_result(mission, correction, "done")
            return queue, True
        if correction.action == "skip_stop":
            target = [stop for stop in queue if stop.id == correction.args["stop_id"]]
            if not target:
                self.correction_result(mission, correction, "failed", TOOL_ARG_OUT_OF_BOUNDS)
                return queue, False
            target[0].status = "skipped"
            self.correction_result(mission, correction, "done")
            return [stop for stop in queue if stop is not target[0]], False
        name = correction.args["zone"]
        stop = Stop(id=len(mission.stops) + 1, x=0.0, y=0.0, reason=f"check {name}")
        zone = getattr(self.executor, "zones", {}).get(name)
        if zone is not None:
            stop.x, stop.y, stop.yaw = zone
        mission.stops.append(stop)
        self.correction_result(mission, correction, "done")
        return [stop] + queue, False

    def _check_stop(self, mission, stop):
        """Visit one stop. Returns None, or (text, reason) when the mission must wait for the operator."""
        mission.log.append("tool.call", {"tool": "navigate_to", "args": {"stop_id": stop.id}})
        if not self.executor.navigate(stop):
            note = getattr(self.executor, "last_navigate_note", "") or ""
            fault = getattr(self.executor, "last_navigate_fault", "") or ""
            mission.log.append("tool.result", {"tool": "navigate_to", "ok": False, "stop_id": stop.id,
                                               "note": note, "fault": fault})
            if fault:
                # 30-L.2: the robot does not know where it is. The stop is not failed: it stays pending, and Resume
                # visits it again once the position is confirmed.
                self.journal.record(mission.id, "robot", "rejected", reason=fault, detail={"stop_id": stop.id})
                return (f"Localization lost before stop {stop.id}: {note}. The mission waits for the operator; "
                        "Resume visits this stop again.", fault)
            timeout = getattr(self.executor, "last_navigate_timeout", "")
            if timeout:  # out of time is not unreachable: the stop stays pending, and Resume visits it again
                self.journal.record(mission.id, "robot", "rejected", reason=WAYPOINT_UNREACHABLE,
                                    detail={"stop_id": stop.id})
                return (f"Stop {stop.id}: {timeout}. The mission waits for the operator; Resume visits this stop "
                        "again.", WAYPOINT_UNREACHABLE)
            stop.status = "unreachable"  # 31-RP.2: no route reaches this stop
            reason = getattr(self.executor, "last_navigate_refusal", "") or "WAYPOINT_UNREACHABLE"  # 30-Z: keep-out
            self.journal.record(mission.id, "robot", "rejected", reason=reason, detail={"stop_id": stop.id})
            return (f"Stop {stop.id} is unreachable; the mission waits for the operator.", reason)
        mission.log.append("tool.result", {"tool": "navigate_to", "ok": True, "stop_id": stop.id})
        photo = self.executor.photo(stop)
        if not mission.labels:
            stop.status = "done"
            stop.findings = []
            stop.photo = str(photo) if photo else None
            stop.time = self.clock().strftime("%H:%M:%S")
            return
        validate_tool_call("detect", {"labels": mission.labels})
        mission.log.append("tool.call", {"tool": "detect", "args": {"labels": mission.labels}})
        mission.log.append(
            "tool.result",
            {"tool": "photo", "ok": photo is not None, "stop_id": stop.id, "photo": str(photo) if photo else None},
        )
        text = self.executor.classify(stop, mission.labels)
        try:
            findings = parse_classification(text, mission.labels)
        except RejectedInput as error:
            self.journal.record(
                mission.id, "model", "rejected", input_text=text, reason=error.code, detail={"stop_id": stop.id}
            )
            mission.log.append("agent.decision", {"text": error.message, "reason": error.code})
            findings = []
        stop.status = "done"
        stop.findings = [f.to_dict() for f in findings]
        stop.photo = str(photo) if photo else None
        stop.time = self.clock().strftime("%H:%M:%S")
        mission.log.append("tool.result", {"tool": "classify", "stop_id": stop.id, "findings": stop.findings})
        for finding in findings:
            if finding.verdict != "confirmed":
                mission.log.append(
                    "agent.decision",
                    {"text": f"{finding.label} is {finding.verdict} at stop {stop.id} " f"({finding.confidence:.2f})."},
                )

    # --- corrections (plan section 22) --------------------------------------
    def propose_correction(self, mission_id, text, zones):
        """Turn the operator's words into one proposal and keep it for approval. Nothing moves here (22-H.1, 22-H.2).

        Only a running or paused mission takes a correction. A new proposal replaces one that still waits. Every
        message is journaled, accepted or refused, with the reason code of a refusal.
        """
        mission = self.get(mission_id)
        try:
            if mission.state not in (State.RUNNING, State.PAUSED):
                raise RejectedInput(MISSION_STATE_INVALID, "A correction needs a running or paused mission.")
            proposal = interpret_correction(text, zones, mission.stops)
            if proposal.action == RETURN_HOME and getattr(mission, "goal", None) is not None:
                home = home_zone(zones)
                if home is None:
                    raise RejectedInput(TOOL_ARG_OUT_OF_BOUNDS, "No zone is marked as home (for example, home dock).")
                proposal = dataclasses.replace(
                    proposal, args={"zone": home},
                    effect=f"Drive to {home}, then pause the mission, at the next safe point.",
                )
        except RejectedInput as error:
            self.journal.record(
                mission_id, "operator", "rejected", input_text=text if isinstance(text, str) else None,
                reason=error.code, detail={"kind": "correction", "message": error.message},
            )
            raise
        with self._correction_lock:
            if mission.correction is not None and mission.correction_status == "approved":
                raise RejectedInput(MISSION_STATE_INVALID, "An approved correction is waiting to run; wait for it.")
            replaced = mission.correction
            mission.correction, mission.correction_status, mission.correction_until = proposal, "proposed", None
        if replaced is not None:
            mission.log.append("correction.superseded", {"id": replaced.id})
        mission.log.append("correction.proposed", proposal.to_dict())
        self.journal.record(
            mission_id, "operator", "accepted", input_text=text,
            detail={"kind": "correction", "proposal": proposal.id, "action": proposal.action, "args": proposal.args},
        )
        return proposal

    def correction_view(self, mission):
        """The waiting correction as the page shows it: the proposal, its status, and seconds left once approved."""
        proposal = mission.correction
        if proposal is None:
            return None
        left = None
        if mission.correction_until is not None:
            left = int((mission.correction_until - self.clock()).total_seconds())
            left = left if left > 0 else 0
        return {**proposal.to_dict(), "status": mission.correction_status, "expires_in": left}

    def answer_correction(self, mission_id, proposal_id, approved):
        """The operator's answer to the waiting proposal. Approving does not move anything: the mission takes the
        correction at its next safe point (22-H.3)."""
        mission = self.get(mission_id)
        with self._correction_lock:
            current = mission.correction
            if current is None or current.id != proposal_id or mission.correction_status != "proposed":
                raise RejectedInput(MISSION_STATE_INVALID, "That correction is no longer waiting for an answer.")
            if approved and mission.state not in (State.RUNNING, State.PAUSED):
                raise RejectedInput(MISSION_STATE_INVALID, "A correction needs a running or paused mission.")
            if approved:
                mission.correction_status = "approved"
                mission.correction_until = self.clock() + datetime.timedelta(seconds=CORRECTION_SECONDS)
            else:
                mission.correction = None
        name = "approved" if approved else "denied"
        mission.log.append(f"correction.{name}", {"id": current.id})
        self.journal.record(
            mission_id, "operator", "accepted", detail={"kind": f"correction_{name}", "proposal": current.id}
        )
        return current

    def take_correction(self, mission_id):
        """The approved correction, once, at a safe point; None when there is none. An expired one is dropped."""
        mission = self.get(mission_id)
        with self._correction_lock:
            current = mission.correction
            if current is None or mission.correction_status != "approved":
                return None
            expired = mission.correction_until is not None and self.clock() > mission.correction_until
            mission.correction, mission.correction_until = None, None
        if expired:
            self.correction_result(mission, current, "expired")
            return None
        mission.log.append("correction.executing", current.to_dict())
        self.journal.record(
            mission_id, "agent", "accepted", detail={"kind": "correction_executing", "proposal": current.id}
        )
        return current

    def correction_result(self, mission, correction, outcome, reason=None):
        """Record how a correction ended: done, failed (with a reason code), expired or cleared."""
        mission.log.append("correction.result", {"id": correction.id, "outcome": outcome, "reason": reason})
        failed = outcome in ("failed", "expired")
        self.journal.record(
            mission.id, "agent", "rejected" if failed else "accepted",
            reason=(reason or MISSION_STATE_INVALID) if failed else None,
            detail={"kind": "correction_result", "proposal": correction.id, "outcome": outcome},
        )

    def clear_correction(self, mission):
        """Drop a waiting correction when the mission ends."""
        with self._correction_lock:
            current, mission.correction, mission.correction_until = mission.correction, None, None
        if current is not None:
            self.correction_result(mission, current, "cleared")

    # --- control ------------------------------------------------------------
    def stop(self, mission_id):
        """Pause the mission and cancel the current motion. The mission stays active for resume."""
        mission = self.get(mission_id)
        gate = self.gates.get(mission_id)
        try:
            self.executor.cancel()
            mission.stop()
        finally:
            if gate is not None:  # after the pause, so the released run finds the mission already stopped
                gate.cancel()
            # In the background: writing the record must not delay the Stop that the gateway sends to the robot next.
            threading.Thread(target=self.recorder.save, args=(mission,), daemon=True).start()
        return mission

    @_recorded
    def resume(self, mission_id, confirmed):
        """Resume a paused mission. Needs operator confirmation."""
        mission = self.get(mission_id)
        if confirmed is not True:
            raise RejectedInput(MISSION_STATE_INVALID, "Resuming needs operator confirmation.")
        mission.move(State.RUNNING)
        return mission

    @_recorded
    def cancel(self, mission_id):
        """End a mission that is waiting or paused, and release the one-mission-at-a-time lock."""
        mission = self.get(mission_id)
        if mission.state not in (State.APPROVING, State.PAUSED):
            raise RejectedInput(MISSION_STATE_INVALID, "Stop the mission before ending it.")
        if mission_id in self.executing:
            raise RejectedInput(MISSION_STATE_INVALID, "The robot is still stopping; try again.")
        mission.move(State.CANCELLED)
        self.clear_correction(mission)
        if self.active == mission_id:
            self.active = None
        return mission

    # --- report -------------------------------------------------------------
    @_recorded
    def report(self, mission_id, out_dir):
        """Build the PDF report for a finished route and mark the mission done."""
        mission = self.get(mission_id)
        if mission.state is not State.REPORTING:
            raise RejectedInput(MISSION_STATE_INVALID, "The report is built after the route is finished.")
        findings = [
            {"stop_id": s.id, "reason": s.reason, "findings": s.findings, "photo": s.photo, "time": s.time}
            for s in mission.stops
            if s.findings is not None
        ]
        summary = self.executor.summarize(summary_prompt(mission.text, findings))
        photos = [s for s in findings if s["photo"]]
        out = Path(out_dir) / f"{mission.id}.pdf"
        build_report(out, mission.text, photos, summary)
        digest = hashlib.sha256(out.read_bytes()).hexdigest()
        mission.report_path = str(out)
        mission.log.append("tool.result", {"tool": "report", "pdf": out.name, "sha256": digest})
        mission.move(State.DONE)
        self.active = None
        return out

    def send(self, mission_id, recipient, confirmed, sender, password, log_path, smtp_factory):
        """Email the mission report. Refused unless `confirmed` is true; every attempt is logged."""
        mission = self.get(mission_id)
        if mission.state is not State.DONE or not mission.report_path:
            raise RejectedInput(MISSION_STATE_INVALID, "Build the report before sending it.")
        ok = send_report(
            sender, password, recipient, mission.report_path, mission.id, confirmed, log_path, smtp_factory=smtp_factory
        )
        mission.log.append("tool.result", {"tool": "send", "ok": ok})
        return ok
