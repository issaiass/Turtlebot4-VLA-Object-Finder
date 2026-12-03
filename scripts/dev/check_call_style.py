#!/usr/bin/env python3
"""Flag calls that pass a bare boolean, None, or number positionally, where a keyword argument is clearer.

Rule (docs/plan.md, lint rule): when a call has two or more arguments and any positional argument is a
literal True, False, None, or number, name the argument. `f(text)` and `f("name")` are not flagged.

Existing violations are listed in scripts/dev/call_style_baseline.txt. The check fails only on NEW ones,
so the codebase is improved as code is touched without a large rewrite.

Usage:
  python3 scripts/dev/check_call_style.py                 check (exit 1 on new violations)
  python3 scripts/dev/check_call_style.py --update        rewrite the baseline with the current violations
"""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASELINE = ROOT / "scripts" / "dev" / "call_style_baseline.txt"
TARGETS = ["src/vlm_nav/vlm_nav", "src/vlm_nav/test", "scripts", "audio"]


def literal_kind(node):
    if isinstance(node, ast.Constant):
        if node.value is None or isinstance(node.value, bool):
            return "bool/None"
        if isinstance(node.value, (int, float)):
            return "number"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant) \
            and isinstance(node.operand.value, (int, float)):
        return "number"
    return None


def violations(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        args = node.args
        if len(args) + len(node.keywords) < 2:
            continue
        for arg in args:
            kind = literal_kind(arg)
            if kind:
                name = getattr(node.func, "attr", None) or getattr(node.func, "id", "?")
                found.append(f"{path.relative_to(ROOT)}:{name} passes a {kind} positionally")
                break
    return found


def current():
    result = []
    for target in TARGETS:
        base = ROOT / target
        files = [base] if base.is_file() else sorted(base.rglob("*.py"))
        for path in files:
            if ".venv" in path.parts:
                continue
            result.extend(violations(path))
    return sorted(result)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    found = current()
    if "--update" in argv:
        BASELINE.write_text("\n".join(found) + "\n", encoding="utf-8")
        print(f"Baseline written: {len(found)} existing violations.")
        return 0
    known = set(BASELINE.read_text(encoding="utf-8").split("\n")) if BASELINE.exists() else set()
    new = [v for v in found if v not in known]
    if new:
        print("New calls that pass literals positionally (name the argument):")
        print("\n".join(new))
        return 1
    print(f"Call style: no new violations ({len(found)} in the baseline).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
