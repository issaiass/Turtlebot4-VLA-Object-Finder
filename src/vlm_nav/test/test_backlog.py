"""docs/backlog.md is made from docs/plan.md by scripts/dev/make_backlog.py: it must not be left out of date."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "scripts" / "dev")]
import make_backlog  # noqa: E402


def test_the_backlog_file_is_what_the_script_makes_from_the_plan():
    made = make_backlog.build((ROOT / "docs" / "plan.md").read_text(encoding="utf-8"))
    assert (ROOT / "docs" / "backlog.md").read_text(encoding="utf-8") == made, (
        "docs/backlog.md is out of date: run python3 scripts/dev/make_backlog.py")


def test_the_totals_add_up():
    text = (ROOT / "docs" / "backlog.md").read_text(encoding="utf-8")
    rows = [line.split("|") for line in text.splitlines() if line.startswith("| ")]
    epics = [r for r in rows if len(r) == 9 and r[1].strip() not in ("Epic", "") and r[5].strip().isdigit()]
    assert len(epics) >= 30
    done = sum(int(r[5]) for r in epics)
    total_line = next(line for line in text.splitlines() if "Total (lowest-level items)" in line)
    assert f"**{done}**" in total_line


def test_the_header_does_not_claim_more_than_it_does():
    head = (ROOT / "docs" / "backlog.md").read_text(encoding="utf-8").splitlines()[:8]
    joined = " ".join(head)
    assert "make_backlog.py" in joined and "snapshot" not in joined
