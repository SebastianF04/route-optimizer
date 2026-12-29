"""Read delivery stops from a file and write the finished route back out."""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from route_optimizer.errors import RouteError

COLUMN_NAMES = {
    "name": "name",
    "address": "address",
    "lat": "lat",
    "latitude": "lat",
    "lon": "lon",
    "lng": "lon",
    "long": "lon",
    "longitude": "lon",
    "city": "city",
    "state": "state",
    "zip": "zip",
    "zip code": "zip",
    "postcode": "zip",
    "postal code": "zip",
}


@dataclass(frozen=True)
class Stop:
    """A place to visit. ``lat`` and ``lon`` are None until the address is looked up."""

    name: str
    address: str = ""
    lat: float | None = None
    lon: float | None = None

    @property
    def has_location(self) -> bool:
        return self.lat is not None and self.lon is not None

    @property
    def point(self) -> tuple[float, float]:
        if self.lat is None or self.lon is None:
            raise ValueError(f"{self.name} has no location yet")
        return self.lat, self.lon


def read_stops(path: str | Path) -> list[Stop]:
    """Read stops from a file. The first one is where the route starts.

    A ``.txt`` file has one address per line. Anything else is read as a CSV file
    with a header row. Each CSV row needs an ``address``, or ``lat`` and ``lon``.
    ``city``, ``state`` and ``zip`` are added to the address if they are separate
    columns. A ``name`` is optional.
    """
    path = Path(path)
    try:
        # utf-8-sig also accepts the invisible marker Excel puts at the start.
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise RouteError(f"{path} does not exist") from None
    except UnicodeDecodeError:
        raise RouteError(
            f"{path} is not a plain text file. In Excel, save it as 'CSV UTF-8 (Comma delimited)'"
        ) from None
    except OSError as error:
        raise RouteError(f"could not read {path}: {error}") from None

    if path.suffix.lower() == ".txt":
        stops = [Stop(name=line.strip(), address=line.strip()) for line in text.splitlines()]
        stops = [stop for stop in stops if stop.address]
    else:
        try:
            stops = _parse_csv(text, path)
        except csv.Error as error:
            raise RouteError(f"{path}: check the quotes in this file ({error})") from None
    if len(stops) < 2:
        raise RouteError(f"{path} needs a starting point and at least one stop")
    return stops


def _parse_csv(text: str, path: Path) -> list[Stop]:
    # strict=True reports a missing closing quote. Without it, the stops after
    # the quote would silently become part of the quoted text.
    reader = csv.DictReader(io.StringIO(text), strict=True, skipinitialspace=True)
    columns = {
        heading: COLUMN_NAMES[heading.strip().lower()]
        for heading in reader.fieldnames or []
        if heading and heading.strip().lower() in COLUMN_NAMES
    }
    found = set(columns.values())
    if "address" not in found and not {"lat", "lon"} <= found:
        raise RouteError(
            f"{path} needs an 'address' column, or 'lat' and 'lon' columns, separated by commas"
        )

    stops = []
    for row in reader:
        where = f"{path}, line {reader.line_num}"
        if None in row:
            raise RouteError(
                f"{where}: more values than columns. "
                'Put quotes around text that contains a comma, like "12 Main St, Portland"'
            )
        # split() and join() also turn line breaks inside a cell into spaces.
        cells = {heading: " ".join((value or "").split()) for heading, value in row.items()}
        if any(cells.values()):  # skip blank rows
            values = {column: cells[heading] for heading, column in columns.items()}
            stops.append(_parse_row(values, where))
    return stops


def _parse_row(values: dict[str, str], where: str) -> Stop:
    address = values.get("address", "")
    lat, lon = values.get("lat", ""), values.get("lon", "")
    if bool(lat) != bool(lon):
        raise RouteError(f"{where}: give both 'lat' and 'lon', or neither")
    if not lat:
        if not address:
            raise RouteError(f"{where}: needs an address, or 'lat' and 'lon'")
        address = ", ".join(
            part for part in (address, *map(values.get, ("city", "state", "zip"))) if part
        )
        return Stop(values.get("name") or address, address)
    try:
        point = float(lat), float(lon)
    except ValueError:
        raise RouteError(f"{where}: 'lat' and 'lon' must be numbers") from None
    if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
        raise RouteError(f"{where}: ({lat}, {lon}) is not on Earth. Are 'lat' and 'lon' swapped?")
    return Stop(values.get("name") or address or f"{lat}, {lon}", address, *point)


def write_route(path: str | Path, route: Sequence[Stop], minutes: Sequence[float]) -> None:
    """Write stops in driving order. ``minutes`` is the driving time to reach each one."""
    try:
        with open(path, "w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["order", "name", "address", "lat", "lon", "minutes_from_start"])
            for index, (stop, minute) in enumerate(zip(route, minutes)):
                writer.writerow(
                    [index, stop.name, stop.address, stop.lat, stop.lon, f"{minute:.1f}"]
                )
    except OSError as error:
        raise RouteError(f"could not write {path}: {error}") from None
