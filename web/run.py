"""Run the route-optimizer program inside a web page. Loaded by worker.js.

A web page cannot open network connections from Python, so requests go through the
browser instead. Everything else is the same program as on the command line.
"""

import contextlib
import io
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from js import XMLHttpRequest
from pyodide.ffi import JsException

from route_optimizer import geocode
from route_optimizer.cli import build_parser, run
from route_optimizer.errors import RouteError
from route_optimizer.stops import read_stops

saved_replies: dict[str, object] = {}
report: Callable[[str], None] = print


def load_example(text: str) -> None:
    """Use the saved addresses and map server replies from example.json."""
    example = json.loads(text)
    saved_replies.update(example["replies"])
    cache_file = geocode.default_cache_file()
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(example["addresses"]), encoding="utf-8")


def optimize(addresses: str, one_way: bool) -> str:
    """Return JSON with either the finished ``map`` and the ``places`` found, or an ``error``."""
    Path("stops.txt").write_text(addresses, encoding="utf-8")
    options = ["stops.txt", "--map", "map.html"]
    if one_way:
        options.append("--one-way")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run(build_parser().parse_args(options))
    except RouteError as error:
        # Coordinates can only be given in a CSV file, which the page does not take.
        message = str(error).replace(", or add 'lat' and 'lon'", "")
        return json.dumps({"error": message[0].upper() + message[1:]})
    found = json.loads(geocode.default_cache_file().read_text(encoding="utf-8"))
    listed = dict.fromkeys(stop.address for stop in read_stops("stops.txt"))
    places = [{"address": address, **found[address]} for address in listed]
    return json.dumps({"map": Path("map.html").read_text(encoding="utf-8"), "places": places})


def urlopen(request: urllib.request.Request, timeout: float) -> io.BytesIO:
    """Stand-in for urllib.request.urlopen that sends the request with the browser."""
    url = request.full_url
    describe(url)
    if url in saved_replies:
        body = json.dumps(saved_replies[url])
    else:
        browser_request = XMLHttpRequest.new()
        browser_request.open("GET", url, False)  # False: wait for the reply
        browser_request.timeout = timeout * 1000
        try:
            browser_request.send()
        except JsException:
            raise urllib.error.URLError("no reply") from None
        body = browser_request.responseText
        if browser_request.status >= 400:
            reply = io.BytesIO(body.encode())
            raise urllib.error.HTTPError(url, browser_request.status, "", None, reply)
    if "/table/" in url:
        report("Finding the fastest order…")
    return io.BytesIO(body.encode())


def describe(url: str) -> None:
    if url.startswith(geocode.NOMINATIM_URL):
        address = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["q"][0]
        report(f"Looking up {address}…")
    elif "/table/" in url:
        report("Getting the driving times between all stops…")
    else:
        report("Drawing the route…")


urllib.request.urlopen = urlopen
