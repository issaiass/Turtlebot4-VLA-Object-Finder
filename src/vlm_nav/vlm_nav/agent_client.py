"""Gateway-side client for the agent bridge (epic 2.3). Same methods as RobotExecutor, used by AgentLoop.

Calls raise AgentBridgeError (an OSError) when the bridge is unreachable or refuses the token, so the loop's
existing retry and failure handling applies. Keys and values match what AgentLoop reads.
"""

import json
import types
import urllib.error
import urllib.parse
import urllib.request

from vlm_nav.envelope import parse as parse_envelope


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

    @property
    def world(self):
        """The zone table, as RobotExecutor.world exposes it to AgentLoop. Fetched once from the bridge."""
        if self._world is None:
            zones = self._call("GET", "/zones")["zones"]
            self._world = types.SimpleNamespace(zones={name: tuple(xy) for name, xy in zones.items()})
        return self._world

    def _call(self, method, path, data=None):
        payload = None if data is None else json.dumps(data).encode()
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Content-Type": "application/json", "X-Agent-Token": self.token},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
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

    @property
    def pose(self):
        data = self._call("GET", "/pose")
        return (data["x"], data["y"])

    def zone(self, name):
        target = self._call("GET", "/zone?" + urllib.parse.urlencode({"name": name}))["target"]
        return tuple(target) if target else None

    def navigate(self, target):
        return bool(self._call("POST", "/navigate", {"x": float(target[0]), "y": float(target[1])})["ok"])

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

    def look(self, label, attributes):
        return self._call("POST", "/look", {"label": label, "attributes": list(attributes)})["sightings"]

    def scan(self, queries, headings=8):
        body = {"queries": [{"label": label, "attributes": list(attributes)} for label, attributes in queries]}
        data = self._call("POST", "/scan", body)
        self.last_reasons = list(data.get("reasons", []))
        return {(row["label"], tuple(row["attributes"])): row["sightings"] for row in data["results"]}
