"""Save what the example on the web page needs, so it works even if the map servers are down.

    python web/make_example.py examples/brooklyn.txt

It runs the normal program and keeps the addresses it found and the replies it received.
"""

import io
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

from route_optimizer import geocode
from route_optimizer.cli import main

replies = {}
real_urlopen = urllib.request.urlopen


def urlopen(request, timeout):
    with real_urlopen(request, timeout=timeout) as response:
        body = response.read()
    if not request.full_url.startswith(geocode.NOMINATIM_URL):  # addresses are kept separately
        replies[request.full_url] = json.loads(body)
    return io.BytesIO(body)


if __name__ == "__main__":
    stops = Path(sys.argv[1])
    urllib.request.urlopen = urlopen
    with tempfile.TemporaryDirectory() as folder:
        options = [str(stops), "--map", str(Path(folder) / "map.html")]
        if main(options) != 0 or main([*options, "--one-way"]) != 0:
            sys.exit(1)
    addresses = json.loads(geocode.default_cache_file().read_text(encoding="utf-8"))
    listed = stops.read_text(encoding="utf-8").splitlines()
    example = {
        "addresses": {address: addresses[address] for address in listed},
        "replies": replies,
    }
    text = json.dumps(example, ensure_ascii=False, separators=(",", ":"))
    Path(__file__).with_name("example.json").write_text(text + "\n", encoding="utf-8")
