import pytest

from vlm_nav.mission import EventLog, Mission, State, TOOLS, stop_mission, transition, validate_tool_call, STOP_CHECKS
from vlm_nav.reasons import (
    RejectedInput,
    MISSION_STATE_INVALID,
    TOOL_ARG_INVALID,
    TOOL_ARG_OUT_OF_BOUNDS,
    TOOL_UNKNOWN,
    ALL_CODES,
)


def test_full_normal_flow_reaches_done():
    mission = Mission("m1", "check the aisles")
    for target in (State.PLANNING, State.APPROVING, State.RUNNING, State.REPORTING, State.DONE):
        mission.move(target)
    assert mission.state is State.DONE
    assert [e.payload["to"] for e in mission.log.since() if e.type == "mission.state"] == [
        "planning",
        "approving",
        "running",
        "reporting",
        "done",
    ]


@pytest.mark.parametrize(
    "current,target",
    [
        (State.PENDING, State.RUNNING),
        (State.APPROVING, State.REPORTING),
        (State.REPORTING, State.RUNNING),
    ],
)
def test_illegal_transitions_are_rejected(current, target):
    with pytest.raises(RejectedInput) as error:
        transition(current, target)
    assert error.value.code == MISSION_STATE_INVALID


def test_terminal_states_accept_nothing():
    with pytest.raises(RejectedInput):
        transition(State.DONE, State.RUNNING)


def test_stop_pauses_an_active_mission_and_never_discards_it():
    mission = Mission("m2", "x")
    mission.move(State.PLANNING)
    mission.move(State.APPROVING)
    mission.move(State.RUNNING)
    mission.stop()
    assert mission.state is State.PAUSED
    mission.move(State.RUNNING)  # resume is allowed from paused
    assert mission.state is State.RUNNING


def test_stop_is_refused_when_nothing_is_running():
    with pytest.raises(RejectedInput):
        stop_mission(State.PENDING)


def test_stop_on_paused_mission_is_idempotent():
    assert stop_mission(State.PAUSED) is State.PAUSED


def test_valid_tool_calls_are_normalised():
    assert validate_tool_call("navigate_to", {"stop_id": 2}) == {"stop_id": 2}
    assert validate_tool_call("detect", {"labels": ["red chair", "green crate"]}) == {
        "labels": ["red chair", "green crate"]
    }
    assert validate_tool_call("photo", {}) == {}


@pytest.mark.parametrize(
    "name,args,code",
    [
        ("fly", {}, TOOL_UNKNOWN),
        ("navigate_to", {"stop_id": True}, TOOL_ARG_INVALID),
        ("navigate_to", {"stop_id": -1}, TOOL_ARG_OUT_OF_BOUNDS),
        ("navigate_to", {}, TOOL_ARG_INVALID),
        ("navigate_to", {"stop_id": 1, "speed": 9}, TOOL_ARG_INVALID),
        ("detect", {"labels": []}, TOOL_ARG_OUT_OF_BOUNDS),
        ("detect", {"labels": ["Red Chair!"]}, TOOL_ARG_INVALID),
        ("detect", {"labels": ["x" * 41]}, TOOL_ARG_INVALID),
        ("detect", {"labels": ["a"] * 9}, TOOL_ARG_OUT_OF_BOUNDS),
        ("plan_route", {"zones": []}, TOOL_ARG_OUT_OF_BOUNDS),
        ("plan_route", {"zones": [5]}, TOOL_ARG_INVALID),
    ],
)
def test_invalid_tool_calls_carry_reason_codes(name, args, code):
    with pytest.raises(RejectedInput) as error:
        validate_tool_call(name, args)
    assert error.value.code == code
    assert error.value.code in ALL_CODES


def test_tool_list_matches_plan():
    assert set(TOOLS) == {"plan_route", "navigate_to", "detect", "classify", "photo", "stop", "go_home", "report"}
    assert STOP_CHECKS == ("navigate", "stop", "detect", "photo", "classify")


def test_event_log_sequences_and_resumes():
    log = EventLog("m3", clock=lambda: 100.0)
    for i in range(5):
        log.append("tool.call", {"i": i})
    assert [e.seq for e in log.since(0)] == [1, 2, 3, 4, 5]
    assert [e.seq for e in log.since(3)] == [4, 5]
    assert log.since(5) == []
    assert log.since(0)[0].to_dict()["mission_id"] == "m3"


def test_reason_code_must_be_known():
    with pytest.raises(ValueError):
        RejectedInput("NOT_A_CODE", "x")
