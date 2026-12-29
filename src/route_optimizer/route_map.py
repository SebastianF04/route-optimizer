"""Draw a finished route on an interactive map in a single HTML page."""

from __future__ import annotations

import json
import webbrowser
from collections.abc import Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path

from route_optimizer.errors import RouteError
from route_optimizer.formatting import format_duration
from route_optimizer.stops import Point, Stop


def build_map(
    route: Sequence[Stop],
    arrivals: Sequence[float],
    paths: Sequence[Sequence[Point]],
    *,
    return_to_start: bool,
    summary: str,
) -> str:
    """Return the map as HTML.

    ``route`` is in driving order, and ends at the start again if
    ``return_to_start`` is set. ``arrivals`` holds the seconds of driving needed to
    reach each stop, and ``paths`` the line to draw between each stop and the next.
    """
    last = len(route) - 1
    stops = []
    for index, (stop, seconds) in enumerate(zip(route, arrivals)):
        is_return = return_to_start and index == last
        stops.append(
            {
                "label": "S" if index == 0 or is_return else str(index),
                "name": f"Back to {stop.name}" if is_return else stop.name,
                "lat": stop.lat,
                "lon": stop.lon,
                "time": "start" if index == 0 else format_duration(seconds),
                "is_return": is_return,
            }
        )
    data = {
        "total": f"{format_duration(arrivals[-1])} of driving",
        "summary": summary,
        "stops": stops,
        "legs": paths,
    }
    # "<" is escaped so that a stop name containing "</script>" stays text.
    data_json = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    template = resources.files("route_optimizer").joinpath("map_template.html")
    return template.read_text(encoding="utf-8").replace("__ROUTE_DATA__", data_json)


def save_map(path: str | Path, html: str) -> None:
    try:
        Path(path).write_text(html, encoding="utf-8")
    except OSError as error:
        raise RouteError(f"could not write {path}: {error}") from None


def show_map(html: str) -> None:
    """Open the map in the browser and keep it available until Ctrl-C is pressed.

    OpenStreetMap asks pages to send their web address. A file on disk has none,
    so the map is served from this computer instead. 127.0.0.1 means that no
    other computer can reach it.
    """

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass  # do not print a line for every request

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"The map is at {url} (press Ctrl-C to stop)", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
