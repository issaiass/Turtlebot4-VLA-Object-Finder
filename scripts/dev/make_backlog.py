"""Make docs/backlog.md from docs/plan.md (and the epics written below). Run from the repository root:

python3 scripts/dev/make_backlog.py          write docs/backlog.md
python3 scripts/dev/make_backlog.py --check  exit 1 if docs/backlog.md is out of date
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D, P, W, L = "Done", "Pending", "In progress", "Later / optional"


# (id, name, story, [(task, subtask, status)])
def t(task, status, *subs):
    return [(task, s, st) for s, st in subs] or [(task, "-", status)]


FIRST = []  # epics 1 to 11 and R: written here, not read from the plan


def E(i, name, story, rows, into=None):
    (FIRST if into is None else into).append((i, name, story, rows))


E(
    "1",
    "Baseline and measurement",
    "a developer, I want measured baselines so that changes can be compared",
    t("Existing tests and simulation run, model box scaling measured", D),
)
E(
    "2",
    "Mission core and reasoning (with 2.3)",
    "an operator, I want to give a task and have the robot carry it out",
    t("Mission state machine and tools, simulated route with PDF", D) + t("2.3 Agent through the gateway", D),
)
E(
    "3",
    "Audio and voice",
    "an operator, I want to speak my task in Spanish or English",
    t(
        "3 Audio",
        W,
        ("Speech model, audio service, push-to-talk, spoken output", D),
        ("Spanish and English end-to-end tests", D),
        ("VRAM and latency with the vision model and speech loaded", D),
        ("Confirm browser microphone capture", D),
        ("WebRTC audio stream instead of the MediaRecorder upload (optional, not built)", L),
    ),
)
E(
    "4",
    "Waypoint validation and perception accuracy",
    "an operator, I want invalid stops refused and detections I can trust",
    t("4 Waypoint validation and approval", D)
    + t(
        "4.2 Perception accuracy",
        W,
        ("Attribute accuracy measured (precision 1.00, recall 0.64)", D),
        ("Relation accuracy", D),
        ("Partly hidden chairs (second look tried, not adopted)", D),
    ),
)
E(
    "5",
    "Security",
    "an owner, I want only authorised people on my network to command the robot",
    t("PIN, session cookie, rate limit, HTTPS, plain HTTP refused", D),
)
E(
    "6",
    "Web UI",
    "an operator, I want to follow and control a mission from a browser or phone",
    t(
        "6 Web UI",
        W,
        ("Phone layout, agent step cards, rejected inputs, settings", D),
        ("Flow graph", D),
        ("Replay", D),
        ("Handoff", D),
    ),
)
E("7", "Reports and email", "an operator, I want a PDF report I can email", t("PDF per stop, send after approval", D))
E(
    "8",
    "Containers and docs",
    "a new user, I want it to run from a clean checkout with Docker",
    t("Clean-checkout test and lint tools", D),
)
E(
    "9",
    "Observability",
    "an operator, I want to see why an input was rejected",
    t(
        "9 Observability",
        W,
        ("Reason codes and rejected-inputs panel", D),
        ("Second-PC test on the LAN", D),
        ("Phone test on the LAN (owner: everything worked; no details recorded)", D),
    ),
)
E(
    "10",
    "Depth camera upgrade",
    "an operator, I want the robot to avoid and measure what the lidar cannot see",
    t(
        "10.1 Depth obstacle layer",
        D,
        ("Design", D),
        ("C++ core and gtests, CI job", D),
        ("Costmap plugin in both costmaps", D),
        ("Parked and driving checks near the cone", D),
        ("Marks kept through recoveries, longer Nav2 wait", D),
        ("Benchmark with the layer: 18/18", D),
        ("Back-out checks low obstacles (built, checked parked)", D),
        ("Driving test of the back-out", D),
    )
    + t("10.2 Detections as 3D map objects", D)
    + t("10.3 Depth accuracy study", D)
    + t(
        '10.4 Depth as agent tools, next-best-view, depth check before "found"', P,
        ("Three read-only depth tools (off until the envelope lists them)", D),
        ("Size check before found (off unless DEPTH_SIZE_CHECK=1)", D),
        ("Depth-based side view for a partly hidden candidate", D),
        ("Benchmark with the tools offered and the check on: 16 of 18 passed, the model used no tool", D),
        ("Control run of yellow-box-far, tools off: 3 of 3 passed (on: 1 of 3; too few trials to attribute)", D),
        ("10-trial on and off comparison of yellow-box-far: tools off 9 of 10, on 3 of 10; the model used no tool", D),
    )
    + t("10.5 Record and replay a bag with the simulated OAK-D", D)
    + t("10.5 Real OAK-D recording and replay (optional, needs the camera)", L),
)
E(
    "11",
    "Reproducible benchmark and CI",
    "a reviewer, I want results I can reproduce",
    sum(
        [
            t(x, D)
            for x in (
                "11.1 Versioned scenarios",
                "11.2 Headless trials to JSON",
                "11.3 GitHub Actions",
                "11.4 README table and badge",
                "11.5 Local full benchmark, smoke subset in CI",
            )
        ],
        [],
    ),
)
E(
    "R",
    "Reliability items",
    "an operator, I want known failures fixed",
    t("Second chair layout", D)
    + t("SLAM in simulation", D)
    + t("Decoy (yellow box) case", D)
    + t(
        "Wheel-slip check and tight-spot viewpoint search",
        W,
        ("Built and unit tested", D),
        ("Wheel-slip check exercised with the robot moving", D),
        ("Tight-spot viewpoint search exercised with the robot moving", D),
    )
    + t(
        "Mission page connected to the agent",
        W,
        ("Built, checked with a mock robot", D),
        ("Your simulator run from the page confirmed and recorded", D),
    )
    + t(
        "Refuse GPU runs when the model is on the CPU",
        W,
        ("Built and unit tested", D),
        ("Checked against a real CPU fallback", D),
    ),
)


stories = {
    "20": ("Run index in SQLite", "an operator, I want to search and compare past runs"),
    "21": ("Photo and mission search", "an operator, I want to find past sightings with their evidence"),
    "22": ("Mid-run correction with approval", "an operator, I want to correct a running mission safely"),
    "23": ("Journal and position view", "an operator, I want to see what the robot did and where"),
    "24": ("Single tabbed operator page", "an operator, I want one screen for everything"),
    "25": ("Map view in the Mission tab", "an operator, I want to watch the robot on the map"),
    "26": ("Foxglove reviewer layout", "a reviewer, I want to inspect the robot in a standard tool"),
    "27": ("Web-for-robotics practices", "an owner, I want roles, audit, privacy and accessibility"),
    "28": ("Agent path hardening", "an owner, I want the agent limited to a safe envelope"),
    "29": (
        "Semantic map, recorded runs, sim-to-hardware",
        "a developer, I want runs recorded and moved objects remembered",
    ),
    "30": ("Navigation practices", "an operator, I want safe navigation in a busy warehouse"),
    "31": ("Path planning practices", "an operator, I want good routes and replanning"),
    "32": ("Robot control practices", "an owner, I want the robot to stop safely when control is lost"),
    "33": ("Localization practices", "an operator, I want the robot to know where it is"),
    "34": ("Perception practices", "a developer, I want measured and monitored perception"),
    "36": ("Free-form instructions and any object", "an operator, I want to type any sentence and name any object"),
    "37": ("Localization accuracy and recovery", "a developer, I want localization error and recovery measured"),
    "38": ("Live updates on the operator page", "an operator, I want the page to show changes as they happen"),
    "39": ("Browser end-to-end tests", "a developer, I want the page tested in a real browser"),
    "40": ("OpenAPI description", "a reviewer, I want the gateway routes described in one file"),
    "41": ("TypeScript operator page", "a developer, I want typed page code that is checked before it runs"),
    "42": ("The 18-trial benchmark on the current code", "an owner, I want the benchmark to pass on what ships"),
}


LAST = []  # epics 12 and 19: written here
E(
    "12",
    "Showcase",
    "an employer, I want to see the result quickly",
    t("Demo recording in the README", D)
    + t("README with benchmark", D)
    + t("Showcase post (owner confirmed text, places, link, public repository; plans 29 Jan 2027)", P),
    into=LAST,
)
E(
    "19",
    "Undecided candidates",
    "an owner, I want options I can choose later",
    t("VLA policy comparison", L)
    + t("Real-hardware run", L)
    + t("Course listed as evidence", L)
    + t("Architecture write-up linked from the README", L),
    into=LAST,
)


def parse_plan(plan):
    """Epics 20 to 42, read from the task tables of the plan. [(id, name, story, rows)]"""
    rows = {k: [] for k in stories}
    sec = group = None
    heads = []  # later options that have no task table
    for line in plan.splitlines():
        m = re.match(r"## (\d+)\. ", line)
        if m:
            sec, group = m.group(1), "General"
            continue
        if sec not in stories:
            continue
        if line.startswith("### "):
            group = line[4:].strip()
            if re.match(r"\d+\.\d+ .*later option", group):
                heads.append((sec, group))
            continue
        m = re.match(r"\| *((?:20\.\d+)|(?:\d\d-[A-Z]+\.\d+)) *\|(.*)\|\s*$", line)
        if m:
            cells = [c.strip() for c in m.group(2).split("|")]
            work, status = "|".join(cells[:-1]).strip(), cells[-1]
            if status.startswith("Moved"):
                continue
            st = D if status.startswith("Done") else L if re.search("(?i)optional|later", status) else P
            assert re.match("(?i)(pending|optional|later|done)", status), (m.group(1), status)
            name = re.sub(r" \((item \d+[^)]*|decided[^)]*)\)", "", group)
            rows[sec].append((name if name not in ("Tasks", "General") else "Tasks", f"{m.group(1)} {work}", st))
    for s, g in heads:
        if not any(r[0].startswith(g.split(" ")[0]) for r in rows[s]):
            rows[s].append((re.sub(r" \(.*\)", "", g), "-", L))
    return [(k, n, s, rows[k]) for k, (n, s) in stories.items()]


def state(r):
    s = [x[2] for x in r if x[2] != L]
    if not s:
        return L
    if all(x == D for x in s):
        return D
    if all(x == P for x in s):
        return P
    return W


def build(plan):
    """The text of docs/backlog.md for this plan text."""
    epics = FIRST + parse_plan(plan) + LAST
    out = [
        "# Backlog by status",
        "",
        "Made by `scripts/dev/make_backlog.py`; [plan.md](plan.md) stays the source of truth.",
        "Epics 20 to 42 are read from the task tables of the plan, so their status follows it.",
        "Epics 1 to 12, R and 19, and every user story, are written in the script, because the plan does",
        "not hold them as tables: edit them there. A test (`test_backlog.py`) fails when this file differs",
        "from what the script makes from the plan, so run `python3 scripts/dev/make_backlog.py` after a",
        'plan change. Epics "R" and "12" group items the plan does not number as epics.',
        "",
        "## Epics",
        "",
        "| Epic | Name | User story: As ... | Status | Done | Pending | Later |",
        "|---|---|---|---|---|---|---|",
    ]
    tot = {D: 0, P: 0, L: 0}
    for i, n, s, r in epics:
        c = {k: sum(x[2] == k for x in r) for k in tot}
        for k in tot:
            tot[k] += c[k]
        out.append(f"| {i} | {n} | {s} | **{state(r)}** | {c[D]} | {c[P]} | {c[L]} |")
    out.append(f"| | **Total (lowest-level items)** | | | **{tot[D]}** | **{tot[P]}** | **{tot[L]}** |")
    for i, n, s, r in epics:
        out += [
            "",
            f"## Epic {i}: {n} ({state(r)})",
            "",
            f"As {s}.",
            "",
            "| Task | Subtask | Status |",
            "|---|---|---|",
        ]
        out += [f"| {a} | {b} | {c} |" for a, b, c in r]
    return "\n".join(out) + "\n"


def main():
    text = build((ROOT / "docs" / "plan.md").read_text(encoding="utf-8"))
    target = ROOT / "docs" / "backlog.md"
    if "--check" in sys.argv:
        return 0 if target.read_text(encoding="utf-8") == text else 1
    target.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
