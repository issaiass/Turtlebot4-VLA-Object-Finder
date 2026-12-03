"""Mission metrics from the agent loop's own decision log (epic 7). No new data is collected here.

Per mission: outcome, steps, rejected answers, tool errors, refused finishes, looks, moves.
Per batch: success rate, median steps, rejected answers per step, tool error rate, and the
share of missions that stopped for the operator. These are the figures the release gate uses.
"""

import statistics
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class MissionMetrics:
    """Per-mission figures computed from the agent's decision log."""

    status: str
    steps: int
    rejected: int
    tool_errors: int
    refused_finishes: int
    looks: int
    moves: int

    @property
    def done(self):
        """True when the mission finished with its goal met."""
        return self.status == "done"


def mission_metrics(report):
    """`report` is a LoopReport (status, steps, log)."""
    kinds = Counter(entry["kind"] for entry in report.log)
    acts = Counter(entry.get("action") for entry in report.log if entry["kind"] == "act")
    refused = sum(1 for e in report.log if e["kind"] == "rejected" and str(e.get("reason", "")).startswith("finish"))
    return MissionMetrics(
        status=report.status,
        steps=report.steps,
        rejected=kinds["rejected"] - refused,
        tool_errors=kinds["tool_error"],
        refused_finishes=refused,
        looks=acts["look"],
        moves=acts["search_step"] + acts["goto_zone"] + acts["goto_landmark"],
    )


def batch_summary(metrics):
    """Aggregate a list of MissionMetrics. Empty batches return zeros, never a division by zero."""
    n = len(metrics)
    if n == 0:
        return {
            "missions": 0,
            "success_rate": 0.0,
            "median_steps": 0,
            "rejected_per_step": 0.0,
            "tool_error_rate": 0.0,
            "asked_rate": 0.0,
        }
    steps_total = sum(m.steps for m in metrics) or 1
    return {
        "missions": n,
        "success_rate": round(sum(m.done for m in metrics) / n, 3),
        "median_steps": statistics.median(m.steps for m in metrics),
        "rejected_per_step": round(sum(m.rejected for m in metrics) / steps_total, 3),
        "tool_error_rate": round(sum(m.tool_errors for m in metrics) / steps_total, 3),
        "asked_rate": round(sum(m.status == "asked" for m in metrics) / n, 3),
    }
