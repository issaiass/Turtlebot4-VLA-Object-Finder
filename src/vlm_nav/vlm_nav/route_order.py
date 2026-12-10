"""Order the stops of a route to shorten the travel (plan section 31, task 31-R.1). Pure logic, no ROS imports.

Lengths are straight-line distances between points, a lower bound on the drive (the planner's paths are longer, see
docs/planner_comparison.md). Up to EXACT_LIMIT stops the best order is found by trying every order; above that a
nearest-neighbour order is improved by swapping pairs of stops until no swap helps (2-opt). Optional latest-arrival
times (seconds from the start at a given speed) are respected: an order that arrives late at a stop is not used.
"""

import itertools
import math
from dataclasses import dataclass

EXACT_LIMIT = 8  # 8! = 40320 orders: fast enough in Python; above this the 2-opt heuristic is used
DEFAULT_SPEED_MPS = 0.25  # the agent's speed cap (envelope.yaml); arrival times use it


class RouteOrderError(ValueError):
    """No order of the stops meets the latest-arrival times."""


@dataclass(frozen=True)
class Point:
    x: float
    y: float


def leg(a, b):
    return math.dist((a.x, a.y), (b.x, b.y))


def length_in_order(start, stops, order):
    """Straight-line length of the route that visits `stops` in the index order `order`, from `start`."""
    total, previous = 0.0, start
    for index in order:
        total += leg(previous, stops[index])
        previous = stops[index]
    return total


def feasible(start, stops, order, latest, speed):
    """True when every stop with a latest arrival time is reached in time, at `speed` m/s, along the straight legs."""
    elapsed, previous = 0.0, start
    for index in order:
        elapsed += leg(previous, stops[index]) / speed
        if index in latest and elapsed > latest[index] + 1e-9:
            return False
        previous = stops[index]
    return True


def nearest_neighbour(start, stops):
    left, order, current = set(range(len(stops))), [], start
    while left:
        index = min(left, key=lambda i: (leg(current, stops[i]), i))
        order.append(index)
        left.remove(index)
        current = stops[index]
    return order


def two_opt(start, stops, order):
    """Reverse any stretch of the order that shortens the route, until none does."""
    best = list(order)
    improved = True
    while improved:
        improved = False
        for i in range(len(best)):
            for j in range(i + 1, len(best)):
                candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                if length_in_order(start, stops, candidate) < length_in_order(start, stops, best) - 1e-9:
                    best, improved = candidate, True
    return best


def best_order(start, stops, latest=None, speed=DEFAULT_SPEED_MPS):
    """The shortest order of `stops` from `start` that meets `latest` (a dict: stop index -> seconds).

    Returns the list of stop indices in visiting order. Raises RouteOrderError when no order can meet the times.
    """
    stops = list(stops)
    latest = dict(latest or {})
    if not stops:
        return []
    if any(index not in range(len(stops)) for index in latest):
        raise ValueError("a latest-arrival time names a stop that does not exist")
    if len(stops) <= EXACT_LIMIT:
        candidates = itertools.permutations(range(len(stops)))
        feasible_orders = [o for o in candidates if feasible(start, stops, o, latest, speed)]
        if not feasible_orders:
            raise RouteOrderError("no order of the stops reaches each one in time")
        return list(min(feasible_orders, key=lambda o: (length_in_order(start, stops, o), o)))
    order = two_opt(start, stops, nearest_neighbour(start, stops))
    if not feasible(start, stops, order, latest, speed):
        # The heuristic ignores times; when it misses one, fall back to the given order if that meets them.
        given = list(range(len(stops)))
        if feasible(start, stops, given, latest, speed):
            return given
        raise RouteOrderError("the heuristic order misses a latest-arrival time for more than 8 stops")
    return order


def open_route_length(stops, order):
    """Length of a route that starts at its first stop in `order` (no start point is known for a route proposal)."""
    if len(order) < 2:
        return 0.0
    return length_in_order(stops[order[0]], stops, order[1:])


def best_open_order(stops):
    """The shortest order of `stops` when the route begins at whichever stop is first. Exact up to EXACT_LIMIT stops."""
    stops = list(stops)
    if len(stops) <= 1:
        return list(range(len(stops)))
    if len(stops) <= EXACT_LIMIT:
        return list(min(itertools.permutations(range(len(stops))),
                        key=lambda o: (open_route_length(stops, list(o)), o)))
    return two_opt_open(stops, list(range(len(stops))))


def two_opt_open(stops, order):
    best = list(order)
    improved = True
    while improved:
        improved = False
        for i in range(len(best)):
            for j in range(i + 1, len(best)):
                candidate = best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                if open_route_length(stops, candidate) < open_route_length(stops, best) - 1e-9:
                    best, improved = candidate, True
    return best


def route_summary(stops):
    """What the operator sees before approving: the order that will run, its length, and a shorter order if one exists.

    Stops are numbered from 1 in the order given. The order that runs is always the given one; `best_order` is only a
    suggestion, shown next to it, and it is not run unless the route is changed.
    """
    stops = list(stops)
    planned = list(range(len(stops)))
    best = best_open_order(stops)
    planned_m = round(open_route_length(stops, planned), ndigits=2)
    best_m = round(open_route_length(stops, best), ndigits=2)
    saving = round(planned_m - best_m, ndigits=2)
    saving = saving if saving > 0 else 0.0
    return {
        "planned": [i + 1 for i in planned],
        "length_m": planned_m,
        "suggested": [i + 1 for i in best],
        "suggested_length_m": best_m,
        "saving_m": saving,
        "exact": len(stops) <= EXACT_LIMIT,
    }
