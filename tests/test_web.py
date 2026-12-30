import io
import socket
import ssl
import threading
import urllib.error

import pytest

from route_optimizer import web
from route_optimizer.errors import RouteError
from route_optimizer.web import WebService


@pytest.fixture
def waits(monkeypatch):
    """Record how long the code wants to wait, without waiting."""
    waits = []
    monkeypatch.setattr(web.time, "sleep", waits.append)
    return waits


@pytest.fixture
def answers(monkeypatch):
    """Answers for the next requests: the reply, an HTTP status or an error."""
    answers = []

    def fake_urlopen(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "", None, io.BytesIO())
        return io.BytesIO(answer)

    monkeypatch.setattr(web.urllib.request, "urlopen", fake_urlopen)
    return answers


def get(url="http://example.com"):
    return WebService("the server", pause=0).get(url)


def test_waits_between_requests(answers, waits):
    answers += [b"1", b"2"]
    service = WebService("the server", pause=5)
    assert [service.get("http://example.com"), service.get("http://example.com")] == [1, 2]
    assert waits == [pytest.approx(5, abs=0.1)]


@pytest.mark.parametrize("problem", [ConnectionResetError("dropped"), 429, 503])
def test_tries_again_after_a_temporary_problem(answers, waits, problem):
    answers += [problem, problem, problem, b'{"code": "Ok"}']
    assert get() == {"code": "Ok"}
    assert waits == [1, 2, 4]


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        (ConnectionResetError("dropped"), "could not reach the server: dropped"),
        (503, "the server is busy .* Wait a minute"),
    ],
)
def test_gives_up_in_the_end(answers, waits, problem, message):
    answers += [problem] * web.ATTEMPTS
    with pytest.raises(RouteError, match=message):
        get()


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (404, "refused the request: HTTP 404"),
        (b"<html>", "not valid JSON"),
        (urllib.error.URLError(ssl.SSLCertVerificationError()), "Install Certificates.command"),
    ],
)
def test_does_not_repeat_requests_that_cannot_work(answers, waits, answer, message):
    answers.append(answer)
    with pytest.raises(RouteError, match=message):
        get()
    assert waits == []


@pytest.mark.parametrize(
    "reply",
    [
        b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n{",  # cut off half-way
        b"220 this is a mail server\r\n",
    ],
)
def test_broken_replies_are_explained(waits, reply):
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def answer():
            for _ in range(web.ATTEMPTS):
                connection, _ = listener.accept()
                with connection:
                    connection.recv(65536)
                    connection.sendall(reply)

        threading.Thread(target=answer, daemon=True).start()
        with pytest.raises(RouteError, match="could not reach the server"):
            get(f"http://127.0.0.1:{listener.getsockname()[1]}")
