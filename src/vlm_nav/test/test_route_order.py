"""Plan 31-R.1: the stops of a route are ordered to shorten the travel; the order is never longer than the given one."""
import random

import pytest

from vlm_nav.route_order import (
    EXACT_LIMIT,
    Point,
    RouteOrderError,
    best_order,
    feasible,
    length_in_order,
    nearest_neighbour,
    open_route_length,
    route_summary,
    two_opt,
)

START = Point(x=0.0, y=0.0)


def points(*pairs):
    return [Point(x=x, y=y) for x, y in pairs]


def test_an_order_on_a_line_is_found_without_zigzag():
    stops = points((3, 0), (1, 0), (2, 0))
    assert best_order(START, stops) == [1, 2, 0]
    assert length_in_order(START, stops, [1, 2, 0]) == pytest.approx(3.0)


def test_the_best_order_is_never_longer_than_the_given_order_random():
    rng = random.Random(31)
    for _ in range(200):
        stops = [Point(x=rng.uniform(a=-5, b=5), y=rng.uniform(a=-5, b=5)) for _ in range(rng.randint(a=1, b=7))]
        given = list(range(len(stops)))
        best = best_order(START, stops)
        assert sorted(best) == given
        assert length_in_order(START, stops, best) <= length_in_order(START, stops, given) + 1e-9


def test_the_best_order_is_never_longer_than_nearest_neighbour():
    rng = random.Random(7)
    for _ in range(100):
        stops = [Point(x=rng.uniform(a=0, b=20), y=rng.uniform(a=0, b=20)) for _ in range(rng.randint(a=2, b=8))]
        best = best_order(START, stops)
        nearest = length_in_order(START, stops, nearest_neighbour(START, stops))
        assert length_in_order(START, stops, best) <= nearest + 1e-9


def test_above_the_exact_limit_the_heuristic_still_gives_a_permutation_no_longer_than_given():
    rng = random.Random(3)
    stops = [Point(x=rng.uniform(a=0, b=30), y=rng.uniform(a=0, b=30)) for _ in range(EXACT_LIMIT + 4)]
    order = best_order(START, stops)
    assert sorted(order) == list(range(len(stops)))
    assert length_in_order(START, stops, order) <= length_in_order(START, stops, list(range(len(stops)))) + 1e-9


def test_two_opt_only_shortens():
    stops = points((0, 5), (5, 0), (0, 0), (5, 5))
    start = Point(x=0, y=0)
    before = [0, 1, 2, 3]
    after = two_opt(start, stops, before)
    assert length_in_order(start, stops, after) <= length_in_order(start, stops, before)


def test_a_latest_arrival_time_forces_an_order():
    # A is 2 m out, B is 1 m out on the other side. Visiting B first is shorter (4 m against 5 m), so the free order is
    # B then A. A must be reached by 8 s (2 m at 0.25 m/s), which only the order A then B meets.
    stops = points((2, 0), (-1, 0))
    assert best_order(START, stops) == [1, 0]
    assert best_order(START, stops, latest={0: 8.0}) == [0, 1]


def test_a_time_that_no_order_meets_is_refused():
    stops = points((10, 0), (2, 0))
    with pytest.raises(RouteOrderError):
        best_order(START, stops, latest={1: 1.0})  # 2 m needs 8 s at 0.25 m/s


def test_the_time_limit_changes_the_order_when_it_must():
    stops = points((1, 0), (2, 0), (3, 0))
    assert best_order(START, stops) == [0, 1, 2]
    # stop 2 (at 3 m) must be reached by 13 s: visiting it first (12 s) fits; the plain order would take 12 s too
    assert feasible(START, stops, [0, 1, 2], {2: 13.0}, speed=0.25)
    assert best_order(START, stops, latest={2: 12.0}) == [0, 1, 2]


def test_a_stop_index_that_does_not_exist_is_an_error():
    with pytest.raises(ValueError):
        best_order(START, points((1, 0)), latest={4: 10.0})


def test_no_stops_gives_an_empty_order():
    assert best_order(START, []) == []


def test_the_open_route_starts_at_its_first_stop():
    stops = points((0, 0), (3, 0), (3, 4))
    assert open_route_length(stops, [0, 1, 2]) == pytest.approx(3 + 4)
    assert open_route_length(stops, [0]) == 0.0


def test_the_suggested_order_is_never_longer_than_the_planned_order():
    rng = random.Random(11)
    for _ in range(100):
        stops = [Point(x=rng.uniform(a=0, b=20), y=rng.uniform(a=0, b=20)) for _ in range(rng.randint(a=1, b=7))]
        summary = route_summary(stops)
        assert summary["suggested_length_m"] <= summary["length_m"] + 1e-6
        assert sorted(summary["suggested"]) == [i + 1 for i in range(len(stops))]
        assert summary["planned"] == [i + 1 for i in range(len(stops))]


def test_a_route_already_in_the_best_order_shows_no_saving():
    stops = points((1, 0), (2, 0), (3, 0))
    summary = route_summary(stops)
    assert summary == {"planned": [1, 2, 3], "length_m": 2.0, "suggested": [1, 2, 3],
                       "suggested_length_m": 2.0, "saving_m": 0.0, "exact": True}


def test_a_zigzag_route_shows_the_saving():
    # Planned: 10 -> 1 -> 9 -> 2 (9 + 8 + 7 = 24 m). Suggested: 10 -> 9 -> 2 -> 1 (1 + 7 + 1 = 9 m).
    stops = points((10, 0), (1, 0), (9, 0), (2, 0))
    summary = route_summary(stops)
    assert summary["length_m"] == pytest.approx(24.0)
    assert summary["suggested"] == [1, 3, 4, 2]
    assert summary["suggested_length_m"] == pytest.approx(9.0)
    assert summary["saving_m"] == pytest.approx(15.0)


def test_one_stop_has_no_length():
    assert route_summary(points((4, 4)))["length_m"] == 0.0
