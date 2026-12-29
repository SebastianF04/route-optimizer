"""Find the fastest order to visit a set of stops.

This is the travelling salesman problem (TSP). The input is a table of travel
times where ``times[a][b]`` is the time to drive from stop ``a`` to stop ``b``.
The table does not have to be symmetric: one-way streets and turn restrictions
often make A -> B slower than B -> A.

Two methods are used, depending on the number of stops:

* **Exact** (Held-Karp dynamic programming) for short routes. The answer is
  guaranteed to be the best possible.
* **Heuristic** (iterated local search) for longer routes. The number of
  possible orders grows factorially, so instead of trying them all we build a
  reasonable route and keep improving it.

Stop 0 is always the starting point.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import accumulate

Matrix = Sequence[Sequence[float]]

# Held-Karp needs time proportional to 2^n * n^2, so each extra stop more than
# doubles the work. 16 locations (the start and 15 stops) take about a second.
MAX_EXACT_LOCATIONS = 16

# Local search settings.
NEIGHBOURS = 10  # how many of the nearest stops to consider connecting each stop to
KICK_WINDOW = 100  # how far apart the cuts of a random kick can be


@dataclass(frozen=True)
class Solution:
    """A visiting order and how long it takes to drive.

    ``is_proven_optimal`` means that no other order is faster, as long as stops
    at the same place are made in a single visit.
    """

    order: list[int]
    duration: float
    is_proven_optimal: bool


def solve(
    times: Matrix,
    *,
    return_to_start: bool = True,
    iterations: int = 5000,
    seed: int = 0,
) -> Solution:
    """Return the fastest route found that starts at 0 and visits every stop.

    ``iterations`` and ``seed`` only affect the heuristic. The same inputs
    always give the same route.
    """
    _validate(times)
    # Several packages for one address are a single stop, visited once.
    places = _group_same_place(times)
    if not return_to_start:
        # If driving back to the start is free, the best round trip is also the
        # best one-way trip, so the solvers only need to handle round trips.
        times = [[0.0, *row[1:]] for row in times]

    firsts = [place[0] for place in places]
    place_times = [[times[a][b] for b in firsts] for a in firsts]
    if len(places) <= MAX_EXACT_LOCATIONS:
        place_order = held_karp(place_times)
        proven = True
    else:
        place_order = local_search(place_times, iterations=iterations, seed=seed)
        proven = False
    order = [stop for place in place_order for stop in places[place]]
    return Solution(order, route_duration(times, order), proven)


def route_duration(times: Matrix, order: Sequence[int], *, return_to_start: bool = True) -> float:
    """Total driving time when visiting the stops in the given order."""
    total = sum(times[a][b] for a, b in zip(order, order[1:]))
    if return_to_start and order:
        total += times[order[-1]][order[0]]
    return total


def _group_same_place(times: Matrix) -> list[list[int]]:
    """Group the stops that are at the same place. The start is in the first group.

    Stops are at the same place if every driving time to and from them is equal.
    """
    columns = list(zip(*times))
    places: dict[object, list[int]] = {}
    for stop, row in enumerate(times):
        # A stop should be no time away from itself. If not, leave it alone.
        place = (tuple(row), columns[stop]) if row[stop] == 0 else stop
        places.setdefault(place, []).append(stop)
    return list(places.values())


def _validate(times: Matrix) -> None:
    if not times:
        raise ValueError("there are no stops to visit")
    for a, row in enumerate(times):
        if len(row) != len(times):
            raise ValueError("the travel time table must be square")
        for b, value in enumerate(row):
            if not (math.isfinite(value) and value >= 0):
                raise ValueError(f"invalid travel time from {a} to {b}: {value}")


# --------------------------------------------------------------------------
# Exact method
# --------------------------------------------------------------------------


def held_karp(times: Matrix) -> list[int]:
    """Return an optimal round trip using Held-Karp dynamic programming.

    ``best[visited, last]`` is the shortest time to leave the start, visit
    exactly the stops in ``visited`` and finish at ``last``. How we got to
    ``last`` does not matter for the rest of the trip, only which stops are
    done. That turns n! orders into about 2^n * n subproblems.

    ``visited`` is a bit mask: bit k is set when stop k + 1 has been visited.
    """
    n = len(times)
    if n <= 2:
        return list(range(n))

    stops = range(1, n)
    best: dict[tuple[int, int], float] = {}
    previous: dict[tuple[int, int], int] = {}
    for stop in stops:
        best[1 << (stop - 1), stop] = times[0][stop]

    everything = (1 << (n - 1)) - 1
    # Removing a stop always gives a smaller mask, so counting up guarantees
    # that the smaller subproblems are already solved.
    for visited in range(1, everything + 1):
        for last in stops:
            last_bit = 1 << (last - 1)
            before = visited ^ last_bit
            if not visited & last_bit or not before:
                continue
            best[visited, last], previous[visited, last] = min(
                (best[before, stop] + times[stop][last], stop)
                for stop in stops
                if before & (1 << (stop - 1))
            )

    last = min(stops, key=lambda stop: best[everything, stop] + times[stop][0])
    order = []
    visited = everything
    while True:
        order.append(last)
        if (visited, last) not in previous:
            break
        visited, last = visited ^ (1 << (last - 1)), previous[visited, last]
    return [0, *reversed(order)]


# --------------------------------------------------------------------------
# Heuristic method
# --------------------------------------------------------------------------


def nearest_neighbour(times: Matrix) -> list[int]:
    """Build a route by always driving to the closest stop not yet visited."""
    order = [0]
    remaining = set(range(1, len(times)))
    while remaining:
        here = times[order[-1]]
        closest = min(remaining, key=lambda stop: (here[stop], stop))
        order.append(closest)
        remaining.remove(closest)
    return order


def local_search(times: Matrix, *, iterations: int, seed: int = 0) -> list[int]:
    """Improve a simple route with iterated local search.

    Local search makes small changes until none of them helps. That can get
    stuck in a route that is good but not the best, so we then "kick" the route
    with a small random change and repair it. The result is kept if it is at
    least as good as before, and undone otherwise.

    The search starts from the given order if that beats the nearest-neighbour
    route, so the result is never slower than the order that was passed in.
    """
    if len(times) < 6:  # too short to kick, and trivial to solve exactly
        return held_karp(times)

    rng = random.Random(seed)
    start = min(
        nearest_neighbour(times),
        list(range(len(times))),
        key=lambda order: route_duration(times, order),
    )
    route = _Route(start, times)
    route.improve(range(len(times)))
    for _ in range(iterations):
        saved = route.save()
        route.improve(route.kick(rng))
        if route.duration > saved[-1] + route.tolerance:
            route.restore(saved)
    return route.path[:-1]


class _Route:
    """A round trip that can be improved step by step.

    ``path`` starts and ends with stop 0, so every stop has a neighbour on both
    sides and the start never moves.
    """

    def __init__(self, order: Sequence[int], times: Matrix) -> None:
        self.times = times
        self.n = len(order)
        self.nearby_after, self.nearby_before = _nearby_stops(times)
        # Smaller "improvements" than this are only floating point rounding.
        self.tolerance = 1e-12 * sum(max(row) for row in times)
        self._set_path([*order, order[0]])

    def _set_path(self, path: list[int]) -> None:
        self.path = path
        self.position = [0] * self.n
        for index in range(self.n):
            self.position[path[index]] = index
        # Running totals of the driving time along the path in each direction.
        # Subtracting two entries gives the time of any section immediately,
        # which makes it cheap to ask "what if this section was reversed?".
        times = self.times
        links = list(zip(path, path[1:]))
        self.forward = list(accumulate([times[a][b] for a, b in links], initial=0.0))
        self.backward = list(accumulate([times[b][a] for a, b in links], initial=0.0))
        self.duration = self.forward[-1]

    def save(self) -> tuple:
        return self.path, self.position, self.forward, self.backward, self.duration

    def restore(self, saved: tuple) -> None:
        self.path, self.position, self.forward, self.backward, self.duration = saved

    # -- Searching ---------------------------------------------------------

    def improve(self, stops: Iterable[int]) -> None:
        """Make improving moves around ``stops`` until no more are found.

        After a change, only the stops next to it are checked again. This can miss
        an occasional improvement, but it makes thousands of kicks affordable.
        """
        queue = list(stops)
        waiting = set(queue)
        while queue:
            stop = queue.pop()
            waiting.discard(stop)
            while True:
                reversal_change, section = self._best_reversal(stop)
                swap_change, cuts = self._best_swap(stop)
                if min(reversal_change, swap_change) >= -self.tolerance:
                    break
                if reversal_change < swap_change:
                    touched = self._reverse(*section)
                else:
                    touched = self._swap(*cuts)
                for other in touched:
                    if other not in waiting:
                        waiting.add(other)
                        queue.append(other)

    # Both searches use the same shortcut. A move replaces some links of the route
    # with new ones, so it usually only saves time if a new link is shorter than
    # an old one. The nearby stops are sorted by time, so as soon as one is too
    # far away the rest are skipped. This can miss a reversal that saves time
    # inside the section, where the streets are quicker the other way. The random
    # kicks make up for that.
    #
    # Stop 0 is at both ends of the path, but position[0] is 0. "or n" picks the
    # end instead, for when we need the link that arrives at stop 0.

    def _best_reversal(self, stop: int) -> tuple[float, tuple[int, int]]:
        """2-opt: find the best section to turn around, with ``stop`` at a cut."""
        path, position, times, n = self.path, self.position, self.times, self.n
        forward, backward = self.forward, self.backward

        here = position[stop]
        time_after = times[stop][path[here + 1]]
        time_before = times[path[(here or n) - 1]][stop]
        longest = max(time_before, time_after)

        sections = []
        for time, other in self.nearby_after[stop]:  # new link: stop -> other
            if time >= longest:
                break
            there = position[other]
            sections.append((here + 1, there))
            sections.append((here, (there or n) - 1))
        for time, other in self.nearby_before[stop]:  # new link: other -> stop
            if time >= longest:
                break
            there = position[other]
            sections.append((there, (here or n) - 1))
            sections.append((there + 1, here))

        best = 0.0
        best_section = (0, 0)
        for first, last in sections:
            if not 1 <= first < last:
                continue
            before, head, tail, after = path[first - 1], path[first], path[last], path[last + 1]
            change = (
                times[before][tail]
                + times[head][after]
                - times[before][head]
                - times[tail][after]
                + (backward[last] - backward[first])
                - (forward[last] - forward[first])
            )
            if change < best:
                best, best_section = change, (first, last)
        return best, best_section

    def _best_swap(self, stop: int) -> tuple[float, tuple[int, int, int]]:
        """Or-3opt: find the best two neighbouring sections to swap.

        This moves a section of any length to another place on the route without
        reversing it, which matters when streets are one-way. It replaces three
        links::

            stop -> a ... b -> c ... d -> e    becomes
            stop -> c ... d -> a ... b -> e
        """
        path, position, times, n = self.path, self.position, self.times, self.n
        nearby_after = self.nearby_after

        cut_1 = position[stop] + 1
        a = path[cut_1]
        time_1 = times[stop][a]

        best = 0.0
        best_cuts = (0, 0, 0)
        for time, c in nearby_after[stop]:
            saved_1 = time_1 - time
            if saved_1 <= 0:
                break
            cut_2 = position[c] or n
            if cut_2 == cut_1:
                continue
            b = path[cut_2 - 1]
            # Time saved so far: two old links removed, one new link added.
            saved_2 = saved_1 + times[b][c]
            for time_2, e in nearby_after[b]:
                if time_2 >= saved_2:
                    break
                cut_3 = position[e] or n
                # The route is a loop, so the cuts may wrap around the end.
                if not (cut_1 < cut_2 < cut_3 or cut_2 < cut_3 < cut_1 or cut_3 < cut_1 < cut_2):
                    continue
                d = path[cut_3 - 1]
                change = time_2 + times[d][a] - times[d][e] - saved_2
                if change < best:
                    best, best_cuts = change, (cut_1, cut_2, cut_3)
        return best, best_cuts

    # -- Changing the route ------------------------------------------------
    #
    # A cut at index i separates path[i - 1] from path[i]. Each method returns
    # the stops next to the cuts, because those got new neighbours.

    def _reverse(self, first: int, last: int) -> list[int]:
        path = self.path
        self._set_path(path[:first] + path[first : last + 1][::-1] + path[last + 1 :])
        return _stops_at(path, (first, last + 1))

    def _swap(self, *cuts: int) -> list[int]:
        a, b, c = sorted(cuts)
        path = self.path
        self._set_path(path[:a] + path[b:c] + path[a:b] + path[c:])
        return _stops_at(path, (a, b, c))

    def kick(self, rng: random.Random) -> list[int]:
        """Put three random neighbouring sections in the opposite order.

        This "double bridge" changes four links at once. The moves above cannot
        easily undo it, so the search does not just return to where it was.
        """
        window = min(KICK_WINDOW, self.n - 1)
        start = rng.randint(1, self.n - window)
        a, b, c, d = sorted(rng.sample(range(start, start + window + 1), 4))
        path = self.path
        self._set_path(path[:a] + path[c:d] + path[b:c] + path[a:b] + path[d:])
        return _stops_at(path, (a, b, c, d))


def _stops_at(path: list[int], cuts: Iterable[int]) -> list[int]:
    return [path[index] for cut in cuts for index in (cut - 1, cut)]


def _nearby_stops(times: Matrix) -> tuple[list, list]:
    """For each stop, list some stops that are quick to drive to, and to come from.

    Each entry is (time, other stop), quickest first.
    """
    n = len(times)
    # Take the nearest stops, then a few that are further and further away. When
    # stops are in tight groups, the nearest ones are all in the same group, and
    # the search also needs to see the links between groups.
    ranks = list(range(min(NEIGHBOURS, n - 1)))
    while (further := int(ranks[-1] * 1.4) + 1) < n - 1:
        ranks.append(further)

    after, before = [], []
    for stop, row in enumerate(times):
        others = [other for other in range(n) if other != stop]
        quickest_to = sorted((row[other], other) for other in others)
        quickest_from = sorted((times[other][stop], other) for other in others)
        after.append([quickest_to[rank] for rank in ranks])
        before.append([quickest_from[rank] for rank in ranks])
    return after, before
