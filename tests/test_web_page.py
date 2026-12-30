"""Tests for the web page. The browser is replaced by a stand-in."""

import importlib.util
import json
import re
import sys
import types
import urllib.request
from pathlib import Path

import pytest

from route_optimizer import web

PROJECT = Path(__file__).parent.parent
EXAMPLE = (PROJECT / "examples" / "brooklyn.txt").read_text(encoding="utf-8")


class BrowserRequest:
    """Stand-in for the browser's XMLHttpRequest. ``reply`` is (status, text) or an error."""

    reply = None
    urls = []

    @classmethod
    def new(cls):
        return cls()

    def open(self, method, url, wait):
        self.urls.append(url)

    def send(self):
        if isinstance(self.reply, Exception):
            raise self.reply
        self.status, self.responseText = self.reply


@pytest.fixture
def page(monkeypatch, tmp_path):
    """web/run.py with the example loaded, as it runs in the browser."""
    browser = types.ModuleType("js")
    browser.XMLHttpRequest = BrowserRequest
    ffi = types.ModuleType("pyodide.ffi")
    ffi.JsException = ConnectionError
    monkeypatch.setitem(sys.modules, "js", browser)
    monkeypatch.setitem(sys.modules, "pyodide", types.ModuleType("pyodide"))
    monkeypatch.setitem(sys.modules, "pyodide.ffi", ffi)
    monkeypatch.setattr(BrowserRequest, "reply", ConnectionError("no internet"))
    monkeypatch.setattr(BrowserRequest, "urls", [])
    monkeypatch.setattr(urllib.request, "urlopen", None)  # so that the real one is put back
    monkeypatch.setattr(web.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.chdir(tmp_path)

    spec = importlib.util.spec_from_file_location("run", PROJECT / "web" / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.load_example((PROJECT / "web" / "example.json").read_text(encoding="utf-8"))
    return module


def test_page_downloads_every_file_of_the_program():
    worker = (PROJECT / "web" / "worker.js").read_text(encoding="utf-8")
    listed = re.search(r"PACKAGE_FILES = \[(.*?)\]", worker, re.DOTALL).group(1)
    package = PROJECT / "src" / "route_optimizer"
    needed = {path.name for path in package.iterdir() if path.suffix in {".py", ".html"}}
    assert (PROJECT / ".nojekyll").exists()  # without it, GitHub Pages leaves out __init__.py
    assert set(re.findall(r'"(.+?)"', listed)) == needed - {"__main__.py"}


@pytest.mark.parametrize(
    ("one_way", "saving"), [(False, "saves 14 min (13%)"), (True, "saves 12 min (12%)")]
)
def test_example_needs_no_map_server(page, one_way, saving):
    result = json.loads(page.optimize(EXAMPLE, one_way))
    assert saving in result["map"]
    assert [place["address"] for place in result["places"]] == EXAMPLE.splitlines()
    assert all(place["exact"] for place in result["places"])
    assert BrowserRequest.urls == []


def test_other_addresses_are_looked_up(page, monkeypatch):
    monkeypatch.setattr(BrowserRequest, "reply", (200, "[]"))
    result = json.loads(page.optimize(EXAMPLE + "Nowhere 1\n", one_way=True))
    assert result == {"error": "These addresses were not found. Check the spelling:\n  Nowhere 1"}
    assert len(BrowserRequest.urls) == 1
    assert "q=Nowhere+1" in BrowserRequest.urls[0]


@pytest.mark.parametrize(
    "reply, message",
    [
        (ConnectionError(), "Could not reach the address search: no reply"),
        ((503, ""), "The address search is busy (HTTP 503)"),
        ((403, "Blocked"), "The address search refused the request: HTTP 403"),
    ],
)
def test_server_problems_are_explained(page, monkeypatch, reply, message):
    monkeypatch.setattr(BrowserRequest, "reply", reply)
    assert message in json.loads(page.optimize("Here\nThere", one_way=False))["error"]
