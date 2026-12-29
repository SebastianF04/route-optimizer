"""Work out how long it takes to drive between stops.

``OsrmRouter`` uses real roads. It asks an OSRM server (Open Source Routing
Machine), which knows about one-way streets, turn restrictions and speed limits.
``StraightLineRouter`` is a rough estimate that needs no internet connection.
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence
from typing import Protocol

from route_optimizer.errors import RouteError
from route_optimizer.stops import Stop
from route_optimizer.web import get_json

Point = tuple[float, float]  # latitude, longitude

PUBLIC_OSRM_URL = "https://router.project-osrm.org"
SECONDS_BETWEEN_REQUESTS = 1.0  # the public server allows one request per second
STOPS_PER_REQUEST = 100  # and a table of at most 100 x 100
MAX_METRES_TO_ROAD = 2000


class Router(Protocol):
    def travel_times(self, stops: Sequence[Stop]) -> list[list[float]]:
        """Seconds to drive from each stop to each other stop."""

    def paths(self, route: Sequence[Stop]) -> list[list[Point]]:
        """The line to draw for each leg of the route."""


class StraightLineRouter:
    """Estimate driving time from the straight-line distance."""

    # Roads are not straight. In cities the drive is typically around 1.3 times
    # the straight-line distance.
    DETOUR = 1.3
    METRES_PER_SECOND = 30 / 3.6  # 30 km/h, a typical city average

    def travel_times(self, stops: Sequence[Stop]) -> list[list[float]]:
        points = [stop.point for stop in stops]
        scale = self.DETOUR / self.METRES_PER_SECOND
        return [[distance_metres(a, b) * scale for b in points] for a in points]

    def paths(self, route: Sequence[Stop]) -> list[list[Point]]:
        return [[a.point, b.point] for a, b in zip(route, route[1:])]


class OsrmRouter:
    """Get driving times and road shapes from an OSRM server."""

    def __init__(self, url: str = PUBLIC_OSRM_URL) -> None:
        if not url.startswith(("http://", "https://")):
            raise RouteError(f"the routing server must start with http:// or https://, not {url!r}")
        self.url = url.rstrip("/")
        self._pause = SECONDS_BETWEEN_REQUESTS if self.url == PUBLIC_OSRM_URL else 0.0
        self._last_request: float | None = None

    def travel_times(self, stops: Sequence[Stop]) -> list[list[float]]:
        """Build the table block by block, because the server limits its size."""
        n = len(stops)
        table = [[0.0] * n for _ in range(n)]
        blocks = [
            range(start, min(start + STOPS_PER_REQUEST, n))
            for start in range(0, n, STOPS_PER_REQUEST)
        ]
        for rows in blocks:
            for columns in blocks:
                for a, times in zip(rows, self._table(stops, rows, columns)):
                    for b, seconds in zip(columns, times):
                        if seconds is None:
                            raise RouteError(
                                f"there is no road from {stops[a].name} to {stops[b].name}"
                            )
                        if a != b:
                            table[a][b] = seconds
        return table

    def _table(self, stops: Sequence[Stop], rows: range, columns: range) -> list[list]:
        if rows == columns and len(rows) == 1:
            return [[0.0]]  # OSRM refuses requests with a single point
        if rows == columns:
            reply = self._get("table", [stops[i] for i in rows], "annotations=duration")
        else:
            sources = ";".join(str(i) for i in range(len(rows)))
            destinations = ";".join(str(len(rows) + i) for i in range(len(columns)))
            reply = self._get(
                "table",
                [stops[i] for i in [*rows, *columns]],
                f"annotations=duration&sources={sources}&destinations={destinations}",
            )
        for i, snapped in zip(rows, reply["sources"]):
            # OSRM moves each stop to the closest road it knows. A long way means
            # the coordinates are wrong or the server does not cover the area.
            if snapped.get("distance", 0) > MAX_METRES_TO_ROAD:
                raise RouteError(
                    f"{stops[i].name} is {snapped['distance'] / 1000:.0f} km from the nearest "
                    "known road. Check its location"
                )
        return reply["durations"]

    def paths(self, route: Sequence[Stop]) -> list[list[Point]]:
        paths = []
        step = STOPS_PER_REQUEST - 1  # each request starts where the last one ended
        for start in range(0, len(route) - 1, step):
            # continue_straight=false allows turning around at a stop, which is
            # also what the travel time table assumes.
            reply = self._get(
                "route",
                route[start : start + STOPS_PER_REQUEST],
                "steps=true&overview=false&geometries=geojson&continue_straight=false",
            )
            for leg in reply["routes"][0]["legs"]:
                paths.append(
                    [
                        (lat, lon)
                        for part in leg["steps"]
                        for lon, lat in part["geometry"]["coordinates"]
                    ]
                )
        return paths

    def _get(self, service: str, stops: Sequence[Stop], options: str) -> dict:
        if self._last_request is not None:
            time.sleep(max(0.0, self._last_request + self._pause - time.monotonic()))
        self._last_request = time.monotonic()
        # OSRM wants longitude first.
        points = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in (stop.point for stop in stops))
        reply = get_json(
            f"{self.url}/{service}/v1/driving/{points}?{options}", "the routing server"
        )
        if reply.get("code") != "Ok":
            raise RouteError(f"the routing server replied: {reply.get('message', reply)}")
        return reply


def distance_metres(a: Point, b: Point) -> float:
    """Distance over the Earth's surface (haversine formula)."""
    lat_a, lon_a, lat_b, lon_b = map(math.radians, (*a, *b))
    h = (
        math.sin((lat_b - lat_a) / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin((lon_b - lon_a) / 2) ** 2
    )
    return 2 * 6_371_000 * math.asin(math.sqrt(h))
