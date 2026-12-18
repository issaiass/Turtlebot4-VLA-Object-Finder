"""HTTP bridge from the gateway to the robot agent (epic 2.3). Runs in the application container.

The gateway is the only client. The bridge binds to 127.0.0.1, and every call except /health needs the
shared token in the X-Agent-Token header. Motion calls share one lock, so two goals never drive at once.
Stop does not take that lock: an operator stop reaches the robot while a navigation goal is running. Nor do the
view_approval calls, which answer a look that waits for permission to drive.
"""

import argparse
import hmac
import os
import sys
import threading
import time
from pathlib import Path

from flask import Flask, jsonify, request

from vlm_nav.envelope import EnvelopeError, load_checked
from vlm_nav.gateway_lease import LONGEST_LEASE_S, Lease
from vlm_nav.perception import SensorReason
from vlm_nav.reasons import POSITION_UNCONFIRMED, RejectedInput

TOKEN_HEADER = "X-Agent-Token"
EXIT_NOT_STARTED = 2  # the bridge never served: a refused configuration, or a robot that did not become ready
LEASE_CHECK_S = 0.2
MOTION_PATHS = frozenset({"/navigate", "/rotate", "/face", "/look", "/scan", "/search_step"})


def restart_needed(returncode):
    """Whether the application must restart after the bridge exited: yes when it may have left a drive running."""
    return returncode != EXIT_NOT_STARTED


class BadRequest(ValueError):
    """The caller sent a malformed request (HTTP 400). Robot errors are not BadRequest: they are HTTP 500."""


def create_bridge(executor, token, zones=None):
    """Flask app that exposes the executor methods the agent loop uses. `token` is required."""
    if not token:
        raise ValueError("AGENT_TOKEN is required for the agent bridge.")
    app = Flask("vlm_agent_bridge")
    motion = threading.Lock()
    zone_poses = dict(zones or {})

    def lease_expired():
        print("GATEWAY_LEASE_EXPIRED: the gateway did not renew its lease; the robot is stopped", flush=True)
        executor.request_stop()

    lease = Lease(on_expire=lease_expired)
    app.config["lease"] = lease

    def watch_lease():
        while True:
            time.sleep(LEASE_CHECK_S)
            try:
                lease.check()
            except Exception as error:  # noqa: BLE001 - the watch must go on for later runs
                print(f"GATEWAY_LEASE_EXPIRED: stopping the robot failed: {error}", flush=True)

    threading.Thread(target=watch_lease, daemon=True).start()

    @app.before_request
    def require_token():
        if request.path == "/health":
            return None
        supplied = request.headers.get(TOKEN_HEADER, "")
        if not hmac.compare_digest(supplied.encode(), token.encode()):
            return jsonify({"error": "unauthorized"}), 401
        return None

    # Robot side of the start position check: an executor that has it refuses every motion while it is untrusted.
    @app.before_request
    def require_start_position():
        if request.path not in MOTION_PATHS or not hasattr(executor, "start_position_trusted"):
            return None
        try:
            if executor.start_position_trusted():
                return None
            message = "The robot's start position is not confirmed; it does not move."
        except OSError as error:
            message = f"The robot's start position cannot be read: {error}"
        return jsonify({"error": message, "code": POSITION_UNCONFIRMED}), 409

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise BadRequest("A JSON object is required.")
        return data

    @app.errorhandler(BadRequest)
    def bad_request(error):
        return jsonify({"error": str(error)}), 400

    @app.errorhandler(Exception)
    def robot_error(error):
        # Perception and navigation errors are robot-side failures, not caller mistakes.
        body_out = {"error": f"{type(error).__name__}: {error}"}
        if isinstance(error, SensorReason):
            body_out["code"] = error.code  # the reason code the journal records
        return jsonify(body_out), 500

    @app.get("/health")
    def health():
        return jsonify({"ok": True})

    @app.get("/envelope")
    def envelope():
        held = executor.envelope() if hasattr(executor, "envelope") else None
        return jsonify({"envelope": held.to_dict() if held else None})

    @app.get("/model_stats")
    def model_stats():
        return jsonify(executor.model_stats())

    @app.get("/model_device")
    def model_device():
        return jsonify({"gpu_share": executor.gpu_share()})

    # The limit of a search action is enforced by the executor, which runs the motion. Like stop, these two
    # calls do not take the motion lock. An executor without them (the mock world) is limited by the loop only.
    @app.post("/search_limit/start")
    def start_search():
        seconds = body().get("seconds")
        if not isinstance(seconds, (int, float)) or not seconds > 0:
            raise BadRequest("seconds must be a positive number.")
        if hasattr(executor, "start_search"):
            executor.start_search(seconds)
        return jsonify({"seconds": seconds})

    @app.post("/search_limit/end")
    def end_search():
        reached = executor.end_search() if hasattr(executor, "end_search") else False
        return jsonify({"reached": bool(reached)})

    # Permission for the drives added to a look. These calls arrive while /look or /scan holds the motion lock.
    # An executor that cannot ask refuses the first call, so that a run needing approval does not start.
    @app.post("/view_approval")
    def view_approval():
        required = body().get("required")
        if not isinstance(required, bool):
            raise BadRequest("required must be true or false.")
        executor.require_view_approval(required)
        return jsonify({"required": required})

    @app.get("/view_approval/pending")
    def view_pending():
        waiting = executor.pending_view_drive()
        return jsonify({"pending": None if waiting is None else {"id": waiting.id, "text": waiting.text}})

    @app.post("/view_approval/answer")
    def view_answer():
        data = body()
        if not isinstance(data.get("allow"), bool):
            raise BadRequest("allow must be true or false.")
        try:
            executor.answer_view_drive(str(data.get("id")), data["allow"])
        except RejectedInput as error:
            return jsonify({"error": error.message}), 409
        return jsonify({"allow": data["allow"]})

    @app.post("/decide")
    def decide():
        return jsonify({"text": executor.decide(str(body()["prompt"]))})

    @app.post("/look")
    def look():
        data = body()
        with motion:
            sightings = executor.look(str(data["label"]), [str(a) for a in data.get("attributes", [])])
        return jsonify({"sightings": sightings})

    @app.post("/scan")
    def scan():
        queries = [(str(q["label"]), tuple(str(a) for a in q.get("attributes", []))) for q in body()["queries"]]
        with motion:
            found = executor.scan(queries)
            reasons = list(getattr(executor, "last_reasons", []))
        return jsonify(
            {
                "reasons": reasons,
                "results": [
                    {"label": label, "attributes": list(attributes), "sightings": found.get((label, attributes), [])}
                    for label, attributes in queries
                ],
            }
        )

    @app.post("/navigate")
    def navigate():
        data = body()
        with motion:
            ok = executor.navigate((float(data["x"]), float(data["y"])))
        return jsonify({"ok": bool(ok), "note": str(getattr(executor, "last_navigate_note", "") or "")})

    @app.post("/rotate")
    def rotate():
        with motion:
            ok = executor.rotate(float(body()["degrees"]))
        return jsonify({"ok": bool(ok)})

    @app.post("/search_step")
    def search_step():
        data = body()
        visited = [tuple(float(v) for v in point) for point in data.get("visited", [])]
        with motion:
            target = executor.search_step(str(data["strategy"]), visited)
        return jsonify({"target": list(target) if target else None})

    @app.post("/second_view")
    def second_view():
        data = body()
        avoid = [(float(x), float(y)) for x, y in data.get("avoid", [])]
        point = executor.second_view((float(data["x"]), float(data["y"])), avoid=avoid)
        return jsonify({"target": list(point) if point else None})

    @app.post("/face")
    def face():
        data = body()
        with motion:
            ok = executor.face((float(data["x"]), float(data["y"])))
        return jsonify({"ok": bool(ok)})

    @app.get("/objects")
    def objects():
        """The 3D objects the robot has detected, in the map frame (plan 10.2); `?label=` keeps one label."""
        if not hasattr(executor, "objects"):
            return jsonify({"objects": []})
        return jsonify({"objects": executor.objects(request.args.get("label") or None)})

    @app.get("/depth/distance")
    def depth_distance():
        """Plan 10.4, read-only: metres to what is straight ahead (null when there is no valid depth)."""
        if not hasattr(executor, "measure_distance"):
            return jsonify({"distance_m": None, "available": False})
        return jsonify({"distance_m": executor.measure_distance(), "available": True})

    @app.get("/depth/clearance")
    def depth_clearance():
        """Plan 10.4, read-only: is the way ahead free for `meters` (0.2 to 3)? clear is null when it cannot be seen."""
        try:
            meters = float(request.args.get("meters", ""))
        except ValueError:
            return jsonify({"error": "meters must be a number"}), 400
        if not 0.2 <= meters <= 3.0 or not hasattr(executor, "check_clearance"):
            return jsonify({"error": "meters must be from 0.2 to 3 and the robot must measure depth"}), 400
        clear, nearest = executor.check_clearance(meters)
        return jsonify({"clear": clear, "nearest_m": nearest})

    @app.get("/depth/objects")
    def depth_objects():
        """Plan 10.4, read-only: the 3D objects with a label, nearest to the robot first."""
        label = request.args.get("label", "")
        if not label or not hasattr(executor, "query_3d_map"):
            return jsonify({"objects": []})
        return jsonify({"objects": executor.query_3d_map(label)})

    @app.get("/pose")
    def pose():
        x, y = executor.pose
        reply = {"x": float(x), "y": float(y)}
        if hasattr(executor, "heading_deg"):  # the heading is part of what a trial starts from (plan 10.4 follow-up)
            reply["yaw_deg"] = float(executor.heading_deg())
        return jsonify(reply)

    @app.get("/zones")
    def zones():
        return jsonify({"zones": {name: [x, y] for name, (x, y) in zone_poses.items()}})

    @app.get("/zone")
    def zone():
        name = request.args.get("name", "")
        pose_xy = zone_poses.get(name)
        return jsonify({"target": [pose_xy[0], pose_xy[1]] if pose_xy else None})

    @app.post("/stop")
    def stop():
        moving = executor.request_stop()  # not under the motion lock: stop must not wait for a goal
        return jsonify({"stopped": True, "motion": moving})

    # The operator's manual takeover with its deadman (docs/manual_drive_design.md). None takes the motion lock.
    @app.post("/manual/start")
    def manual_start():
        if not hasattr(executor, "manual_start"):
            return jsonify({"error": "this robot has no manual drive"}), 501
        try:
            return jsonify(executor.manual_start())
        except RuntimeError as error:
            return jsonify({"error": str(error)}), 409

    @app.post("/manual/drive")
    def manual_drive():
        data = body()
        try:
            executor.manual_drive(data.get("linear"), data.get("angular"))
        except ValueError as error:
            raise BadRequest(str(error)) from None
        except PermissionError as error:
            return jsonify({"error": str(error)}), 409
        return jsonify({"ok": True})

    @app.post("/manual/end")
    def manual_end():
        return jsonify({"was_active": bool(executor.manual_end("operator"))})

    @app.get("/manual/state")
    def manual_state():
        return jsonify(executor.manual_state())

    # The gateway lease of an agent run (docs/watchdog_design.md). None of these calls takes the motion lock.
    @app.post("/lease/start")
    def lease_start():
        seconds = body().get("seconds")
        if not isinstance(seconds, (int, float)) or not 0 < seconds <= LONGEST_LEASE_S:
            raise BadRequest(f"seconds must be above 0 and at most {LONGEST_LEASE_S:g}.")
        lease.start(seconds)
        return jsonify({"seconds": seconds})

    @app.post("/lease/renew")
    def lease_renew():
        return jsonify({"expired": lease.renew()})

    @app.post("/lease/end")
    def lease_end():
        return jsonify({"expired": lease.end()})

    @app.post("/clear_stop")
    def clear_stop():
        lease.end()  # a lease left by an earlier run must not stop this one
        executor.clear_stop()
        return jsonify({"stopped": False})

    @app.get("/stop_requested")
    def stop_requested():
        return jsonify({"stopped": bool(executor.stop_requested())})

    return app


def load_zone_poses(path):
    """Zone name -> (x, y) from zones.yaml."""
    import yaml

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {name: (float(v["x"]), float(v["y"])) for name, v in data["zones"].items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--zones", required=True, help="zones.yaml of the bringup package")
    parser.add_argument("--envelope", required=True, help="envelope.yaml: the agent does not run without a valid one")
    parser.add_argument("--nav2", required=True, help="the Nav2 parameter file, checked against the envelope speeds")
    parser.add_argument("--port", type=int, default=int(os.environ.get("AGENT_PORT", "8090")))
    parser.add_argument("--inference", default=os.environ.get("INFERENCE_URL", "http://127.0.0.1:8081"))
    args, ros_args = parser.parse_known_args(argv)
    token = os.environ.get("AGENT_TOKEN", "")
    if not token:
        parser.error("AGENT_TOKEN is not set (see .env.example).")

    zones = load_zone_poses(args.zones)
    try:
        envelope = load_checked(args.envelope, zones, nav2_path=args.nav2)
    except EnvelopeError as error:
        print(f"AGENT REFUSES TO RUN: {error}", flush=True)
        return EXIT_NOT_STARTED

    import rclpy
    from werkzeug.serving import make_server

    from vlm_nav.areas import read_areas
    from vlm_nav.robot_agent import RobotExecutor

    rclpy.init(args=ros_args)
    executor = RobotExecutor(zones, args.inference, envelope=envelope, areas=read_areas(args.zones))
    try:
        try:
            executor.wait_ready()
        except TimeoutError as error:
            print(f"AGENT NOT STARTED: {error}", flush=True)
            return EXIT_NOT_STARTED
        app = create_bridge(executor, token, zones={name: zones[name] for name in envelope.zones})
        server = make_server("127.0.0.1", args.port, app, threaded=True)
        print(f"Agent bridge listening on 127.0.0.1:{args.port}", flush=True)
        server.serve_forever()
    finally:
        executor.shutdown()
        rclpy.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
