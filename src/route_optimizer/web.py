"""A small helper for calling the map services."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from typing import Any

from route_optimizer.errors import RouteError

USER_AGENT = "route-optimizer/0.1"
TIMEOUT_SECONDS = 30


def get_json(url: str, service: str) -> Any:
    """Fetch ``url`` and decode the JSON reply. ``service`` is used in error messages."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise RouteError(f"{service} is busy. Wait a minute and try again") from None
        raise RouteError(f"{service} refused the request: {_reason(error)}") from None
    # No connection, name not found, timeout, or a reply that was cut off.
    except (OSError, http.client.HTTPException) as error:
        reason = getattr(error, "reason", error)
        raise RouteError(f"could not reach {service}: {reason}") from None
    except ValueError:
        raise RouteError(f"{service} sent a reply that is not valid JSON") from None


def _reason(error: urllib.error.HTTPError) -> str:
    """Prefer the explanation in the reply over the bare HTTP status."""
    try:
        return json.load(error)["message"]
    except (OSError, ValueError, KeyError, TypeError):
        return f"HTTP {error.code}"
