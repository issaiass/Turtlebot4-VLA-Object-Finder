#!/usr/bin/env python3
"""Score how well typed sentences become goals (plan tasks 36-A.2 and 36-C.4). No robot and no ROS.

Each sentence of `benchmark/sentences.json` goes through the product's own prompt, the product's model call
(`InferenceClient.complete`, temperature 0, JSON mode), its one retry and its `parse_goal`, and the goal is
compared with the expected one. The model server must be running (default http://127.0.0.1:8081).

    PYTHONPATH=src/vlm_nav ./.venv/bin/python scripts/dev/sentence_baseline.py [--repeats 2] [--only s05]
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "src" / "vlm_nav"))

from vlm_nav.agent_goal import read_goal  # noqa: E402 - the product's own prompt, retry and parsing are scored
from vlm_nav.perception import InferenceClient  # noqa: E402
from vlm_nav.reasons import RejectedInput  # noqa: E402

TOKENS = 256


def words_of(*texts):
    return set(re.findall(pattern=r"[^\W\d_]+|\d+", string=" ".join(texts).lower()))


def target_match(spec, expected):
    """'equal' when the target's words are exactly one alternative, 'close' when one alternative is inside them."""
    have = words_of(spec.label, *spec.attributes)
    alternatives = [set(alt) for alt in expected["words"]]
    if any(have == alt for alt in alternatives):
        return "equal"
    return "close" if any(alt <= have for alt in alternatives) else "different"


def compare(goal, expected):
    """'equal', 'close' or 'different' for an accepted goal against the expected one."""
    if len(goal.targets) != len(expected["targets"]):
        return "different"
    levels = []
    for spec, want in zip(goal.targets, expected["targets"]):
        level = target_match(spec=spec, expected=want)
        if want.get("relation", "") != spec.relation:
            level = "different"
        elif spec.relation and not set(want["relation_to"].split()) <= words_of(spec.relation_to):
            level = "different"
        levels.append(level)
    made = [(end.action, end.value) for end in goal.end_actions]
    wanted = [(kind, value) for kind, value in expected["end"]]
    if len(made) != len(wanted) or any(
        a != b or (a == "rotate" and abs(float(x) - float(y)) > 1.0) or (a != "rotate" and x != y)
        for (a, x), (b, y) in zip(made, wanted)
    ):
        return "different"
    if "different" in levels:
        return "different"
    return "close" if "close" in levels else "equal"


def passed(kind, outcome):
    """Whether an outcome ('equal', 'close', 'different', 'refused') is right for the sentence's expectation."""
    if kind == "refuse":
        return outcome == "refused"
    if kind == "goal_or_refuse":
        return outcome in ("refused", "equal", "close")
    return outcome in ("equal", "close")


def run_one(client, zones, sentence, expected):
    """(outcome, detail) for one sentence."""
    answers = []

    def ask(prompt):
        answers.append(client.complete(jpeg=None, prompt=prompt, tokens=TOKENS))
        return answers[-1]

    try:
        goal = read_goal(sentence, zones, ask=ask)
    except RejectedInput as problem:
        return "refused", f"{problem.code}: {problem.message}", " || ".join(answers)
    text = " || ".join(answers)
    if expected["kind"] == "refuse":
        return "different", "accepted a goal", text
    return compare(goal=goal, expected=expected), "", text


def table(rows):
    lines = ["| Id | Group | Sentence | Expected | Outcome | Pass |", "|---|---|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['id']} | {row['group']} | {row['text']} | {row['kind']} | "
                     f"{' / '.join(row['outcomes'])} | {'yes' if row['passed'] else 'NO'} |")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sentences", default=str(ROOT / "benchmark" / "sentences.json"))
    parser.add_argument("--url", default="http://127.0.0.1:8081")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "sentences" / "baseline.json"))
    args = parser.parse_args(argv)
    doc = json.loads(Path(args.sentences).read_text(encoding="utf-8"))
    client = InferenceClient(args.url, timeout=120.0, box_convention="normalized")
    rows = []
    for item in doc["sentences"]:
        if args.only and item["id"] not in args.only:
            continue
        outcomes, details, answers = [], [], []
        for _ in range(args.repeats):
            outcome, detail, text = run_one(client, zones=doc["zones"], sentence=item["text"], expected=item["expect"])
            outcomes.append(outcome)
            details.append(detail)
            answers.append(text)
        rows.append({"id": item["id"], "group": item["group"], "language": item["language"], "text": item["text"],
                     "kind": item["expect"]["kind"], "outcomes": outcomes, "details": details, "answers": answers,
                     "passed": all(passed(kind=item["expect"]["kind"], outcome=o) for o in outcomes),
                     "stable": len(set(outcomes)) == 1})
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"version": doc["version"], "repeats": args.repeats, "rows": rows},
                                         indent=1, ensure_ascii=False), encoding="utf-8")
    print(table(rows))
    groups = {}
    for row in rows:
        groups.setdefault(row["group"], []).append(row["passed"])
    for group, flags in groups.items():
        print(f"{group}: {sum(flags)} of {len(flags)}")
    print(f"all: {sum(r['passed'] for r in rows)} of {len(rows)} sentences right in every run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
