"""Search past missions (plan section 21, phase C; standard library only; no ROS imports).

    python3 -m vlm_nav.missionsearch list [--mission TEXT] [--since 2026-12-01] [--until 2026-12-05]
                                          [--label "red chair"] [--verdict confirmed]
    python3 -m vlm_nav.missionsearch show <mission id, or its first characters>

Only missions with a record in the store (`records/<id>.json`) are listed. The files are only read.
"""

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

from vlm_nav import photosearch
from vlm_nav.observability import Journal

SHOWN = 20


def _date(text):
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"give a date as YYYY-MM-DD, not {text!r}") from None


def _detections(conn, mission_id, photos):
    """The detections of a mission, each with the labels it speaks about.

    A rejection read from the journal names no label: it speaks about the labels of its photo, if it has one.
    """
    labels_of = {item["photo"]: item["labels"] for item in photos.values()}
    rows = conn.execute(
        """SELECT d.label, d.verdict, d.reason_code, p.path_annotated AS photo FROM detections AS d
           LEFT JOIN photos AS p ON p.id = d.photo_id WHERE d.mission_id = ? ORDER BY d.id""", (mission_id,))
    found = []
    for row in rows.fetchall():
        entry = dict(row)
        entry["about"] = [entry["label"]] if entry["label"] else labels_of.get(entry["photo"], [])
        found.append(entry)
    return found


def _summary(conn, store, row, detections):
    stops = conn.execute("SELECT COUNT(*) FROM stops WHERE mission_id = ?", (row["id"],)).fetchone()[0]
    shots = conn.execute("SELECT COUNT(*) FROM photos WHERE mission_id = ?", (row["id"],)).fetchone()[0]
    counts = {verdict: sum(d["verdict"] == verdict for d in detections) for verdict in photosearch.VERDICTS}
    return {"id": row["id"], "text": row["text"], "mode": row["mode"], "status": row["status"],
            "created_at": row["created_at"], "started_at": row["started_at"], "finished_at": row["finished_at"],
            "stops": stops, "photos": shots, "confirmed": counts["confirmed"], "unverified": counts["unverified"],
            "rejected": counts["rejected"],
            "labels": sorted({d["label"] for d in detections if d["label"]}),
            "report": photosearch.report_path(store, row["id"])}


def _is_asked_for(summary, detections, mission, since, until, label, verdict):
    if mission:
        asked = photosearch.words(mission)
        in_text = bool(asked) and asked <= photosearch.words(summary["text"])
        if not (in_text or summary["id"].startswith(mission.lower())):
            return False
    day = (summary["created_at"] or "")[:10]
    if (since or until) and not day:
        return False  # a mission without a date is in no date range
    if (since and day < since) or (until and day > until):
        return False
    if label or verdict:  # one detection must satisfy both
        return any((label is None or label in d["about"]) and (verdict is None or d["verdict"] == verdict)
                   for d in detections)
    return True


def _unrecorded(store, recorded):
    return len({path.stem for path in (Path(store) / "journal").glob("[!-]*.jsonl")} - recorded)


def list_missions(store, mission=None, since=None, until=None, label=None, verdict=None, k=SHOWN):
    """The recorded missions that pass every filter, newest first. Dates are UTC days, both ends included."""
    label = None if label is None else " ".join(label.lower().split())
    with photosearch.read_records(store) as (conn, skipped):
        photos = photosearch.photo_items(conn, store=store)
        rows = conn.execute("SELECT * FROM missions ORDER BY created_at DESC, id").fetchall()
        found, labels = [], set()
        for row in rows:
            detections = _detections(conn, row["id"], photos=photos)
            summary = _summary(conn, store=store, row=row, detections=detections)
            labels.update(summary["labels"])
            if _is_asked_for(summary, detections=detections, mission=mission, since=since, until=until, label=label,
                             verdict=verdict):
                found.append(summary)
    message = None
    if label is not None and label not in labels:
        message = photosearch.NO_LABEL
    elif not found:
        message = "no mission passes these filters"
    return {"missions": found[:k], "found": len(found), "recorded": len(rows),
            "without_record": _unrecorded(store, recorded={row["id"] for row in rows}), "message": message,
            "skipped": skipped}


def open_mission(store, wanted):
    """One mission with its stops and photos. `wanted` is its id, or a start of it that fits one mission only.

    Raises ValueError when no mission, or more than one, fits.
    """
    with photosearch.read_records(store) as (conn, skipped):
        rows = conn.execute("SELECT * FROM missions ORDER BY id").fetchall()
        fits = [row for row in rows if row["id"] == wanted] or \
               [row for row in rows if wanted and row["id"].startswith(wanted)]
        if not fits:
            raise ValueError(f"no recorded mission starts with {wanted!r}")
        if len(fits) > 1:
            raise ValueError(f"{len(fits)} missions start with {wanted!r}: {', '.join(row['id'] for row in fits)}")
        row = fits[0]
        photos = photosearch.photo_items(conn, store=store)
        own = {path: item for path, item in photos.items() if item["mission_id"] == row["id"]}
        detections = _detections(conn, row["id"], photos=own)
        stops = []
        for stop in conn.execute("SELECT * FROM stops WHERE mission_id = ? ORDER BY number", (row["id"],)).fetchall():
            cards = [photosearch.result(item) for item in own.values() if item["stop_id"] == stop["id"]]
            stops.append({"number": stop["number"], "x": stop["x"], "y": stop["y"], "reason": stop["reason"],
                          "outcome": stop["outcome"], "photos": cards})
        shown = {card["photo"] for stop in stops for card in stop["photos"]}
        others = [photosearch.result(item) for path, item in sorted(own.items()) if path not in shown]
        return {"mission": _summary(conn, store=store, row=row, detections=detections), "stops": stops,
                "other_photos": others,
                "rejected_without_photo": [d["reason_code"] for d in detections
                                           if d["verdict"] == "rejected" and d["photo"] is None],
                "journal_entries": len(Journal(Path(store) / "journal").read(row["id"])), "skipped": skipped}


def _line(summary):
    return (f"{summary['id']}  {(summary['created_at'] or 'unknown date')[:19]}  {summary['status']}"
            f"  \"{summary['text']}\"\n    stops {summary['stops']}, photos {summary['photos']},"
            f" confirmed {summary['confirmed']}, unverified {summary['unverified']}, rejected {summary['rejected']}"
            f"  [{', '.join(summary['labels']) or 'no label'}]")


def render_list(answer):
    lines = [answer["message"]] if answer["message"] else []
    lines += [_line(summary) for summary in answer["missions"]]
    lines.append(f"{len(answer['missions'])} of {answer['found']} shown; {answer['recorded']} missions recorded")
    if answer["without_record"]:
        lines.append(f"{answer['without_record']} older journals have no mission record and are not searched")
    return "\n".join(lines)


def _cards(cards):
    return photosearch.render({"results": cards, "found": len(cards), "message": None})


def render_mission(answer):
    summary = answer["mission"]
    lines = [_line(summary), f"    mode {summary['mode'] or 'unknown'}, finished {summary['finished_at'] or 'unknown'}",
             f"    report {summary['report'] or 'none'}"]
    for stop in answer["stops"]:
        place = "unknown" if stop["x"] is None else f"({stop['x']:.2f}, {stop['y']:.2f})"
        outcome = stop["outcome"] or "unknown"
        lines.append(f"Stop {stop['number']} at {place}: {outcome}. {stop['reason'] or ''}".rstrip())
        lines.append(_cards(stop["photos"]) if stop["photos"] else "   no photo")
    if not answer["stops"]:
        lines.append("No planned stops.")
    if answer["other_photos"]:
        lines.append("Photos not tied to a stop:")
        lines.append(_cards(answer["other_photos"]))
    if answer["rejected_without_photo"]:
        lines.append(f"Rejected without a photo: {', '.join(answer['rejected_without_photo'])}")
    return "\n".join(lines)


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--store", default=os.environ.get("MISSION_STORE"))
    common.add_argument("--json", action="store_true")
    parser = argparse.ArgumentParser(description="Search past missions.")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", parents=[common])
    listing.add_argument("--mission", help="the start of a mission id, or words of its text")
    listing.add_argument("--since", type=_date)
    listing.add_argument("--until", type=_date)
    listing.add_argument("--label")
    listing.add_argument("--verdict", choices=photosearch.VERDICTS)
    listing.add_argument("-k", type=int, default=SHOWN)
    commands.add_parser("show", parents=[common]).add_argument("id")
    args = parser.parse_args(argv)
    if not args.store:
        parser.error("give --store or set MISSION_STORE")
    if args.command == "list":
        answer = list_missions(store=args.store, mission=args.mission, since=args.since, until=args.until,
                               label=args.label, verdict=args.verdict, k=args.k)
        text = render_list
    else:
        try:
            answer = open_mission(store=args.store, wanted=args.id)
        except ValueError as error:
            print(f"MISSION_SEARCH error: {error}", file=sys.stderr)
            return 1
        text = render_mission
    for path, why in answer["skipped"]:
        print(f"MISSION_SEARCH warning: skipped {path}: {why}", file=sys.stderr)
    print(json.dumps(answer, indent=1) if args.json else text(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
