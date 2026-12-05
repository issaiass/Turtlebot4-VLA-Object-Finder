"""Asks the navigator, which owns the decision, about the start position. Used by the robot and the gateway."""

import time

from std_srvs.srv import Trigger

from vlm_nav.start_position import parse_report
from vlm_nav_msgs.srv import GetReadiness

READINESS_SERVICE = "/vlm_nav/readiness"
CONFIRM_SERVICE = "/vlm_nav/confirm_start_position"
ANSWER_S = 5.0


class StartPositionClient:
    """The node must be spinning in another thread. Every failure is an OSError: the caller then does not move."""

    def __init__(self, node):
        self._readiness = node.create_client(GetReadiness, READINESS_SERVICE)
        self._confirm = node.create_client(Trigger, CONFIRM_SERVICE)

    def report(self):
        return parse_report(self._ask(self._readiness, GetReadiness.Request()).status_json)

    def confirm(self):
        reply = self._ask(self._confirm, Trigger.Request())
        if not reply.success:
            raise OSError(reply.message or "the navigator refused the confirmation")

    @staticmethod
    def _ask(client, request):
        if not client.wait_for_service(timeout_sec=ANSWER_S):
            raise OSError("the navigator is not available")
        future = client.call_async(request)
        deadline = time.monotonic() + ANSWER_S
        while not future.done():
            if time.monotonic() > deadline:
                client.remove_pending_request(future)
                raise OSError("the navigator did not answer")
            time.sleep(0.02)
        return future.result()
