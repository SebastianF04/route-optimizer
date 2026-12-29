"""Turn street addresses into map coordinates with Nominatim (OpenStreetMap).

The public server allows one request per second and asks for results to be kept,
so every answer is saved in a small file in the user's cache folder.
https://operations.osmfoundation.org/policies/nominatim/
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from route_optimizer.errors import RouteError
from route_optimizer.stops import Stop
from route_optimizer.web import get_json

NOMINATIM_URL = "https://nominatim.openstreetmap.org"
SECONDS_BETWEEN_REQUESTS = 1.0
BUILDING_RANK = 30


def default_cache_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "route-optimizer" / "addresses.json"


def locate(
    stops: Sequence[Stop],
    *,
    cache_file: Path | None = None,
    report: Callable[[str], None] = lambda message: None,
) -> list[Stop]:
    """Return the stops with coordinates filled in where they were missing.

    ``report`` receives a line for each new address with the place that was
    matched, so that a wrong match can be spotted.
    """
    cache_file = cache_file or default_cache_file()
    cache = _load(cache_file)
    located = []
    not_found = []
    last_reply = None
    for stop in stops:
        if not stop.has_location:
            if stop.address not in cache:
                if last_reply is not None:
                    wait = last_reply + SECONDS_BETWEEN_REQUESTS - time.monotonic()
                    time.sleep(max(0.0, wait))
                match = _search(stop.address)
                last_reply = time.monotonic()
                if match is None:
                    not_found.append(stop.address)
                    continue
                cache[stop.address] = match
                _save(cache_file, cache)  # keep what we have if a later one fails
                report(f"{stop.address}  ->  {match['match']}")
            found = cache[stop.address]
            if not found["exact"]:
                report(f"Only found the street or area of {stop.address}. Check it on the map")
            stop = replace(stop, lat=found["lat"], lon=found["lon"])
        located.append(stop)
    if not_found:
        raise RouteError(
            "these addresses were not found. Check the spelling, or add 'lat' and 'lon':\n  "
            + "\n  ".join(not_found)
        )
    return located


def _search(address: str) -> dict | None:
    query = urllib.parse.urlencode({"q": address, "format": "jsonv2", "limit": 1})
    results = get_json(f"{NOMINATIM_URL}/search?{query}", "the address search")
    if not results:
        return None
    best = results[0]
    return {
        "lat": float(best["lat"]),
        "lon": float(best["lon"]),
        "match": best["display_name"],
        # Lower ranks are streets, neighbourhoods and cities instead of one building.
        "exact": best["place_rank"] >= BUILDING_RANK,
    }


def _load(cache_file: Path) -> dict[str, dict]:
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}  # no cache yet, or it is damaged: look everything up again
    # The first version did not save whether the match was exact.
    return {address: match for address, match in cache.items() if "exact" in match}


def _save(cache_file: Path, cache: dict[str, dict]) -> None:
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    except OSError:
        pass  # the cache only saves time, so carry on without it
