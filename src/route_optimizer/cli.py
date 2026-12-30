"""The ``route-optimizer`` command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from itertools import accumulate

from route_optimizer.errors import RouteError
from route_optimizer.formatting import format_duration
from route_optimizer.geocode import locate
from route_optimizer.route_map import build_map, save_map, show_map
from route_optimizer.solver import route_duration, solve
from route_optimizer.stops import Stop, read_stops, write_route
from route_optimizer.travel import PUBLIC_OSRM_URL, OsrmRouter, Router, StraightLineRouter

OFFLINE_NOTE = "Times are rough estimates from straight-line distances"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="route-optimizer",
        description="Find the fastest order to drive a list of delivery stops.",
    )
    parser.add_argument(
        "stops",
        help="CSV file with an 'address' column or 'lat' and 'lon' columns, or a .txt file with "
        "one address per line. The first stop is where you start.",
    )
    parser.add_argument(
        "--one-way", action="store_true", help="finish at the last stop instead of driving back"
    )
    parser.add_argument("--open", action="store_true", help="show the route on a map")
    parser.add_argument("--map", metavar="FILE", help="save the map as a web page")
    parser.add_argument("--csv", metavar="FILE", help="write the ordered stops as a CSV file")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="estimate times from straight-line distances instead of using real roads",
    )
    parser.add_argument(
        "--osrm-url", default=PUBLIC_OSRM_URL, help="routing server (default: %(default)s)"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    # Some Windows terminals cannot show every letter. Print "?" instead of failing.
    sys.stdout.reconfigure(errors="replace")
    try:
        run(args)
    except RouteError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


def run(args: argparse.Namespace) -> None:
    return_to_start = not args.one_way
    router: Router = StraightLineRouter() if args.offline else OsrmRouter(args.osrm_url)

    stops = read_stops(args.stops)
    if args.offline and not all(stop.has_location for stop in stops):
        raise RouteError("--offline needs 'lat' and 'lon' for every stop")
    stops = locate(stops, report=print)

    times = router.travel_times(stops)
    solution = solve(times, return_to_start=return_to_start)
    before = route_duration(times, range(len(stops)), return_to_start=return_to_start)
    saving = describe_saving(before, solution.duration)

    order = solution.order + ([0] if return_to_start else [])
    route = [stops[index] for index in order]
    leg_times = [times[a][b] for a, b in zip(order, order[1:])]
    arrivals = list(accumulate(leg_times, initial=0.0))

    print_route(route, leg_times, arrivals)
    print()
    print(f"Order in the file:  {format_duration(before)}")
    print(f"Optimized order:    {format_duration(solution.duration)}")
    if saving:
        print(f"Saves:              {saving}")
    if solution.is_proven_optimal:
        print("This is the fastest possible order that visits each address once.")
    if args.offline:
        print(f"{OFFLINE_NOTE}.")

    if args.csv:
        write_route(args.csv, route, arrivals)
        print(f"Wrote {args.csv}")
    if args.map or args.open:
        summary = describe_map(len(stops) - 1, saving, offline=args.offline)
        html = build_map(
            route, arrivals, router.paths(route), return_to_start=return_to_start, summary=summary
        )
        if args.map:
            save_map(args.map, html)
            print(f"Wrote {args.map}")
        if args.open:
            show_map(html)


def print_route(
    route: Sequence[Stop], leg_times: Sequence[float], arrivals: Sequence[float]
) -> None:
    width = min(max(len(stop.name) for stop in route), 50)
    print(f"{'':>3}  {'Stop':<{width}}  {'Drive':>10}  {'Total':>10}")
    for index, (stop, leg, total) in enumerate(zip(route, [None, *leg_times], arrivals)):
        name = stop.name if len(stop.name) <= width else stop.name[: width - 3] + "..."
        drive = "" if leg is None else format_duration(leg)
        print(f"{index:>3}  {name:<{width}}  {drive:>10}  {format_duration(total):>10}")


def describe_saving(before: float, after: float) -> str:
    """Like "48 min (43%)", or empty if the difference is under half a minute."""
    saved = before - after
    if saved < 30:
        return ""
    return f"{format_duration(saved)} ({saved / before:.0%})"


def describe_map(stop_count: int, saving: str, *, offline: bool) -> str:
    """The text above the map, like "24 stops, saves 18 min (20%) compared with ..."."""
    text = f"{stop_count} stop{'' if stop_count == 1 else 's'}"
    if saving:
        text += f", saves {saving} compared with the order in your list"
    if offline:
        text += f". {OFFLINE_NOTE}"
    return text
