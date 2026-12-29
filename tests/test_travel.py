import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from route_optimizer import travel, web
from route_optimizer.errors import RouteError
from route_optimizer.stops import Stop
from route_optimizer.travel import OsrmRouter, StraightLineRouter, distance_metres


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(web, "SECONDS_BEFORE_RETRY", 0)


def make_stops(count):
    return [Stop(f"stop {k}", "", 10 + k / 1000, 20 + k / 500) for k in range(count)]


def expected_time(a, b):
    """The time the fake server reports. Different in each direction on purpose."""
    return round(abs(a[0] - b[0]) * 1000 + max(0, a[1] - b[1]) * 700, 1)


class FakeOsrm(BaseHTTPRequestHandler):
    """Answers like OSRM does, including its limit on the table size."""

    def do_GET(self):
        if self.server.busy_status:
            self.send_error(self.server.busy_status)
            return
        url = urlsplit(self.path)
        _, service, _, _, coordinates = url.path.split("/")
        options = {key: values[0] for key, values in parse_qs(url.query).items()}
        points = [
            tuple(reversed([float(x) for x in pair.split(",")])) for pair in coordinates.split(";")
        ]
        status, reply = getattr(self, service)(points, options)
        body = json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def table(self, points, options):
        if len(points) < 2:
            message = "Number of coordinates needs to be at least two."
            return 400, {"code": "InvalidOptions", "message": message}

        def pick(key):
            return (
                [int(i) for i in options[key].split(";")] if key in options else range(len(points))
            )

        sources, destinations = pick("sources"), pick("destinations")
        if len(sources) * len(destinations) > 100 * 100:
            return 400, {"code": "TooBig", "message": "Too many table coordinates"}
        durations = [[expected_time(points[a], points[b]) for b in destinations] for a in sources]
        if self.server.unreachable:
            durations[0][1] = None
        snapped = [{"distance": self.server.metres_to_road} for _ in sources]
        return 200, {"code": "Ok", "durations": durations, "sources": snapped}

    def route(self, points, options):
        legs = [
            {"steps": [{"geometry": {"coordinates": [[a[1], a[0]], [b[1], b[0]]]}}]}
            for a, b in zip(points, points[1:])
        ]
        return 200, {"code": "Ok", "routes": [{"legs": legs}]}

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOsrm)
    server.busy_status = None
    server.unreachable = False
    server.metres_to_road = 5
    server.url = f"http://127.0.0.1:{server.server_port}/"
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("count", [2, 100, 101, 230])
def test_table_is_complete_when_split_into_blocks(server, count):
    stops = make_stops(count)
    table = OsrmRouter(server.url).travel_times(stops)
    assert table == [
        [pytest.approx(expected_time(a.point, b.point), abs=0.11) for b in stops] for a in stops
    ]


@pytest.mark.parametrize("count", [2, 100, 101, 230])
def test_there_is_one_path_per_leg(server, count):
    route = make_stops(count)
    paths = OsrmRouter(server.url).paths(route)
    assert [(path[0], path[-1]) for path in paths] == [
        (pytest.approx(a.point), pytest.approx(b.point)) for a, b in zip(route, route[1:])
    ]


def test_no_road_between_stops(server):
    server.unreachable = True
    with pytest.raises(RouteError, match="no road from stop 0 to stop 1"):
        OsrmRouter(server.url).travel_times(make_stops(3))


def test_stop_far_from_any_road(server):
    server.metres_to_road = 40_000
    with pytest.raises(RouteError, match="stop 0 is 40 km from the nearest known road"):
        OsrmRouter(server.url).travel_times(make_stops(3))


def test_explanation_from_the_server_is_shown(server, monkeypatch):
    monkeypatch.setattr(travel, "STOPS_PER_REQUEST", 150)
    with pytest.raises(RouteError, match="Too many table coordinates"):
        OsrmRouter(server.url).travel_times(make_stops(150))


@pytest.mark.parametrize("status", [429, 503])
def test_busy_server(server, status):
    server.busy_status = status
    with pytest.raises(RouteError, match="busy .* Wait a minute"):
        OsrmRouter(server.url).travel_times(make_stops(2))


def test_no_connection():
    with pytest.raises(RouteError, match="could not reach the routing server"):
        OsrmRouter("http://127.0.0.1:9").travel_times(make_stops(2))


@pytest.mark.parametrize("url", ["router.example.com", ""])
def test_routing_server_needs_a_full_url(url):
    with pytest.raises(RouteError, match="must start with http"):
        OsrmRouter(url)


@pytest.mark.parametrize(
    "reply",
    [
        b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n{",  # cut off half-way
        b"220 this is a mail server\r\n",
    ],
)
def test_broken_replies_are_explained(reply):
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def answer():
            for _ in range(web.ATTEMPTS):
                connection, _ = listener.accept()
                with connection:
                    connection.recv(65536)
                    connection.sendall(reply)

        threading.Thread(target=answer, daemon=True).start()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        with pytest.raises(RouteError, match="could not reach the routing server"):
            OsrmRouter(url).travel_times(make_stops(2))


def test_dropped_connections_are_tried_again(server, monkeypatch):
    real_urlopen = web.urllib.request.urlopen
    calls = []

    def unreliable_urlopen(*args, **options):
        calls.append(args)
        if len(calls) < web.ATTEMPTS:
            raise ConnectionResetError("dropped")
        return real_urlopen(*args, **options)

    monkeypatch.setattr(web.urllib.request, "urlopen", unreliable_urlopen)
    assert len(OsrmRouter(server.url).travel_times(make_stops(2))) == 2
    assert len(calls) == web.ATTEMPTS


def test_waits_longer_before_each_new_attempt(server, monkeypatch):
    server.busy_status = 503
    waits = []
    monkeypatch.setattr(web, "SECONDS_BEFORE_RETRY", 1)
    monkeypatch.setattr(web.time, "sleep", waits.append)
    with pytest.raises(RouteError, match="busy"):
        OsrmRouter(server.url).travel_times(make_stops(2))
    assert waits == [1, 2, 4]


def test_public_server_gets_one_request_per_second(monkeypatch):
    pauses = []
    monkeypatch.setattr(travel.time, "sleep", pauses.append)
    monkeypatch.setattr(
        travel, "get_json", lambda url, service: {"code": "Ok", "routes": [{"legs": []}]}
    )
    router = OsrmRouter()
    router.paths(make_stops(150))
    assert pauses == [pytest.approx(1.0, abs=0.1)]


def test_straight_line_distance():
    london, paris = (51.5074, -0.1278), (48.8566, 2.3522)
    assert distance_metres(london, paris) == pytest.approx(343_500, rel=0.01)


def test_straight_line_estimate():
    stops = [Stop("a", "", 0, 0), Stop("b", "", 0, 0.01)]
    table = StraightLineRouter().travel_times(stops)
    # 1.11 km in a straight line, 1.45 km by road, at 30 km/h
    assert table == [[0, pytest.approx(173, abs=1)], [pytest.approx(173, abs=1), 0]]
