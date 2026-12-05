#!/usr/bin/env python3
"""Score photo search on the confirmed query set (plan tasks 21-A.4 and 21-E.1). No robot and no ROS.

Image to image: `PhotoMemory` with CLIP (fastembed) in an in-memory Qdrant collection.
Caption text: plain word matching over what is stored with a photo (the searched label and the identity answer).
The photos are local files in `artifacts/search/corpus/`; each is checked against its SHA-256 first.

    PYTHONPATH=src/vlm_nav ./.venv/bin/python scripts/dev/photo_search_baseline.py
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "src" / "vlm_nav"))

from vlm_nav.photosearch import CLIP_MODEL, text_tiers  # noqa: E402 - the product's own text search is scored

TOP = 5
NEAR_M = 0.5
NOT_A_CAPTION = {None, "", "-", "rejected"}


def expected_hits(tiers, match, left_out, top=TOP):
    """Matching photos in the first `top` results when photos of one tier come in random order.

    Ignored and left-out photos are removed first, so they count neither for nor against a result.
    """
    hits, free = 0.0, top
    for tier in tiers:
        tier = [key for key in tier if key not in left_out]
        if not tier or free <= 0:
            continue
        taken = min(free, len(tier))
        hits += taken * len(match & set(tier)) / len(tier)
        free -= taken
    return hits


def scores(hits, relevant, top=TOP):
    """precision@top, recall@top, and recall against the most that fits in `top` results."""
    if not relevant:
        return None
    def share(of):
        return round(number=hits / of, ndigits=3)

    return {"hits": round(number=hits, ndigits=2), "relevant": relevant, "precision": share(of=top),
            "recall": share(of=relevant), "of_possible": share(of=min(top, relevant))}


def near_photos(example, poses, distance=NEAR_M):
    """Photos taken within `distance` of where the example was taken. None when the example has no position."""
    if example not in poses:
        return None
    return {key for key, pose in poses.items() if math.dist(poses[example], pose) <= distance}


def photo_path(corpus, key):
    return corpus / (key + ("_clean.png" if key.startswith("robot/") else ".png"))


def load_stored(corpus, labelled):
    """(captions, positions) kept with the photos."""
    captions, poses = {}, {}
    for sidecar in sorted((corpus / "robot").glob("*.json")):
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        key = f"robot/{sidecar.stem}"
        captions[key] = " ".join(str(data[name]) for name in ("label", "identity_answer") if data.get(name))
        if data.get("robot_pose"):
            poses[key] = tuple(data["robot_pose"][:2])
    for name in ("labels.json", "labels_g.json", "labels_h.json"):
        for item in json.loads((labelled / name).read_text(encoding="utf-8")):
            if item.get("confirm") not in NOT_A_CAPTION:
                captions[f"labelled/{item['frame']}"] = item["confirm"]
    return captions, poses


def clip_search(corpus, keys):
    """A function that ranks every stored photo by similarity to one photo, through `PhotoMemory`."""
    from fastembed import ImageEmbedding
    from qdrant_client import QdrantClient

    from vlm_nav.memory import PhotoMemory

    model = ImageEmbedding(model_name=CLIP_MODEL)
    paths = {key: str(photo_path(corpus, key)) for key in keys}
    vectors = dict(zip(paths.values(), model.embed(list(paths.values()))))
    memory = PhotoMemory(client=QdrantClient(location=":memory:"), embed=vectors.__getitem__)
    for key, path in paths.items():
        digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        memory.add(photo_path=path, caption=key, labels=[], verdicts={}, pose=[], sha256=digest)
    return lambda key: [hit["caption"] for hit in memory.search_image(photo_path=paths[key], k=len(paths))]


def evaluate(doc, captions, poses, search):
    """One row per query: image search, image search without near duplicates, and caption text."""
    by_text = {query["text"]: query for query in doc["queries"]}
    chair = set(by_text["red chair"]["match"] + by_text["red chair"]["ignore"] + [by_text["red chair"]["example"]])
    decoys = set(by_text["yellow box with a dark square"]["match"]) - chair
    rows = []
    for query in doc["queries"]:
        match, example = set(query["match"]), query["example"]
        left_out = set(query["ignore"]) | ({example} if example else set())
        tiers = text_tiers(query=query["text"], captions=captions)
        row = {"id": query["id"], "text": query["text"], "image": None, "image_no_near": None,
               "text_search": scores(hits=expected_hits(tiers=tiers, match=match, left_out=left_out),
                                     relevant=len(match)),
               "text_returned": sum(len([key for key in tier if key not in left_out]) for tier in tiers)}
        if example:
            ranked = [key for key in search(example) if key not in left_out]
            row["image"] = scores(hits=len(match & set(ranked[:TOP])), relevant=len(match))
            row["image_top"] = ranked[:TOP]
            if "red chair" in query["text"]:
                row["image_decoys"] = len(decoys & set(ranked[:TOP]))
            near = near_photos(example=example, poses=poses)
            if near is not None:
                far = [key for key in ranked if key not in near]
                row["image_no_near"] = scores(hits=len(match & set(far[:TOP])), relevant=len(match - near))
        rows.append(row)
    return rows


def mean(rows, column, measure):
    values = [row[column][measure] for row in rows if row[column]]
    return (round(number=sum(values) / len(values), ndigits=3), len(values)) if values else (None, 0)


def table(rows):
    """The results as a Markdown table: precision@5 / recall@5 / share of the most possible."""
    def cell(value):
        return "n/a" if value is None else f"{value['precision']:.2f} / {value['recall']:.2f} / " \
                                             f"{value['of_possible']:.2f}"

    lines = ["| Query | Matches | Image | Image, no near photos | Caption text |", "|---|---|---|---|---|"]
    for row in rows:
        total = row["text_search"]["relevant"] if row["text_search"] else 0
        lines.append(f"| {row['id']} {row['text']} | {total} | {cell(row['image'])} | "
                     f"{cell(row['image_no_near'])} | {cell(row['text_search'])} |")
    for column, name in (("image", "Image"), ("image_no_near", "Image, no near photos"),
                         ("text_search", "Caption text")):
        parts = [mean(rows=rows, column=column, measure=m) for m in ("precision", "recall", "of_possible")]
        lines.append(f"{name} mean over {parts[0][1]} queries: precision@5 {parts[0][0]}, recall@5 {parts[1][0]}, "
                     f"of possible {parts[2][0]}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queries", default=str(ROOT / "benchmark" / "photo_queries.json"))
    parser.add_argument("--corpus", default=str(ROOT / "artifacts" / "search" / "corpus"))
    parser.add_argument("--labelled", default=str(ROOT / "artifacts" / "labelled"))
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "search" / "baseline.json"))
    args = parser.parse_args(argv)
    doc = json.loads(Path(args.queries).read_text(encoding="utf-8"))
    corpus = Path(args.corpus)
    for key, digest in doc["corpus"].items():
        path = photo_path(corpus, key)
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            print(f"PHOTO_SEARCH error: {path} is missing or differs from the query set", file=sys.stderr)
            return 1
    captions, poses = load_stored(corpus=corpus, labelled=Path(args.labelled))
    captions = {key: text for key, text in captions.items() if key in doc["corpus"]}
    rows = evaluate(doc=doc, captions=captions, poses=poses, search=clip_search(corpus=corpus, keys=doc["corpus"]))
    result = {"query_set_version": doc["version"], "model": CLIP_MODEL, "photos": len(doc["corpus"]),
              "photos_with_caption": len(captions), "photos_with_position": len(poses), "queries": rows}
    Path(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(f"{result['photos']} photos, {len(captions)} with a caption, {len(poses)} with a position")
    print(table(rows))
    for row in rows:
        extra = f", decoys in the image top 5: {row['image_decoys']}" if "image_decoys" in row else ""
        print(f"{row['id']}: caption text returned {row['text_returned']} photos{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
