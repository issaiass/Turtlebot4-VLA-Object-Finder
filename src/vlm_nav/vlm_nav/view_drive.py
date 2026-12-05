"""Permission for the drives the robot adds to a look to see better (plan task 28-G.5). Pure logic, no ROS import.

With per-action approval, the robot waits before each such drive. The gateway reads the waiting request through the
agent bridge, asks the operator, and answers. The turns inside a look are part of the approved look and are not asked.
"""

from vlm_nav.action_approval import ALLOWS, APPROVAL_SECONDS, APPROVED, DENIED, UNANSWERED, ApprovalGate
from vlm_nav.reasons import RejectedInput, MISSION_STATE_INVALID

ROBOT_WAIT_S = APPROVAL_SECONDS + 30.0  # longer than the operator has, so that the gateway's answer arrives first


class ViewDrivePermit:
    """Off until `require(True)`. `allow` blocks the robot's look; `answer` and `cancel` release it."""

    def __init__(self, seconds=ROBOT_WAIT_S):
        self.seconds = seconds
        self._gate = None
        self.unanswered = False  # True after a request that nobody answered: the gateway may be gone

    def require(self, required):
        """Start or end asking. A request still waiting is refused."""
        old, self._gate = self._gate, ApprovalGate(seconds=self.seconds) if required else None
        self.unanswered = False
        if old is not None:
            old.cancel()

    @property
    def required(self):
        return self._gate is not None

    def allow(self, text):
        """True when the drive described by `text` may start. Waits for the answer when asking is required."""
        gate = self._gate
        if gate is None:
            return True
        result = gate.ask(text)
        self.unanswered = result == UNANSWERED
        return result in ALLOWS

    def drive(self, text, *, stopped, stop, navigate):
        """Make one added drive, if it is allowed. False when it is not made or fails.

        A skipped drive lets the look go on. A request nobody answered at all calls `stop`: the gateway may be gone.
        """
        if stopped():
            return False
        if not self.allow(text):
            if self.unanswered:
                stop()
            return False
        return not stopped() and bool(navigate())

    def pending(self):
        gate = self._gate
        return None if gate is None else gate.pending

    def answer(self, request_id, allowed):
        gate = self._gate
        if gate is None:
            raise RejectedInput(MISSION_STATE_INVALID, "No drive is waiting for permission.")
        gate.answer(request_id, APPROVED if allowed else DENIED)

    def cancel(self):
        """Stop: refuse a waiting drive and every later one, until asking is started again or ended."""
        if self._gate is not None:
            self._gate.cancel()
