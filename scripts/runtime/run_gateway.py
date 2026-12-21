#!/usr/bin/env python3
"""Run the mission gateway. Mock mode is the only executor in this pass (no robot, no model).

Environment (see docs/plan.md section 8):
  PIN_HASH          scrypt hash of the operator PIN (create with: python3 -m vlm_nav.auth "<pin>")
  REVIEWER_PIN_HASH optional scrypt hash of a second PIN that gives a read-only reviewer session
  RETENTION_DAYS    days to keep photos, reports, journals and records (default 30; 0 keeps everything)
  BLUR_FACES        "0" turns off the face blur in photos and reports (default on)
  MISSION_STORE     folder for missions, journal, settings, and reports (default data/)
  GMAIL_APP_PASSWORD, sender address via settings (read at send time only)
  AGENT_URL, AGENT_TOKEN  agent bridge in the application container (unset: agent routes return 503)
  AGENT_TWO_SIGHTINGS  "1": a landmark needs two agreeing sightings (experimental; default off)
  AUDIO_URL         speech service for push-to-talk (unset: voice route returns 503)
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "vlm_nav"))

from vlm_nav.gateway import create_app  # noqa: E402
from vlm_nav.mission_service import MissionService, MockExecutor  # noqa: E402
from vlm_nav.settings import Settings  # noqa: E402

MOCK_ZONES = [("central crossing", (1.0, 0.0, 0.0)), ("home dock", (-3.0, -1.0, 0.0))]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="Bind address. Use the LAN address on the robot PC.")
    parser.add_argument("--port", type=int, default=int(os.environ.get("WEB_PORT", "8443")))
    parser.add_argument("--no-lan-check", action="store_true", help="Testing only: accept any client address.")
    parser.add_argument(
        "--executor",
        choices=["mock", "ros"],
        default=os.environ.get("MISSION_EXECUTOR", "mock"),
        help="mock: no robot or model. ros: Nav2, the camera, and the Ollama model.",
    )
    parser.add_argument(
        "--zones",
        default=os.environ.get("ZONES_FILE", ""),
        help="YAML file with zone poses for the ros executor (see zones.yaml).",
    )
    args = parser.parse_args(argv)

    pin_hash = os.environ.get("PIN_HASH", "")
    if not pin_hash.startswith("scrypt$"):
        parser.error('PIN_HASH is not set. Create one with: python3 -m vlm_nav.auth "<pin>"')
    reviewer_hash = os.environ.get("REVIEWER_PIN_HASH", "")
    if reviewer_hash and not reviewer_hash.startswith("scrypt$"):
        parser.error("REVIEWER_PIN_HASH is set but is not a scrypt hash. Create one like PIN_HASH.")
    store = Path(os.environ.get("MISSION_STORE", "data"))
    store.mkdir(parents=True, exist_ok=True)
    if args.executor == "ros":
        from vlm_nav.areas import read_areas
        from vlm_nav.ros_executor import RosExecutor

        zones = load_zones(args.zones)
        executor = RosExecutor(
            zones,
            os.environ.get("INFERENCE_URL", "http://127.0.0.1:8081"),
            store / "photos",
            clearance=float(os.environ.get("WAYPOINT_CLEARANCE_M", "0.45")),
            areas=read_areas(args.zones),
        )
    else:
        zones = MOCK_ZONES
        executor = MockExecutor(
            [z for z, _ in zones], scene={"central crossing": ["red chair"]}, photo_dir=store / "photos"
        )
    recording = None
    if os.environ.get("MISSION_EXECUTOR") == "ros" and os.environ.get("RECORD_RUNS", "1") != "0":
        from vlm_nav.run_recording import RunRecording

        recording = lambda mission_id: RunRecording(store, mission_id)  # noqa: E731 - one recorder per run
    landmark_store = None
    if os.environ.get("LANDMARK_STORE", "0") == "1":  # plan 29-M.4: keep sightings between missions, off by default
        from vlm_nav.memory import LandmarkStore
        from vlm_nav.runindex import LANDMARK_FILE

        landmark_store = LandmarkStore(store / LANDMARK_FILE)
    service = MissionService(store, executor, recording=recording, landmark_store=landmark_store)
    agent = None
    if os.environ.get("AGENT_URL"):
        from vlm_nav.agent_client import RemoteAgentExecutor

        agent = RemoteAgentExecutor(
            os.environ["AGENT_URL"], os.environ.get("AGENT_TOKEN", ""),
            two_sightings=os.environ.get("AGENT_TWO_SIGHTINGS") == "1",
            require_gpu=os.environ.get("MODEL_REQUIRES_GPU") == "1",
        )
    app = create_app(
        service,
        Settings(store / "settings.json"),
        pin_hash,
        zones,
        report_dir=store / "reports",
        enforce_lan=not args.no_lan_check,
        agent_executor=agent,
        voice_url=os.environ.get("AUDIO_URL") or None,
        robot_photos=os.environ.get("ROBOT_PHOTOS", "/ws/agent_photos"),
        mode=args.executor,
        navigator_url=os.environ.get("NAVIGATOR_URL") or None,
        reviewer_pin_hash=reviewer_hash or None,
    )
    from vlm_nav import retention

    days = int(os.environ.get("RETENTION_DAYS", "30") or 0)
    retention.start_daily([(store, retention.STORE_FOLDERS)], days=days)
    tls = tls_context(args.host, os.environ.get("TLS_CERT", ""), os.environ.get("TLS_KEY", ""))
    app.run(host=args.host, port=args.port, threaded=True, ssl_context=tls)


LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def tls_context(host, cert, key):
    """HTTPS is required for any non-local address: the session cookie is Secure (plan section 13)."""
    if host in LOOPBACK:
        return None
    if not (cert and key and Path(cert).is_file() and Path(key).is_file()):
        raise SystemExit(f"Refusing plain HTTP on {host}. Set TLS_CERT and TLS_KEY to readable files.")
    return (cert, key)


def load_zones(path):
    """Zone name -> (x, y, yaw) from a YAML file. Coordinates are checked against the map at plan time."""
    import yaml

    if not path:
        raise SystemExit("--zones is required with --executor ros")
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return [(name, (float(v["x"]), float(v["y"]), float(v.get("yaw", 0.0)))) for name, v in data["zones"].items()]


if __name__ == "__main__":
    main()
