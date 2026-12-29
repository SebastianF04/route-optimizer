import math
import random
from itertools import combinations, permutations

import pytest

from route_optimizer.solver import (
    MAX_EXACT_LOCATIONS,
    _Route,
    held_karp,
    local_search,
    nearest_neighbour,
    route_duration,
    solve,
)


def random_times(n, seed):
    """Random times where A -> B and B -> A differ, like one-way streets."""
    rng = random.Random(seed)
    return [[0 if a == b else rng.randint(1, 100) for b in range(n)] for a in range(n)]


def city_times(n, seed):
    """Distances between random points, each made up to 30% slower in one direction."""
    rng = random.Random(seed)
    points = [(rng.random(), rng.random()) for _ in range(n)]
    return [
        [0.0 if a == b else math.dist(a, b) * rng.uniform(1, 1.3) for b in points] for a in points
    ]


def brute_force(times, return_to_start=True):
    """The best duration, found by trying every possible order."""
    return min(
        route_duration(times, [0, *rest], return_to_start=return_to_start)
        for rest in permutations(range(1, len(times)))
    )


@pytest.mark.parametrize("return_to_start", [True, False])
@pytest.mark.parametrize("n", range(1, 9))
def test_short_routes_match_brute_force(n, return_to_start):
    for seed in range(5):
        times = random_times(n, seed)
        solution = solve(times, return_to_start=return_to_start)
        assert sorted(solution.order) == list(range(n))
        assert solution.order[0] == 0
        assert solution.is_proven_optimal
        assert solution.duration == brute_force(times, return_to_start)
        assert solution.duration == route_duration(
            times, solution.order, return_to_start=return_to_start
        )


@pytest.mark.parametrize("make_times", [random_times, city_times])
def test_local_search_finds_the_optimum_on_routes_we_can_check(make_times):
    for seed in range(10):
        times = make_times(11, seed)
        best = route_duration(times, held_karp(times))
        found = route_duration(times, local_search(times, iterations=300, seed=seed))
        assert found == pytest.approx(best)


def test_long_route_around_a_circle():
    # The best way to visit points on a circle is to drive around it.
    n = 60
    points = [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]
    random.Random(1).shuffle(points)
    times = [[math.dist(a, b) for b in points] for a in points]
    solution = solve(times, iterations=300)
    assert sorted(solution.order) == list(range(n))
    assert not solution.is_proven_optimal
    assert solution.duration == pytest.approx(n * 2 * math.sin(math.pi / n))


@pytest.mark.parametrize("return_to_start", [True, False])
def test_long_routes_are_valid_and_never_slower_than_the_original_order(return_to_start):
    for seed in range(3):
        times = city_times(40, seed)
        # An order that is already very good, to make it hard to beat.
        good = solve(times, return_to_start=return_to_start, iterations=300).order
        times = [[times[a][b] for b in good] for a in good]
        original = route_duration(times, range(40), return_to_start=return_to_start)
        solution = solve(times, return_to_start=return_to_start, iterations=0)
        assert sorted(solution.order) == list(range(40))
        assert solution.order[0] == 0
        assert solution.duration <= original + 1e-6


def test_same_input_gives_same_route():
    times = city_times(30, seed=4)
    assert solve(times, iterations=100) == solve(times, iterations=100)


def test_predicted_savings_match_the_real_ones():
    """Moves are judged without measuring the new route, so check that against measuring it."""
    times = city_times(25, seed=2)
    route = _Route(nearest_neighbour(times), times)
    checked = 0
    rng = random.Random(3)
    for _ in range(50):
        for stop in range(25):
            for find, apply in (
                (route._best_reversal, route._reverse),
                (route._best_swap, route._swap),
            ):
                before = route_duration(times, route.path[:-1])
                change, cuts = find(stop)
                if change < 0:
                    apply(*cuts)
                    checked += 1
                    after = route_duration(times, route.path[:-1])
                    assert after - before == pytest.approx(change)
                    assert after == pytest.approx(route.duration)
        route.kick(rng)
    assert checked > 100


def test_search_considers_every_possible_move():
    """On short routes every stop is nearby, so the best move must always be found."""
    for seed in range(300):
        rng = random.Random(seed)
        n = rng.randint(6, 10)
        times = city_times(n, seed)
        order = [0, *rng.sample(range(1, n), n - 1)]
        route = _Route(order, times)
        now = route.duration

        def change(new_order):
            return route_duration(times, new_order) - now  # noqa: B023

        reversals = [
            change(order[:a] + order[a:b][::-1] + order[b:])
            for a, b in combinations(range(1, n + 1), 2)
        ]
        swaps = [
            change(order[:a] + order[b:c] + order[a:b] + order[c:])
            for a, b, c in combinations(range(1, n + 1), 3)
        ]
        best_reversal = min(route._best_reversal(stop)[0] for stop in range(n))
        best_swap = min(route._best_swap(stop)[0] for stop in range(n))
        assert best_reversal == pytest.approx(min(0, *reversals))
        assert best_swap == pytest.approx(min(0, *swaps))


def test_many_packages_for_a_few_buildings():
    buildings = city_times(9, seed=5)
    rng = random.Random(5)
    where = [0] + [rng.randrange(1, 9) for _ in range(150)]
    times = [[buildings[a][b] for b in where] for a in where]
    solution = solve(times)
    assert sorted(solution.order) == list(range(151))
    assert solution.order[0] == 0
    assert solution.is_proven_optimal
    assert solution.duration == pytest.approx(brute_force(buildings))


@pytest.mark.parametrize("return_to_start", [True, False])
def test_package_for_the_starting_address(return_to_start):
    # 16 places, plus a second stop at the start. That is still short enough to solve exactly.
    places = city_times(MAX_EXACT_LOCATIONS, seed=6)
    where = [*range(MAX_EXACT_LOCATIONS), 0]
    times = [[places[a][b] for b in where] for a in where]
    solution = solve(times, return_to_start=return_to_start)
    assert solution.order[0] == 0
    assert solution.is_proven_optimal
    assert solution.duration == pytest.approx(
        solve(places, return_to_start=return_to_start).duration
    )


def test_stops_at_the_same_place():
    times = [[0] * 20 for _ in range(20)]
    solution = solve(times)
    assert solution.duration == 0
    assert solution.order == list(range(20))


def test_huge_times_do_not_cause_an_endless_loop():
    # Rounding errors grow with the size of the numbers.
    for seed in range(5):
        rng = random.Random(seed)
        times = [[0 if a == b else 1e10 for b in range(40)] for a in range(40)]
        points = [(rng.randrange(5), rng.randrange(5)) for _ in range(40)]
        for a in range(1, 40):
            for b in range(1, 40):
                (xa, ya), (xb, yb) = points[a], points[b]
                times[a][b] = 1.1 * max(0, xb - xa) + 0.7 * max(0, xa - xb) + 1.3 * abs(yb - ya)
        assert sorted(solve(times, iterations=50).order) == list(range(40))


def test_method_changes_at_the_size_limit():
    assert solve(city_times(MAX_EXACT_LOCATIONS, 0)).is_proven_optimal
    assert not solve(city_times(MAX_EXACT_LOCATIONS + 1, 0), iterations=10).is_proven_optimal


@pytest.mark.parametrize(
    "times",
    [
        [],
        [[0, 1], [1]],
        [[0, -1], [1, 0]],
        [[0, math.nan], [1, 0]],
        [[0, math.inf], [1, 0]],
    ],
)
def test_bad_tables_are_rejected(times):
    with pytest.raises(ValueError):
        solve(times)
