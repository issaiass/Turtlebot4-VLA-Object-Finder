"""Plan 27-T: spans for steps, model calls, tools and changing requests; journal first; no prompt text or secret."""
import json
from pathlib import Path

from vlm_nav import tracing
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings
from vlm_nav.tracing import Tracer

ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


def test_a_span_is_one_json_line_with_its_parent(tmp_path):
    tracer = Tracer(tmp_path)
    with tracer.span("outer", "m1", step=1) as outer:
        with tracer.span("inner", "m1", kind="look"):
            pass
    spans = tracer.read("m1")
    assert [s["name"] for s in spans] == ["inner", "outer"]  # written when they end
    assert spans[0]["parent_id"] == outer.span_id and spans[1]["parent_id"] is None
    assert all(s["trace_id"] == "m1" and s["status"] == "ok" and s["duration_ms"] >= 0 for s in spans)


def test_a_failing_block_marks_the_span_and_still_raises(tmp_path):
    tracer = Tracer(tmp_path)
    try:
        with tracer.span("tool.look", "m1"):
            raise OSError("camera gone")
    except OSError:
        pass
    span = tracer.read("m1")[0]
    assert span["status"] == "error" and span["attrs"]["error"] == "OSError"
    assert "camera gone" not in json.dumps(span)


def test_attributes_never_carry_prompts_text_secrets_or_long_values():
    kept, dropped = tracing.clean({
        "step": 3, "action": "look", "prompt": "find the keys", "operator_text": "x", "token": "abc",
        "pin": "123456", "answer": "no", "long": "z" * 200, "nested": {"a": 1}, "ok": True,
    })
    assert kept == {"step": 3, "action": "look", "ok": True}
    assert dropped == 7


def test_a_failing_exporter_does_not_break_tracing(tmp_path):
    def broken(entry):
        raise RuntimeError("collector down")

    tracer = Tracer(tmp_path, exporter=broken)
    with tracer.span("x", "m1"):
        pass
    assert len(tracer.read("m1")) == 1


def test_the_exporter_gets_what_the_journal_got(tmp_path):
    seen = []
    tracer = Tracer(tmp_path, exporter=seen.append)
    with tracer.span("x", "m1", n=1):
        pass
    assert seen == tracer.read("m1")


def mock_loop(tmp_path):
    return MockExecutor([z for z, _ in ZONES], scene={"aisle A": ["red chair"]}, photo_dir=tmp_path / "p")


def test_a_mock_mission_gives_one_step_span_per_step_in_order(tmp_path):
    from test_agent_loop import make_world, scripted_model
    from vlm_nav.mock_world import WorldExecutor

    tracer = Tracer(tmp_path)
    world = make_world([("red chair", (6.0, 0.0))])
    executor = WorldExecutor(world, start=(0.0, 0.0), decide=scripted_model(["red chair"]))
    loop = AgentLoop(executor, ["red chair"], max_steps=40, clock=lambda: 0.0, tracer=tracer, mission_id="m9")
    report = loop.run("find the secret red chair")
    spans = tracer.read("m9")
    steps = [s for s in spans if s["name"] == "agent.step"]
    assert report.status == "done"
    assert [s["attrs"]["step"] for s in steps] == [n + 1 for n in range(report.steps)]
    ids = {s["span_id"] for s in steps}
    decides = [s for s in spans if s["name"] == "vlm.decide"]
    assert len(decides) >= report.steps and all(d["parent_id"] in ids for d in decides)
    assert any(s["name"] == "tool.look" for s in spans)
    assert "secret" not in "".join(json.dumps(s) for s in spans)  # no instruction or prompt text in a span


def test_a_loop_without_a_tracer_runs_as_before():
    from test_agent_loop import make_world, scripted_model
    from vlm_nav.mock_world import WorldExecutor

    executor = WorldExecutor(make_world([("red chair", (6.0, 0.0))]), start=(0.0, 0.0),
                             decide=scripted_model(["red chair"]))
    assert AgentLoop(executor, ["red chair"], max_steps=40, clock=lambda: 0.0).run("find a chair").status == "done"


def test_changing_gateway_requests_get_a_span_with_the_mission_id_and_reads_do_not(tmp_path):
    service = MissionService(tmp_path, mock_loop(tmp_path))
    app = create_app(service, Settings(tmp_path / "s.json"), hash_pin("482913"), ZONES, report_dir=tmp_path / "r",
                     web_root=WEB, enforce_lan=True, background=False)
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    client.post("/api/login", json={"pin": "482913"})
    mission = client.post("/api/missions", json={"text": "check aisle A"}).get_json()["id"]
    client.get(f"/api/missions/{mission}")
    client.post(f"/api/missions/{mission}/plan")
    spans = service.tracer.read(mission)
    assert [s["name"] for s in spans] == ["gateway.request"]  # the read did not get one
    assert spans[0]["attrs"]["route"] == "/api/missions/<mission_id>/plan"
    assert spans[0]["attrs"]["status"] == 200 and spans[0]["attrs"]["method"] == "POST"


def test_the_trace_route_returns_the_spans_to_a_reviewer_too(tmp_path):
    service = MissionService(tmp_path, mock_loop(tmp_path))
    app = create_app(service, Settings(tmp_path / "s.json"), hash_pin("482913"), ZONES, report_dir=tmp_path / "r",
                     web_root=WEB, enforce_lan=True, background=False, reviewer_pin_hash=hash_pin("770011"))
    operator = app.test_client()
    operator.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    operator.post("/api/login", json={"pin": "482913"})
    mission = operator.post("/api/missions", json={"text": "check aisle A"}).get_json()["id"]
    operator.post(f"/api/missions/{mission}/plan")
    reviewer = app.test_client()
    reviewer.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    reviewer.post("/api/login", json={"pin": "770011"})
    reply = reviewer.get(f"/api/missions/{mission}/trace")
    assert reply.status_code == 200 and reply.get_json()["spans"][0]["name"] == "gateway.request"
    assert app.test_client().get(f"/api/missions/{mission}/trace").status_code in (401, 403)
