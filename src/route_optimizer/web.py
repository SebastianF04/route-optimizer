"""A small helper for calling the map services."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import Any

from route_optimizer.errors import RouteError

USER_AGENT = "route-optimizer/0.1"
TIMEOUT_SECONDS = 30
ATTEMPTS = 4
SECONDS_BEFORE_RETRY = 1.0


def get_json(url: str, service: str) -> Any:
    """Fetch ``url`` and decode the JSON reply. ``service`` is used in error messages.

    Public servers are sometimes busy or drop a connection. That is tried again,
    with a longer wait each time.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(ATTEMPTS):
        if attempt > 0:
            time.sleep(SECONDS_BEFORE_RETRY * 2 ** (attempt - 1))
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise RouteError(f"{service} refused the request: {_reason(error)}") from None
            problem = f"{service} is busy (HTTP {error.code}). Wait a minute and try again"
        # No connection, name not found, timeout, or a reply that was cut off.
        except (OSError, http.client.HTTPException) as error:
            problem = f"could not reach {service}: {getattr(error, 'reason', error)}"
        except ValueError:
            raise RouteError(f"{service} sent a reply that is not valid JSON") from None
    raise RouteError(problem)


def _reason(error: urllib.error.HTTPError) -> str:
    """Prefer the explanation in the reply over the bare HTTP status."""
    try:
        return json.load(error)["message"]
    except (OSError, ValueError, KeyError, TypeError):
        return f"HTTP {error.code}"
