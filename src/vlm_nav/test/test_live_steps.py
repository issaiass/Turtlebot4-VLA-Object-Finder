"""Agent steps reach the mission's event log while the mission runs, and a CPU-bound model refuses a run."""
import pytest

from vlm_nav.agent_loop import AgentLoop
from vlm_nav.mission_service import MissionService
from vlm_nav.model_device import read_gpu_share, share_on_gpu
from vlm_nav.reasons import MODEL_NOT_ON_GPU, RejectedInput

from test_agent_service import ZONES, GoalPlanner, agent_world


def approved_agent_mission(tmp_path):
    service = MissionService(tmp_path, GoalPlanner(list(ZONES)))
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, list(ZONES))
    service.approve(mission.id)
    return service, mission


def test_each_step_is_in_the_event_log_before_the_next_one_is_decided(tmp_path):
    service, mission = approved_agent_mission(tmp_path)
    world = agent_world(tmp_path)
    seen = []
    decide = world.decide

    def watching(prompt):
        seen.append(sum(1 for e in mission.log.since() if e.type == "agent.decision"))
        return decide(prompt)

    world.decide = watching
    report = service.run_agent(mission.id, world, tmp_path / "reports")
    assert seen == sorted(seen) and seen[-1] > seen[0]
    published = [e for e in mission.log.since() if e.type == "agent.decision" and "kind" in e.payload]
    assert len(published) == len(report.log)  # once each, not again at the end


def test_the_loop_hands_every_entry_to_the_listener(tmp_path):
    heard = []
    loop = AgentLoop(agent_world(tmp_path), ["red chair"], on_log=heard.append)
    report = loop.run("find the red chair")
    assert heard == report.log


def test_gpu_share_of_loaded_models():
    assert share_on_gpu({"models": [{"size": 100, "size_vram": 100}]}) == 1.0
    assert share_on_gpu({"models": [{"size": 100, "size_vram": 0}]}) == 0.0
    assert share_on_gpu({"models": []}) is None


def test_an_unreachable_model_server_is_an_os_error():
    with pytest.raises(OSError):
        read_gpu_share("http://127.0.0.1:1", timeout=1.0)


class Device:
    require_gpu = True

    def __init__(self, share):
        self.share = share

    def gpu_share(self):
        if isinstance(self.share, Exception):
            raise self.share
        return self.share


def test_a_model_on_the_cpu_refuses_the_run(tmp_path):
    service, mission = approved_agent_mission(tmp_path)
    with pytest.raises(RejectedInput) as refused:
        service.check_model_device(mission.id, Device(0.0))
    assert refused.value.code == MODEL_NOT_ON_GPU
    assert mission.state.value == "running"  # the operator can restart the model server and run again


@pytest.mark.parametrize("share", [1.0, None, OSError("down")])
def test_the_run_is_allowed_on_the_gpu_or_when_the_device_is_unknown(tmp_path, share):
    service, mission = approved_agent_mission(tmp_path)
    service.check_model_device(mission.id, Device(share))


def test_no_check_outside_the_gpu_profile(tmp_path):
    service, mission = approved_agent_mission(tmp_path)
    device = Device(0.0)
    device.require_gpu = False
    service.check_model_device(mission.id, device)
