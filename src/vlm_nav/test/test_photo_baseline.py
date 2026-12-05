"""Scoring of the photo search baseline (plan task 21-A.4). No model, no photos."""

import sys
from pathlib import Path

sys.path = [str(Path(__file__).resolve().parents[3] / "scripts" / "dev")] + sys.path

import photo_search_baseline as baseline  # noqa: E402


def test_text_tiers_rank_by_the_number_of_query_words_and_skip_photos_with_none():
    captions = {"a": "red chair", "b": "chair", "c": "blue barrel", "d": "Red CHAIR with legs"}
    assert baseline.text_tiers(query="a red chair", captions=captions) == [["a", "d"], ["b"]]
    assert baseline.text_tiers(query="forklift", captions=captions) == []


def test_expected_hits_shares_the_last_places_among_tied_photos():
    tiers = [["a"], ["b", "c", "d", "e"]]
    assert baseline.expected_hits(tiers=tiers, match={"a", "b"}, left_out=set(), top=3) == 1.5


def test_left_out_photos_count_neither_for_nor_against():
    tiers = [["example", "tiny", "a", "b"]]
    assert baseline.expected_hits(tiers=tiers, match={"a"}, left_out={"example", "tiny"}, top=2) == 1.0


def test_scores_also_report_the_share_of_what_fits_in_the_results():
    assert baseline.scores(hits=5, relevant=100) == {
        "hits": 5, "relevant": 100, "precision": 1.0, "recall": 0.05, "of_possible": 1.0}
    assert baseline.scores(hits=0, relevant=0) is None


def test_near_photos_need_a_position_for_the_example():
    poses = {"a": (0.0, 0.0), "b": (0.3, 0.0), "c": (2.0, 0.0)}
    assert baseline.near_photos(example="a", poses=poses) == {"a", "b"}
    assert baseline.near_photos(example="labelled/f01", poses=poses) is None
