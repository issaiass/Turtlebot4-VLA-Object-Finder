"""Approval of each agent action (plan section 28, task 28-G.5). Pure logic, no ROS import.

Off by default and chosen per mission. The agent loop asks before every action and waits; the operator answers
through the gateway. One ApprovalGate serves one agent run, so an answer or an "approve all remaining" never carries
into a later run.
"""

import secrets
import threading
import time
from dataclasses import dataclass

from vlm_nav.reasons import RejectedInput, MISSION_STATE_INVALID, TOOL_ARG_INVALID

APPROVAL_SECONDS = 300.0  # an action nobody answers is not run; the mission pauses
APPROVED = "approve"
APPROVED_ALL = "approve_all"  # approves this action and every later one of the same run
DENIED = "deny"
UNANSWERED = "timeout"
STOPPED = "stopped"
AUTOMATIC = "automatic"  # covered by an earlier "approve all remaining"
ANSWERS = (APPROVED, APPROVED_ALL, DENIED)  # what the operator may send
ALLOWS = (APPROVED, APPROVED_ALL, AUTOMATIC)  # results that let the action run


@dataclass
class Pending:
    """The action that waits for the operator."""

    id: str
    text: str
    expires: float  # wall-clock time, for the page
    sighting: bool = False  # a question about a sighting, not an action: "approve all remaining" does not apply


class ApprovalGate:
    """Holds at most one waiting action. `ask` blocks the agent's thread; `answer` and `cancel` release it."""

    def __init__(self, seconds=APPROVAL_SECONDS, clock=time.monotonic, wall=time.time):
        self.seconds = seconds
        self._clock = clock
        self._wall = wall
        self._changed = threading.Condition()
        self._pending = None
        self._answer = None
        self._cancelled = False
        self._all = False

    @property
    def pending(self):
        """The action that can still be answered, or None."""
        with self._changed:
            return None if self._answer is not None or self._cancelled else self._pending

    def ask(self, text, opened=None, abandoned=None, poll=0.5, sighting=False):
        """Wait for the operator's decision on the action described by `text`.

        `opened` is called once the action can be answered. `abandoned` is checked while waiting, and ends the wait
        as a stop. Returns one of ALLOWS, DENIED, UNANSWERED, or STOPPED. Silence never allows the action.
        """
        with self._changed:
            if self._cancelled:
                return STOPPED
            if self._all and not sighting:
                return AUTOMATIC
            self._pending = Pending(secrets.token_hex(8), text, self._wall() + self.seconds, sighting=sighting)
            self._answer = None
        deadline = self._clock() + self.seconds
        try:
            if opened is not None:
                opened()
            while True:
                if abandoned is not None and abandoned():
                    return STOPPED
                with self._changed:
                    if self._cancelled:
                        return STOPPED
                    if self._answer is not None:
                        return self._answer
                    left = deadline - self._clock()
                    if left <= 0:
                        self._pending = None  # closed under the lock: a late answer is refused, not lost
                        return UNANSWERED
                    self._changed.wait(timeout=min(poll, left))
        finally:
            with self._changed:
                self._pending = None

    def answer(self, request_id, decision):
        """The operator's answer to one waiting action. An answer to any other action is refused."""
        if decision not in ANSWERS:
            raise RejectedInput(TOOL_ARG_INVALID, "The decision must be approve, approve_all, or deny.")
        with self._changed:
            waiting = self._pending
            if self._cancelled or waiting is None or waiting.id != request_id or self._answer is not None:
                raise RejectedInput(MISSION_STATE_INVALID, "That action is no longer waiting for an answer.")
            self._answer = decision
            self._all = self._all or (decision == APPROVED_ALL and not waiting.sighting)
            self._changed.notify_all()

    def cancel(self):
        """Stop: release a waiting action without approval, and allow no later one in this run."""
        with self._changed:
            self._cancelled = True
            self._all = False
            self._changed.notify_all()
