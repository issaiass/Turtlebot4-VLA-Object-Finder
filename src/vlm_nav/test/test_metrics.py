from vlm_nav.agent_loop import LoopReport
from vlm_nav.metrics import batch_summary, mission_metrics


def report(status, steps, *entries):
    return LoopReport(status=status, steps=steps, log=list(entries))


def test_counts_come_from_the_log():
    r = report(
        "done",
        5,
        {"kind": "act", "action": "look"},
        {"kind": "act", "action": "search_step"},
        {"kind": "rejected", "reason": "TOOL_ARG_INVALID"},
        {"kind": "rejected", "reason": "finish before the goal was met"},
        {"kind": "tool_error", "message": "timeout"},
        {"kind": "act", "action": "goto_zone"},
    )
    m = mission_metrics(r)
    assert (m.looks, m.moves, m.rejected, m.refused_finishes, m.tool_errors) == (1, 2, 1, 1, 1)
    assert m.done


def test_an_empty_batch_has_no_division_error():
    assert batch_summary([])["missions"] == 0


def test_batch_figures_match_hand_counts():
    from vlm_nav.metrics import MissionMetrics

    batch = [
        MissionMetrics("done", 6, 0, 0, 0, 3, 3),
        MissionMetrics("done", 8, 1, 0, 0, 4, 4),
        MissionMetrics("asked", 10, 2, 1, 0, 5, 5),
        MissionMetrics("budget", 40, 0, 0, 0, 20, 20),
    ]
    s = batch_summary(batch)
    assert s["success_rate"] == 0.5
    assert s["median_steps"] == 9.0
    assert s["asked_rate"] == 0.25
    assert s["rejected_per_step"] == round(3 / 64, 3)
    assert s["tool_error_rate"] == round(1 / 64, 3)
