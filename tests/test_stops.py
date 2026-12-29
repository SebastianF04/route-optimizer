import csv

import pytest

from route_optimizer.errors import RouteError
from route_optimizer.stops import Stop, read_stops, write_route


def write(tmp_path, text, name="stops.csv", encoding="utf-8"):
    path = tmp_path / name
    path.write_text(text, encoding=encoding)
    return path


def test_reads_coordinates_and_addresses(tmp_path):
    path = write(
        tmp_path,
        'Name,Address,Latitude,LNG\nDepot,,45.5,-122.6\n,"12 Main St, Portland",,\n',
    )
    assert read_stops(path) == [
        Stop("Depot", "", 45.5, -122.6),
        Stop("12 Main St, Portland", "12 Main St, Portland"),
    ]


def test_ignores_blank_rows_and_unknown_columns(tmp_path):
    path = write(tmp_path, "address,notes\nA,ring twice\n,\nB,\n")
    assert [stop.address for stop in read_stops(path)] == ["A", "B"]


def test_joins_city_state_and_zip_to_the_address(tmp_path):
    path = write(
        tmp_path,
        "address,city,state,zip\n1 Main St,Portland,OR,97201\n2 Oak St,Austin,TX,\n",
    )
    assert [stop.address for stop in read_stops(path)] == [
        "1 Main St, Portland, OR, 97201",
        "2 Oak St, Austin, TX",
    ]


def test_accepts_line_breaks_in_a_cell_and_spaces_before_quotes(tmp_path):
    path = write(tmp_path, 'address, notes\n"1 Main St\nPortland", "ring, twice"\nB,\n')
    assert [stop.address for stop in read_stops(path)] == ["1 Main St Portland", "B"]


def test_reads_files_saved_by_excel(tmp_path):
    path = write(tmp_path, "address\r\nCafé 1\r\nCafé 2\r\n", encoding="utf-8-sig")
    assert [stop.address for stop in read_stops(path)] == ["Café 1", "Café 2"]


def test_reads_one_address_per_line_from_text_files(tmp_path):
    path = write(tmp_path, "1 Main St, Portland\n\n  2 Oak St, Portland \n", name="stops.txt")
    assert [stop.address for stop in read_stops(path)] == [
        "1 Main St, Portland",
        "2 Oak St, Portland",
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "needs an 'address' column"),
        ("name\nA\nB\n", "needs an 'address' column"),
        ("name,lat\nA,1\nB,2\n", "needs an 'address' column"),
        ("address\nA\n", "at least one stop"),
        ("address\n1 Main St, Portland\nB\n", "line 2: more values than columns"),
        ("lat,lon\n1,2\n3,\n", "line 3: give both"),
        # A row with only unknown columns filled in is a mistake, not a blank row.
        ("customer,lat,lon\nA,1,2\nB,,\nC,3,4\n", "line 3: needs an address"),
        ('name,lat,lon,notes\nA,1,2,"no closing quote\nB,1,2,\nC,3,4,\n', "check the quotes"),
        ("name;address\nA;1 Main St\n", "separated by commas"),
        ("name,lat,lon\nA,1,2\nB,,\n", "line 3: needs an address"),
        ("lat,lon\n1,2\nnorth,3\n", "line 3: 'lat' and 'lon' must be numbers"),
        ("lat,lon\n1,2\nnan,3\n", "not on Earth"),
        ("lat,lon\n-122.6,45.5\n1,2\n", "swapped"),
    ],
)
def test_explains_what_is_wrong_with_a_file(tmp_path, text, message):
    with pytest.raises(RouteError, match=message):
        read_stops(write(tmp_path, text))


def test_file_that_is_not_utf8(tmp_path):
    with pytest.raises(RouteError, match="save it as 'CSV UTF-8"):
        read_stops(write(tmp_path, "address\nCafé\nB\n", encoding="cp1252"))


def test_missing_file(tmp_path):
    with pytest.raises(RouteError, match="does not exist"):
        read_stops(tmp_path / "nothing.csv")


def test_written_route_can_be_read_again(tmp_path):
    route = [Stop("Depot", "1 Main St, Portland", 45.5, -122.6), Stop("B", "", 45.6, -122.7)]
    path = tmp_path / "out.csv"
    write_route(path, route, [0, 12.34])
    assert read_stops(path) == route
    with open(path, newline="") as file:
        assert [row["minutes_from_start"] for row in csv.DictReader(file)] == ["0.0", "12.3"]
