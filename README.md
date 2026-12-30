# Route optimizer

Give it a list of delivery stops and it finds the fastest order to drive them, using real road travel times. It prints the route and can draw it on an interactive map.

**[Try it in your browser](https://sebastianf04.github.io/route-optimizer/)**, with nothing to install.

![Map of an optimized 24-stop route through Portland](docs/map.jpg)

## Results

These figures compare it with real delivery routes from the [Amazon Last Mile Routing Research Challenge](https://registry.opendata.aws/amazon-last-mile-challenges/). The data includes the driving times between stops and the order the driver actually followed. These are all 13 routes in the data set's small sample.

| | Total driving time, 13 routes (2,038 stops) |
|---|---|
| Order the drivers followed | 2,963 min |
| Always going to the nearest stop next | 3,074 min |
| **This optimizer** | **2,616 min (11.7% less than the drivers)** |
| [LKH](https://doi.org/10.1007/s12532-009-0004-6), a state-of-the-art solver | 2,604 min |

The result is within 0.5% of LKH overall and better than the driver's order on every route, by 6.0% to 21.7%. It takes about 4 seconds per route.

All four rows are calculated from the same table of driving times, starting and ending at the station. The optimizer does not see the driver's order. This compares driving time only. The drivers also had to deal with delivery windows, parking and access to buildings, which the optimizer does not know about, so not all of that difference could be saved in practice.

To run this comparison yourself, see [Tests and benchmark](#tests-and-benchmark).

## Getting started

You need Python 3.10 or newer. The project does not depend on any other packages.

```bash
python3 -m venv .venv
source .venv/bin/activate    # on Windows: .venv\Scripts\activate
pip install -e .
route-optimizer examples/portland.csv --open
```

This prints the route and opens the map in your browser. Press Ctrl-C to stop. The example has 24 made-up stops at real street corners, listed in the order you get by always driving to the nearest stop next.

**On a Mac:** if you see `CERTIFICATE_VERIFY_FAILED`, open the Python folder in Applications and double-click `Install Certificates.command`. Python from python.org needs this once after it is installed.

### Your own stops

Make a CSV file with an `address` column. The first row is where you start. Include the city and state, either in the address or in separate `city`, `state` and `zip` columns.

```csv
name,address
Depot,"1 Main St, Portland, OR"
Package 1,"200 Oak St, Portland, OR"
```

The tool prints the place it found for each new address, so check that list once. OpenStreetMap does not know every house number. If it only finds the street or neighbourhood, the tool says so.

You can use `lat` and `lon` columns instead of addresses, or a `.txt` file with one address per line.

| Option | What it does |
|---|---|
| `--open` | Shows the route on an interactive map in your browser |
| `--map FILE` | Saves the map as a web page. Opened as a file, for example on a phone, it shows the route without the streets behind it. Use `--open` to see those |
| `--csv FILE` | Saves the ordered stops |
| `--one-way` | Ends at the last stop instead of driving back to the start |
| `--offline` | Estimates times from straight-line distances instead of asking a routing server. Needs `lat` and `lon` columns |
| `--osrm-url URL` | Uses your own routing server |

**Privacy:** addresses are sent to the public [Nominatim](https://nominatim.org) server and coordinates to the public [OSRM](https://project-osrm.org) server. For real customer addresses, check that you are allowed to share them. Otherwise use `lat` and `lon` columns with your own OSRM server (`--osrm-url`), so that no address or stop location is sent to a public search or routing server. Git ignores the `private/` folder, so keep real stop lists there, along with the routes and maps made from them. Addresses that were looked up are saved in `~/.cache/route-optimizer/`.

## How it works

1. **Find each stop.** Addresses are turned into coordinates with Nominatim and remembered for next time.
2. **Get driving times.** OSRM returns the time from every stop to every other stop on real roads. The two directions often differ because of one-way streets.
3. **Find the best order.** This is the travelling salesman problem. With 24 stops there are 24! (about 6 × 10²³) possible orders, so trying them all is out of the question.

The solver is in [`solver.py`](src/route_optimizer/solver.py). Packages for the same address are first combined into one stop, so each address is visited once. Then it picks one of two methods:

**Up to 15 stops: exact.** Held-Karp dynamic programming always finds the fastest order. It relies on the fact that once you know which stops are done and where you are now, the order you did them in no longer matters. This takes O(2ⁿ · n²) time instead of O(n!).

**16 stops or more: iterated local search.**

- Start with a simple route.
- Improve it with two kinds of change until neither finds anything better among nearby stops: reverse a section (2-opt), or swap two neighbouring sections without reversing them (Or-3opt). The second kind matters because one-way streets can make a section much slower to drive in reverse.
- Make a random change to escape from routes that are good but not the best, and repair the route around it. Keep the result if it is no slower. Repeat 5,000 times.

Three things keep this fast enough in plain Python:

- Running totals along the route give the time of a reversed section in O(1), so a change can be judged without adding up the whole route.
- Each stop is only connected to its 10 nearest stops and a few further away, and the search stops early once they are too far away to be likely to help. This gives up a little quality for a lot of speed.
- After a change, only the stops next to it are checked again.

**The web page** runs the same Python program inside the browser with [Pyodide](https://pyodide.org), so there is no server to pay for or look after. Its example uses saved map data and works even when the map servers are busy. The files are in [`web/`](web). To open the page on your own computer, run `python3 -m http.server` in this folder and go to http://localhost:8000.

## Limits

- For 16 stops or more, the route is not guaranteed to be the best possible.
- It does not handle delivery time windows, several vehicles or live traffic.
- The public servers are meant for light use. They allow one request per second, so looking up 100 new addresses takes about 100 seconds. The web page takes up to 50 stops for the same reason.

## Tests and benchmark

```bash
pip install -e ".[dev]"
pytest
```

The exact solver is checked against brute force, which tries every possible order, on routes of up to 7 stops. The local search is checked against the exact solver on 10 stops, and against LKH in the benchmark.

To run the comparison with the Amazon drivers (the LKH row needs `pip install elkai`, a Python version of LKH):

```bash
python benchmarks/amazon_routes.py
```

## Credits

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors. Routing by [OSRM](https://project-osrm.org), address search by [Nominatim](https://nominatim.org), maps by [Leaflet](https://leafletjs.com). The web page runs Python with [Pyodide](https://pyodide.org). Benchmark data © Amazon.com, licensed under CC BY-NC 4.0. It is downloaded when you run the benchmark and not included here.
