"""Gateway-side client for the agent bridge (epic 2.3). Same methods as RobotExecutor, used by AgentLoop.

Calls raise AgentBridgeError (an OSError) when the bridge is unreachable or refuses the token, so the loop's
existing retry and failure handling applies. Keys and values match what AgentLoop reads.
"""

import contextlib
import json
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request

from vlm_nav.envelope import parse as parse_envelope
from vlm_nav.gateway_lease import LEASE_S, RENEW_S


VIEW_POLL_S = 0.5  # how often a running look is checked for a drive that waits for permission
LONGEST_WAIT_S = 3600.0  # socket limit of a watched look; its own time, waits aside, is still limited by `timeout`


class AgentBridgeError(OSError):
    """The agent bridge is unreachable, or refused the call. `code` is a reason code when the robot gave one."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class RemoteAgentExecutor:
    """Talks to agent_bridge over HTTP with the shared token."""

    def __init__(self, base_url, token, timeout=300.0, two_sightings=False, require_gpu=False):
        if not token:
            raise ValueError("A token is required for the agent bridge.")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        # Experimental, off by default: a landmark needs two agreeing sightings, and the loop drives to get the
        # second one. Off, one sighting within the landmark range is stored.
        self.confirm_sightings = self.second_views = bool(two_sightings)
        self.require_gpu = bool(require_gpu)  # GPU profile: a run is refused while the model is on the CPU
        self._world = None
        self.last_reasons = []  # reason codes of sensor failures during the last scan
        self._view_handler = None  # asked before each drive the robot adds to a look

    @property
    def world(self):
        """The zone table, as RobotExecutor.world exposes it to AgentLoop. Fetched once from the bridge."""
        if self._world is None:
            zones = self._call("GET", "/zones")["zones"]
            self._world = types.SimpleNamespace(zones={name: tuple(xy) for name, xy in zones.items()})
        return self._world

    def _call(self, method, path, data=None, timeout=None):
        payload = None if data is None else json.dumps(data).encode()
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Content-Type": "application/json", "X-Agent-Token": self.token},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            detail, code = "", None
            try:
                parsed = json.loads(error.read() or b"{}")
                detail, code = parsed.get("error", ""), parsed.get("code")
            except (ValueError, AttributeError):
                pass
            raise AgentBridgeError(
                f"agent bridge refused {path}: HTTP {error.code} {detail}".rstrip(), code=code
            ) from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise AgentBridgeError(f"agent bridge unreachable for {path}: {error}") from error

    def gpu_share(self):
        return self._call("GET", "/model_device")["gpu_share"]

    def envelope(self):
        """The robot's operating envelope. None only from a robot without one (the mock world)."""
        data = self._call("GET", "/envelope")["envelope"]
        return parse_envelope(data) if data else None

    def start_search(self, seconds):
        self._call("POST", "/search_limit/start", {"seconds": float(seconds)})

    def end_search(self):
        return bool(self._call("POST", "/search_limit/end", {})["reached"])

    def decide(self, prompt):
        return self._call("POST", "/decide", {"prompt": prompt})["text"]

    def stop_requested(self):
        return bool(self._call("GET", "/stop_requested")["stopped"])

    def request_stop(self):
        return self._call("POST", "/stop", {}).get("motion")  # True when a motion was running

    def clear_stop(self):
        self._call("POST", "/clear_stop", {})

    # The operator's manual takeover (plan task 32-D). The robot side keeps the deadman.
    def manual_start(self):
        return self._call("POST", "/manual/start", {})

    def manual_drive(self, linear, angular):
        self._call("POST", "/manual/drive", {"linear": linear, "angular": angular})

    def manual_end(self):
        return bool(self._call("POST", "/manual/end", {})["was_active"])

    def manual_state(self):
        return self._call("GET", "/manual/state")

    # --- depth tools (plan 10.4), read-only --------------------------------------------------------------------
    def measure_distance(self):
        return self._call("GET", "/depth/distance").get("distance_m")

    def check_clearance(self, meters):
        data = self._call("GET", f"/depth/clearance?meters={float(meters):g}")
        return data.get("clear"), data.get("nearest_m")

    def query_3d_map(self, label):
        return self._call("GET", "/depth/objects?" + urllib.parse.urlencode({"label": label})).get("objects", [])

    @property
    def pose(self):
        data = self._call("GET", "/pose")
        return (data["x"], data["y"])

    def zone(self, name):
        target = self._call("GET", "/zone?" + urllib.parse.urlencode({"name": name}))["target"]
        return tuple(target) if target else None

    def navigate(self, target):
        answer = self._call("POST", "/navigate", {"x": float(target[0]), "y": float(target[1])})
        self.last_navigate_note = str(answer.get("note") or "")  # why it did not arrive, when the robot knows
        return bool(answer["ok"])

    def rotate(self, degrees):
        return bool(self._call("POST", "/rotate", {"degrees": float(degrees)})["ok"])

    def search_step(self, strategy, visited):
        points = [[float(x), float(y)] for x, y in visited]
        target = self._call("POST", "/search_step", {"strategy": strategy, "visited": points})["target"]
        return tuple(target) if target else None

    def second_view(self, spot, avoid=()):
        body = {"x": float(spot[0]), "y": float(spot[1]), "avoid": [[float(x), float(y)] for x, y in avoid]}
        target = self._call("POST", "/second_view", body)["target"]
        return tuple(target) if target else None

    def face(self, spot):
        return bool(self._call("POST", "/face", {"x": float(spot[0]), "y": float(spot[1])})["ok"])

    @contextlib.contextmanager
    def hold_lease(self, seconds=LEASE_S, every=RENEW_S):
        """Hold the gateway lease while the block runs: without renewals the robot stops itself.

        Yields an object whose `lost` is True, after the block, when the lease ran out or its end could not be asked.
        """
        self._call("POST", "/lease/start", {"seconds": seconds})
        held, done = types.SimpleNamespace(lost=False), threading.Event()

        def renew():
            while not done.wait(every):
                try:
                    held.lost = self._call("POST", "/lease/renew", {}, timeout=every)["expired"] or held.lost
                except OSError:
                    pass  # the robot decides: without renewals it stops

        thread = threading.Thread(target=renew, daemon=True)
        thread.start()
        try:
            yield held
        finally:
            done.set()
            thread.join()
            try:
                held.lost = self._call("POST", "/lease/end", {})["expired"] or held.lost
            except OSError:
                held.lost = True

    def set_view_drive_handler(self, handler):
        """Make the robot ask before each drive it adds to a look. `handler(text)` returns True to allow it, False
        to skip it, or raises to end the run; the robot is then stopped. None ends the asking."""
        self._call("POST", "/view_approval", {"required": handler is not None})
        self._view_handler = handler

    def _looking(self, path, body):
        """A look or scan. While it runs, a drive the robot wants to add is put to the handler, in this thread."""
        handler = self._view_handler
        if handler is None:
            return self._call("POST", path, body)
        results, failures = [], []

        def request():
            try:
                results.append(self._call("POST", path, body, timeout=LONGEST_WAIT_S))
            except Exception as error:  # handed to the calling thread
                failures.append(error)

        worker = threading.Thread(target=request, daemon=True)
        started, waited, asked = time.monotonic(), 0.0, set()
        worker.start()
        while worker.is_alive():
            worker.join(VIEW_POLL_S)
            if not worker.is_alive():
                break
            if time.monotonic() - started - waited > self.timeout:
                raise AgentBridgeError(f"agent bridge gave no answer for {path} in {self.timeout:.0f} s")
            try:
                pending = self._call("GET", "/view_approval/pending")["pending"]
            except AgentBridgeError:
                continue  # unanswered, the robot does not drive; the look itself reports a lost bridge
            if not pending or pending["id"] in asked:
                continue
            asked.add(pending["id"])
            asked_at = time.monotonic()
            try:
                allow = bool(handler(pending["text"]))
            except BaseException:
                self._end_refused_look(worker)
                raise
            waited += time.monotonic() - asked_at
            try:
                self._call("POST", "/view_approval/answer", {"id": pending["id"], "allow": allow})
            except AgentBridgeError:
                pass  # the robot no longer waits (stopped, or the answer was lost): it does not drive
        if failures:
            raise failures[0]
        return results[0]

    def _end_refused_look(self, worker):
        """The drive was refused: stop the robot, which releases the waiting look, and let that look end."""
        try:
            self.request_stop()
        except AgentBridgeError:
            pass  # unanswered, the robot does not drive
        worker.join(self.timeout)

    def look(self, label, attributes):
        return self._looking("/look", {"label": label, "attributes": list(attributes)})["sightings"]

    def scan(self, queries, headings=8):
        body = {"queries": [{"label": label, "attributes": list(attributes)} for label, attributes in queries]}
        data = self._looking("/scan", body)
        self.last_reasons = list(data.get("reasons", []))
        return {(row["label"], tuple(row["attributes"])): row["sightings"] for row in data["results"]}
