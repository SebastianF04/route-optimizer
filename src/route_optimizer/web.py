"""Send requests to the map services."""

from __future__ import annotations

import http.client
import json
import ssl
import time
import urllib.error
import urllib.request
from typing import Any

from route_optimizer.errors import RouteError

USER_AGENT = "route-optimizer/0.1"
TIMEOUT_SECONDS = 30
ATTEMPTS = 4
SECONDS_BEFORE_RETRY = 1.0
CERTIFICATE_TIP = (
    "On a Mac, open the Python folder in Applications and double-click "
    "'Install Certificates.command'. Then try again"
)


class WebService:
    """Gets JSON from one web service, without sending requests too quickly.

    ``name`` is used in error messages. ``pause`` is the number of seconds to wait
    between a reply and the next request.
    """

    def __init__(self, name: str, *, pause: float) -> None:
        self.name = name
        self.pause = pause
        self._last_reply: float | None = None

    def get(self, url: str) -> Any:
        if self._last_reply is not None:
            time.sleep(max(0.0, self._last_reply + self.pause - time.monotonic()))
        try:
            return self._get_with_retries(url)
        finally:
            self._last_reply = time.monotonic()

    def _get_with_retries(self, url: str) -> Any:
        """If the server is busy or drops the connection, wait and try again a few times."""
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        for attempt in range(ATTEMPTS):
            if attempt > 0:
                time.sleep(SECONDS_BEFORE_RETRY * 2 ** (attempt - 1))
            try:
                with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                if error.code != 429 and error.code < 500:
                    raise RouteError(f"{self.name} refused the request: {_reason(error)}") from None
                problem = f"{self.name} is busy (HTTP {error.code}). Wait a minute and try again"
            # No connection, name not found, timeout, or a reply that was cut off.
            except (OSError, http.client.HTTPException) as error:
                reason = getattr(error, "reason", error)
                problem = f"could not reach {self.name}: {reason}"
                if isinstance(reason, ssl.SSLCertVerificationError):
                    raise RouteError(f"{problem}\n{CERTIFICATE_TIP}") from None
            except ValueError:
                raise RouteError(f"{self.name} sent a reply that is not valid JSON") from None
        raise RouteError(problem)


def _reason(error: urllib.error.HTTPError) -> str:
    """Prefer the explanation in the reply over the bare HTTP status."""
    try:
        return json.load(error)["message"]
    except (OSError, ValueError, KeyError, TypeError):
        return f"HTTP {error.code}"
