"""Find past sightings with their evidence (plan section 21, phase B; no ROS imports).

Photos come from two places: the mission records of the store (`records/<id>.json`, with verdicts) and the folder
where the robot saves its sightings (`<label>_<number>.png` with a record beside it). Both are only read.

    python3 -m vlm_nav.photosearch text "red chair"          caption and label words (standard library only)
    python3 -m vlm_nav.photosearch label "forklift"          photos of one label, or "no matches for this label"
    python3 -m vlm_nav.photosearch sync [--watch 30]         add new photos to the similarity index
    python3 -m vlm_nav.photosearch image PHOTO [--label L]   photos that look like this one

`sync` and `image` need `fastembed` and `qdrant-client` (the `search` service). Every result carries a verdict:
`confirmed`, `unverified` or `rejected`. A photo that no mission record mentions is `unverified`.
"""

import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

from vlm_nav import runindex
from vlm_nav.observability import Journal

CLIP_MODEL = "Qdrant/clip-ViT-B-32-vision"
TOP = 5
STOP_WORDS = {"a", "an", "and", "behind", "next", "of", "on", "the", "to", "with"}
VERDICTS = ("confirmed", "rejected", "unverified")  # the strongest statement about a photo first
MARKS = {"confirmed": "[CONFIRMED]", "unverified": "[? unverified]", "rejected": "[x REJECTED]"}
NO_LABEL = "no matches for this label"
_COUNTED = re.compile(r"_\d+$")


def words(text):
    """The words of a text that carry meaning."""
    return set(re.findall(pattern=r"[a-z]+", string=(text or "").lower())) - STOP_WORDS


def text_tiers(query, captions):
    """Photos with at least one query word, in groups of equal word count, best group first."""
    wanted = words(query)
    groups = {}
    for key, caption in captions.items():
        found = len(wanted & words(caption))
        if found:
            groups.setdefault(found, []).append(key)
    return [sorted(groups[count]) for count in sorted(groups, reverse=True)]


def _sha256(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _sidecar(path):
    try:
        data = json.loads(Path(path).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _item(path, clean, sha256, taken_at, pose):
    return {"photo": path, "image": clean if clean and Path(clean).is_file() else path, "sha256": sha256,
            "taken_at": taken_at, "pose": pose, "labels": [], "verdicts": [], "mission_id": None,
            "mission_text": None, "report": None, "identity_named": None}


def _add_words(item, texts):
    item["caption"] = "; ".join(dict.fromkeys(text for text in [item.get("caption"), *texts] if text))


@contextlib.contextmanager
def read_records(store):
    """(an index in memory of the mission records and journals, files that could not be read).

    The store is only read: the run index file there is not opened.
    """
    store = Path(store)
    journal = Journal(store / "journal")
    skipped = []
    with contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as conn:
        conn.row_factory = sqlite3.Row
        for statement in runindex.SCHEMA:
            conn.execute(statement)
        for path in sorted((store / runindex.RECORDS).glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                with runindex.transaction(conn):
                    runindex.index_mission(conn, record, journal.read(record["id"]))
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
                skipped.append((str(path), f"{type(error).__name__}: {error}"))
        yield conn, skipped


def report_path(store, mission_id):
    """The mission's PDF report, or None when there is none."""
    path = Path(store) / "reports" / f"{mission_id}.pdf"
    return str(path) if path.is_file() else None


def photo_items(conn, store):
    """The photos of the mission records by path, each with its verdicts and mission."""
    photos = {}
    rows = conn.execute("""SELECT p.*, m.text FROM photos AS p JOIN missions AS m ON m.id = p.mission_id
                           ORDER BY m.created_at, p.id""")
    for row in rows.fetchall():
        path = row["path_annotated"]
        pose = None if row["pose_x"] is None else [row["pose_x"], row["pose_y"]]
        item = _item(path=path, clean=row["path_clean"], sha256=row["sha256"], taken_at=row["taken_at"], pose=pose)
        item.update(mission_id=row["mission_id"], mission_text=row["text"], stop_id=row["stop_id"],
                    report=report_path(store, row["mission_id"]))
        found = conn.execute("SELECT label, verdict, reason_code FROM detections WHERE photo_id = ?", (row["id"],))
        for label, verdict, code in found.fetchall():
            item["verdicts"].append({"label": label, "verdict": verdict, "reason_code": code})
            if label and label not in item["labels"]:
                item["labels"].append(label)
        side = _sidecar(path)
        if side.get("label") and side["label"] not in item["labels"]:
            item["labels"].append(side["label"])
        item["identity_named"] = side.get("identity_named")
        _add_words(item, [*item["labels"], side.get("identity_answer")])
        photos[path] = item
    return photos


def recorded_photos(store):
    """(photos of the mission records, files that could not be read)."""
    with read_records(store) as (conn, skipped):
        return photo_items(conn, store=store), skipped


def collect(store, robot_photos):
    """Every searchable photo by its path, and the files that could not be read."""
    photos, skipped = recorded_photos(store)
    for path in sorted(Path(robot_photos).glob("*.png")):
        if path.stem.endswith("_clean") or str(path) in photos:
            continue
        side = _sidecar(path)
        label = side.get("label") or _COUNTED.sub(repl="", string=path.stem).replace("_", " ")
        try:
            taken = datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.timezone.utc).isoformat()
        except OSError:
            continue
        pose = side.get("robot_pose")
        item = _item(path=str(path), clean=str(path.with_name(path.stem + "_clean.png")), sha256=_sha256(path),
                     taken_at=taken, pose=None if pose is None else list(pose[:2]))
        item["labels"] = [label]
        item["identity_named"] = side.get("identity_named")
        _add_words(item, [label, side.get("identity_answer")])
        photos[str(path)] = item
    return photos, skipped


def verdict_of(item, label=None):
    """(verdict, reason code) of a photo, for one label when given. Without a statement it is `unverified`.

    A rejection read from the journal names no label: it applies to the whole photo.
    """
    about = [v for v in item["verdicts"] if label is None or v["label"] in (label, None)]
    named = [v for v in about if label is not None and v["label"] == label]
    for verdict in VERDICTS:
        for entry in named or about:
            if entry["verdict"] == verdict:
                return verdict, entry["reason_code"]
    return "unverified", None


def result(item, label=None, score=None):
    """One result card: the verdict and the evidence behind it."""
    verdict, code = verdict_of(item, label=label)
    changed = item["sha256"] is None or _sha256(item["photo"]) != item["sha256"]
    return {"verdict": verdict, "reason_code": code, "score": score, "labels": item["labels"],
            "caption": item["caption"], "pose": item["pose"], "taken_at": item["taken_at"],
            "mission_id": item["mission_id"], "mission_text": item["mission_text"], "sha256": item["sha256"],
            "photo": item["photo"], "report": item["report"], "file_changed": changed,
            "identity_named": item.get("identity_named")}


def _confirmed_then_newest(items, label=None):
    ordered = sorted(items, key=lambda item: item["taken_at"] or "", reverse=True)
    return sorted(ordered, key=lambda item: VERDICTS.index(verdict_of(item, label=label)[0]))  # a stable sort


def search_text(photos, query, k=TOP):
    """Photos whose caption or labels share words with the query: most words first, then verdict, then newest."""
    wanted = words(query)
    tiers = text_tiers(query=query, captions={key: item["caption"] for key, item in photos.items()})
    ordered = [item for tier in tiers for item in _confirmed_then_newest([photos[key] for key in tier])]
    results = [dict(result(item), words=len(wanted & words(item["caption"]))) for item in ordered[:k]]
    message = None
    if not results:
        message = "no photo has any of these words"
    elif results[0]["words"] < len(wanted):
        message = "no photo has every word: these match only in part"
    return {"results": results, "found": len(ordered), "message": message}


def search_label(photos, label, k=TOP):
    """Photos of one label, confirmed first. A label never detected gives `no matches for this label`."""
    label = " ".join((label or "").lower().split())
    matching = [item for item in photos.values() if label in item["labels"]]
    results = [result(item, label=label) for item in _confirmed_then_newest(matching, label=label)[:k]]
    return {"results": results, "found": len(matching), "message": None if matching else NO_LABEL}


def clip_embedder(cache=None):
    """A function from an image file to its CLIP vector. The model is loaded on the first photo."""
    model = []

    def embed(path):
        if not model:
            from fastembed import ImageEmbedding

            model.append(ImageEmbedding(model_name=CLIP_MODEL, cache_dir=cache))
        return next(iter(model[0].embed([str(path)])))

    return embed


@contextlib.contextmanager
def open_memory(index, embed):
    """The photo index in the folder `index`. One user at a time: others wait for the lock."""
    from qdrant_client import QdrantClient

    from vlm_nav.memory import PhotoMemory

    index = Path(index)
    index.mkdir(parents=True, exist_ok=True)
    with open(index / "lock", "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        client = QdrantClient(path=str(index / "qdrant"))
        try:
            yield PhotoMemory(client=client, embed=embed)
        finally:
            client.close()


def sync(memory, photos):
    """Add new photos, and renew those whose verdicts or caption changed.

    A photo that no longer has the SHA-256 of its record is not added: it is not the evidence the mission saw.
    Returns {"added": n, "unchanged": n, "skipped": [(photo, why)]}.
    """
    stored = memory.indexed()
    added, unchanged, skipped = 0, 0, []
    for path, item in photos.items():
        verdicts = {}
        for label in item["labels"]:
            verdicts[label] = verdict_of(item, label=label)[0]
        old = stored.get(path)
        if old and (old["sha256"], old["verdicts"], old["caption"]) == (item["sha256"], verdicts, item["caption"]):
            unchanged += 1
            continue
        if item["sha256"] is None or _sha256(path) != item["sha256"]:
            skipped.append((path, "the file is missing or differs from the mission record"))
            continue
        try:
            memory.add(photo_path=item["image"], caption=item["caption"], labels=item["labels"], verdicts=verdicts,
                       pose=item["pose"] or [], sha256=item["sha256"], record=path)
        except Exception as error:  # noqa: BLE001 - one unreadable photo must not stop the others
            skipped.append((path, f"{type(error).__name__}: {error}"))
            continue
        added += 1
    return {"added": added, "unchanged": unchanged, "skipped": skipped}


def search_image(memory, photos, query_photo, k=TOP, label=None):
    """The photos most similar to `query_photo`, best first. The photo asked about is not among its own results."""
    if label is not None:
        label = " ".join(label.lower().split())
        if not any(label in item["labels"] for item in photos.values()):
            return {"results": [], "found": 0, "message": NO_LABEL}
    asked = _sha256(query_photo)
    own = {path for path, item in photos.items()
           if str(query_photo) in (path, item["image"]) or asked in (item["sha256"], _sha256(item["image"]))}
    matches = []
    for hit in memory.search_vector(memory.embed(str(query_photo)), k=len(memory.indexed()) or TOP):
        item = photos.get(hit["record"])
        if item is None or hit["record"] in own or (label is not None and label not in item["labels"]):
            continue
        matches.append((item, hit["score"]))
    results = [result(item, label=label, score=score) for item, score in matches[:k]]
    message = None if matches else "the photo index has nothing to compare with: run sync first"
    return {"results": results, "found": len(matches), "message": message}


def render(answer):
    """The results as text. The verdict leads each result; unverified and rejected ones are marked as such."""
    lines = [answer["message"]] if answer["message"] else []
    for number, card in enumerate(answer["results"], start=1):
        score = "" if card["score"] is None else f"  similarity {card['score']:.4f}"
        code = f" ({card['reason_code']})" if card["reason_code"] else ""
        pose = "unknown" if not card["pose"] else f"({card['pose'][0]:.2f}, {card['pose'][1]:.2f})"
        mission = "none recorded" if card["mission_id"] is None else f"{card['mission_id']} \"{card['mission_text']}\""
        lines.append(f"{number}. {MARKS[card['verdict']]}{code} {', '.join(card['labels']) or 'no label'}{score}")
        lines.append(f"   taken {card['taken_at'] or 'unknown'}, robot at {pose}")
        lines.append(f"   mission {mission}")
        lines.append(f"   report {card['report'] or 'none'}")
        lines.append(f"   sha256 {card['sha256'] or 'unknown'}" +
                     ("  WARNING: the file no longer matches" if card["file_changed"] else ""))
        lines.append(f"   photo {card['photo']}")
    if answer["found"] > len(answer["results"]):
        lines.append(f"{len(answer['results'])} of {answer['found']} shown")
    return "\n".join(lines)


def _sync_once(args, photos, skipped):
    with open_memory(index=args.index, embed=clip_embedder(args.model_cache)) as memory:
        done = sync(memory=memory, photos=photos)
    for path, why in skipped + done["skipped"]:
        print(f"PHOTO_SEARCH warning: skipped {path}: {why}", file=sys.stderr)
    return done


def _watch(args):
    """Sync again and again. A photo that stays unreadable is reported once; the index opens only on a change."""
    seen = None
    while True:
        try:
            photos, skipped = collect(store=args.store, robot_photos=args.robot_photos)
            state = {path: (item["sha256"], item["caption"], json.dumps(item["verdicts"]))
                     for path, item in photos.items()}
            if state != seen:
                done = _sync_once(args, photos=photos, skipped=skipped)
                print(f"added {done['added']}, unchanged {done['unchanged']}", flush=True)
                seen = state
        except Exception as error:  # noqa: BLE001 - the watcher tries again at the next turn
            print(f"PHOTO_SEARCH warning: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        time.sleep(args.watch)


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--store", default=os.environ.get("MISSION_STORE"))
    common.add_argument("--robot-photos", default=os.environ.get("ROBOT_PHOTOS", "/ws/agent_photos"))
    common.add_argument("--index", default=os.environ.get("SEARCH_INDEX", "/search"))
    common.add_argument("--model-cache", default=os.environ.get("MODEL_CACHE"))
    found = argparse.ArgumentParser(add_help=False, parents=[common])
    found.add_argument("-k", type=int, default=TOP)
    found.add_argument("--json", action="store_true")
    parser = argparse.ArgumentParser(description="Find past sightings with their evidence.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("text", parents=[found]).add_argument("query")
    commands.add_parser("label", parents=[found]).add_argument("label")
    image = commands.add_parser("image", parents=[found])
    image.add_argument("photo")
    image.add_argument("--label", dest="only")
    commands.add_parser("sync", parents=[common]).add_argument("--watch", type=float, metavar="SECONDS")
    args = parser.parse_args(argv)
    if not args.store:
        parser.error("give --store or set MISSION_STORE")
    if args.command == "sync" and args.watch:
        _watch(args)
    photos, skipped = collect(store=args.store, robot_photos=args.robot_photos)
    if args.command == "sync":
        done = _sync_once(args, photos=photos, skipped=skipped)
        print(f"added {done['added']}, unchanged {done['unchanged']}, skipped {len(skipped) + len(done['skipped'])}")
        return 0
    for path, why in skipped:
        print(f"PHOTO_SEARCH warning: skipped {path}: {why}", file=sys.stderr)
    if args.command == "text":
        answer = search_text(photos=photos, query=args.query, k=args.k)
    elif args.command == "label":
        answer = search_label(photos=photos, label=args.label, k=args.k)
    else:
        if not Path(args.photo).is_file():
            parser.error(f"no such photo: {args.photo}")
        with open_memory(index=args.index, embed=clip_embedder(args.model_cache)) as memory:
            answer = search_image(memory=memory, photos=photos, query_photo=args.photo, k=args.k, label=args.only)
    print(json.dumps(answer, indent=1) if args.json else render(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
