"""The photo search query set (plan tasks 21-A.1 to 21-A.3). The photos themselves stay local and are not needed."""

import json
from pathlib import Path

QUERIES = Path(__file__).resolve().parents[3] / "benchmark" / "photo_queries.json"


def load():
    return json.loads(QUERIES.read_text(encoding="utf-8"))


def test_the_set_has_15_to_20_queries_with_unique_ids_and_texts():
    queries = load()["queries"]
    assert 15 <= len(queries) <= 20
    assert len({q["id"] for q in queries}) == len(queries)
    assert len({q["text"] for q in queries}) == len(queries)


def test_every_listed_photo_is_in_the_corpus_and_listed_once():
    doc = load()
    for q in doc["queries"]:
        listed = q["match"] + q["ignore"] + ([q["example"]] if q["example"] else [])
        assert len(listed) == len(set(listed)), q["id"]
        assert set(listed) <= set(doc["corpus"]), q["id"]


def test_known_weak_cases_and_a_no_match_query_are_included():
    queries = {q["text"]: q for q in load()["queries"]}
    assert queries["partly hidden red chair"]["match"]
    decoy = queries["yellow box with a dark square"]
    assert set(decoy["match"]) - set(queries["red chair"]["match"])  # decoy photos without a red chair
    assert queries["forklift"]["match"] == [] and queries["forklift"]["example"] is None
