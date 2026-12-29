import pytest

from route_optimizer import geocode
from route_optimizer.errors import RouteError
from route_optimizer.stops import Stop


@pytest.fixture
def searches(monkeypatch):
    """Replace the address search with one that knows every address but 'nowhere'."""
    made = []

    def fake_get_json(url, service):
        made.append(url)
        if "nowhere" in url:
            return []
        return [
            {
                "lat": "45.5",
                "lon": "-122.6",
                "display_name": "The place we matched",
                "place_rank": 26 if "long+street" in url else 30,
            }
        ]

    monkeypatch.setattr(geocode, "get_json", fake_get_json)
    monkeypatch.setattr(geocode, "SECONDS_BETWEEN_REQUESTS", 0)
    return made


def test_only_looks_up_missing_locations(searches, tmp_path):
    known = Stop("Depot", "", 1.0, 2.0)
    lines = []
    located = geocode.locate(
        [known, Stop("A", "1 Main St & Oak")], cache_file=tmp_path / "c.json", report=lines.append
    )
    assert located == [known, Stop("A", "1 Main St & Oak", 45.5, -122.6)]
    assert len(searches) == 1
    assert "q=1+Main+St+%26+Oak&" in searches[0]
    assert lines == ["1 Main St & Oak  ->  The place we matched"]


def test_warns_every_time_without_an_exact_match(searches, tmp_path):
    for _ in range(2):
        lines = []
        geocode.locate(
            [Stop("A", "1 long street")], cache_file=tmp_path / "c.json", report=lines.append
        )
        assert lines[-1] == "Only found the street or area of 1 long street. Check it on the map"


def test_answers_are_remembered(searches, tmp_path):
    cache = tmp_path / "folder" / "c.json"
    for _ in range(2):
        geocode.locate([Stop("A", "a"), Stop("A again", "a")], cache_file=cache)
    assert len(searches) == 1


def test_damaged_cache_is_replaced(searches, tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text("{not json")
    geocode.locate([Stop("A", "a")], cache_file=cache)
    geocode.locate([Stop("A", "a")], cache_file=cache)
    assert len(searches) == 1


def test_lists_every_address_that_was_not_found(searches, tmp_path):
    stops = [Stop("A", "nowhere 1"), Stop("B", "b"), Stop("C", "nowhere 2")]
    with pytest.raises(RouteError, match="nowhere 1\n  nowhere 2"):
        geocode.locate(stops, cache_file=tmp_path / "c.json")


def test_waits_between_requests(searches, monkeypatch, tmp_path):
    monkeypatch.setattr(geocode, "SECONDS_BETWEEN_REQUESTS", 1.0)
    pauses = []
    monkeypatch.setattr(geocode.time, "sleep", pauses.append)
    geocode.locate([Stop("A", "a"), Stop("B", "b")], cache_file=tmp_path / "c.json")
    assert pauses == [pytest.approx(1.0, abs=0.1)]
