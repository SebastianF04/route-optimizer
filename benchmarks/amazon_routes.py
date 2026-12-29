"""Compare the optimizer with the order real Amazon drivers used.

Downloads 13 routes (4.5 MB) from the 2021 Amazon Last Mile Routing Research
Challenge. Each has 104 to 192 delivery stops, the driving time between every
pair of stops, and the order the driver actually followed.

    python benchmarks/amazon_routes.py

If ``elkai`` is installed (``pip install elkai``), the routes are also compared
with LKH, one of the strongest TSP solvers available.

Data: (c) Amazon.com, CC BY-NC 4.0, https://registry.opendata.aws/amazon-last-mile-challenges/
"""

from __future__ import annotations

import json
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from route_optimizer import route_duration, solve
from route_optimizer.solver import Matrix, nearest_neighbour

SOURCE = (
    "https://amazon-last-mile-challenges.s3.us-west-2.amazonaws.com/"
    "almrrc2021/almrrc2021-data-training/"
)
FILES = {
    "routes": "model_apply_inputs/new_route_data.json",
    "times": "model_apply_inputs/new_travel_times.json",
    "driven": "model_score_inputs/new_actual_sequences.json",
}
DATA = Path(__file__).parent / "data"


def load(key: str) -> dict:
    path = DATA / Path(FILES[key]).name
    if not path.exists():
        DATA.mkdir(exist_ok=True)
        print(f"Downloading {path.name}")
        with urllib.request.urlopen(SOURCE + FILES[key], timeout=60) as response:
            content = response.read()
        path.write_bytes(content)
    return json.loads(path.read_text(encoding="utf-8"))


def load_routes() -> list[tuple[Matrix, list[int]]]:
    """Return (travel times, order driven) for each route."""
    details, times, driven = load("routes"), load("times"), load("driven")
    routes = []
    for route_id, detail in details.items():
        # Stops are kept in the order of the data set, which is unrelated to the
        # order they were driven in, so the optimizer gets no hint.
        station = next(s for s, info in detail["stops"].items() if info["type"] == "Station")
        stops = [station, *(s for s in detail["stops"] if s != station)]
        table = [[times[route_id][a][b] for b in stops] for a in stops]
        rank = driven[route_id]["actual"]
        order = sorted(range(len(stops)), key=lambda i: rank[stops[i]])
        routes.append((table, order))
    return routes


def measure(route: tuple[Matrix, list[int]]) -> dict[str, float]:
    times, driven = route
    started = time.process_time()  # not affected by the other routes running
    solution = solve(times)
    seconds = time.process_time() - started
    result = {
        "stops": len(times) - 1,
        "driver": route_duration(times, driven) / 60,
        "nearest": route_duration(times, nearest_neighbour(times)) / 60,
        "optimizer": solution.duration / 60,
        "seconds": seconds,
    }
    try:
        import elkai
    except ImportError:
        return result
    tenths = [[round(value * 10) for value in row] for row in times]  # LKH needs integers
    order = elkai.DistanceMatrix(tenths).solve_tsp(runs=20)[:-1]
    return result | {"lkh": route_duration(times, order) / 60}


def main() -> None:
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(measure, load_routes()))

    has_lkh = "lkh" in results[0]
    print("Driving time in minutes, including the drive to and from the station\n")
    print("stops  driver  nearest  optimizer  saved" + ("    LKH    gap" if has_lkh else ""))
    total = {key: sum(result[key] for result in results) for key in results[0]}
    for row in [*results, total]:
        line = (
            f"{row['stops']:5}  {row['driver']:6.0f}  {row['nearest']:7.0f}  "
            f"{row['optimizer']:9.0f}  {1 - row['optimizer'] / row['driver']:5.1%}"
        )
        if has_lkh:
            line += f"  {row['lkh']:5.0f}  {row['optimizer'] / row['lkh'] - 1:5.2%}"
        print(line + ("  <- total" if row is total else ""))
    print(f"\n{total['seconds'] / len(results):.1f} s per route on average")


if __name__ == "__main__":
    main()
