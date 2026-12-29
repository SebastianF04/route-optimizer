import _thread
import io
import json
import re
import threading
import urllib.request
from pathlib import Path

import pytest

from route_optimizer.cli import main
from route_optimizer.formatting import format_duration
from route_optimizer.stops import read_stops

EXAMPLE = Path(__file__).parent.parent / "examples" / "portland.csv"


def map_data(path):
    html = path.read_text(encoding="utf-8")
    return json.loads(re.search(r'type="application/json">(.*?)</script>', html).group(1))


@pytest.mark.parametrize("one_way", [False, True])
def test_example_from_start_to_finish(tmp_path, capsys, one_way):
    map_file, csv_file = tmp_path / "route.html", tmp_path / "route.csv"
    options = ["--one-way"] if one_way else []
    args = [str(EXAMPLE), "--offline", "--map", str(map_file), "--csv", str(csv_file), *options]
    assert main(args) == 0

    original = read_stops(EXAMPLE)
    ordered = read_stops(csv_file)
    if not one_way:
        assert ordered.pop() == original[0]
    assert ordered[0] == original[0]
    assert sorted(ordered, key=str) == sorted(original, key=str)

    data = map_data(map_file)
    assert len(data["stops"]) == len(original) + (not one_way)
    assert len(data["legs"]) == len(data["stops"]) - 1
    assert data["stops"][-1]["is_return"] is not one_way

    output = capsys.readouterr().out
    assert "Optimized order:" in output
    assert "Saves:" in output
    assert "rough estimates" in output


def test_open_shows_the_map_until_ctrl_c(monkeypatch, capsys):
    pages = []

    def fake_browser(url):
        def visit():
            with urllib.request.urlopen(url, timeout=5) as response:
                pages.append(response.read().decode())
            _thread.interrupt_main()  # what pressing Ctrl-C does

        threading.Thread(target=visit).start()

    monkeypatch.setattr("webbrowser.open", fake_browser)
    assert main([str(EXAMPLE), "--offline", "--open"]) == 0
    assert "SE 7th Ave" in pages[0]
    assert "http://127.0.0.1:" in capsys.readouterr().out


def test_stop_names_cannot_break_the_map(tmp_path):
    name = "</script><script>alert(1)</script>"
    stops, map_file = tmp_path / "stops.csv", tmp_path / "route.html"
    stops.write_text(f"name,lat,lon\nDepot,1,1\n{name},1,1.01\n")
    assert main([str(stops), "--offline", "--map", str(map_file)]) == 0
    assert name not in map_file.read_text(encoding="utf-8")
    assert map_data(map_file)["stops"][1]["name"] == name


def test_letters_the_terminal_cannot_show(tmp_path, monkeypatch):
    terminal = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.stdout", terminal)
    stops = tmp_path / "stops.csv"
    stops.write_text("name,lat,lon\nDepot,1,1\n東京 Deli,1,1.01\n", encoding="utf-8")
    assert main([str(stops), "--offline"]) == 0
    terminal.flush()
    assert b"?? Deli" in terminal.buffer.getvalue()


def test_problems_are_reported_without_a_traceback(tmp_path, capsys):
    assert main([str(tmp_path / "missing.csv")]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_offline_needs_coordinates(tmp_path, capsys):
    stops = tmp_path / "stops.csv"
    stops.write_text("address\nA\nB\n")
    assert main([str(stops), "--offline"]) == 1
    assert "--offline needs 'lat' and 'lon'" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (0, "0 s"),
        (59.4, "59 s"),
        (59.6, "1 min"),
        (3569, "59 min"),
        (3590, "1 h 00 min"),
        (7500, "2 h 05 min"),
    ],
)
def test_durations_are_readable(seconds, text):
    assert format_duration(seconds) == text
