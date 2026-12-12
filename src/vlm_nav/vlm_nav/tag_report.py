"""Scoring and report for the marker correction test (plan 33-K.2 and 33-K.3, scripts/dev/tag_probe.py)."""
import statistics

GOAL_TOLERANCE_M = 0.25  # nav2.yaml xy_goal_tolerance: the pose is "usable" when it is within this


def summarize(results):
    """Counts and the worst numbers over the drift runs. `results` is the probe's list of runs."""
    live = [r["live_seconds_to_goal_tolerance"] for r in results]
    reached = [s for s in live if s is not None]
    finals = [r["live_final_m_rad"][0] for r in results]
    return {
        "runs": len(results),
        "corrected_within_tolerance": sum(1 for r in results if r["live_final_m_rad"][0] < GOAL_TOLERANCE_M
                                          and r["live_seconds_to_goal_tolerance"] is not None),
        "control_kept_drift": sum(1 for r in results if r["control_end_m_rad"][0] > GOAL_TOLERANCE_M),
        "median_seconds": round(statistics.median(reached), ndigits=2) if reached else None,
        "max_seconds": round(max(reached), ndigits=2) if reached else None,
        "max_final_m": round(max(finals), ndigits=3),
        "max_final_rad": round(max(r["live_final_m_rad"][1] for r in results), ndigits=3),
    }


def render(results, generated):
    summary = summarize(results)
    lines = [f"Run: {generated}, {summary['runs']} drift runs, robot standing still.", "",
             "| Stop | Drift given to AMCL (m, m, rad) | AMCL error then (m) | Without the localizer, 5 s later (m) | "
             "Seconds to under 0.25 m | Final error (m) | Final heading error (rad) |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        seconds = r["live_seconds_to_goal_tolerance"]
        lines.append(f"| {r['stop']} | {tuple(r['drift'])} | {r['error_injected_m_rad'][0]:.2f} | "
                     f"{r['control_end_m_rad'][0]:.2f} | {'not reached' if seconds is None else f'{seconds:.1f}'} | "
                     f"{r['live_final_m_rad'][0]:.3f} | {r['live_final_m_rad'][1]:.3f} |")
    lines += ["", f"- Corrected to under the goal tolerance ({GOAL_TOLERANCE_M} m): "
                  f"{summary['corrected_within_tolerance']} of {summary['runs']}.",
              f"- Without the localizer the drift stayed over the tolerance: {summary['control_kept_drift']} of "
              f"{summary['runs']}.",
              f"- Time to under the tolerance: median {summary['median_seconds']} s, "
              f"longest {summary['max_seconds']} s.",
              f"- Final error: at most {summary['max_final_m']} m and {summary['max_final_rad']} rad."]
    return "\n".join(lines) + "\n"
