"""A small, polite HTTP client shared by the data sources."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

RETRY_STATUSES = {429, 500, 502, 503, 504}


class SourceError(RuntimeError):
    """A source answered with an error that retrying did not fix."""


class PoliteClient:
    """JSON over HTTP with a pause between requests and retries.

    - waits ``min_interval`` seconds between requests,
    - retries on 429, 5xx and network errors with exponential backoff
      (honouring Retry-After),
    - raises SourceError on any other non-200 answer.
    """

    def __init__(
        self,
        base_url: str,
        *,
        min_interval: float = 0.25,
        max_retries: int = 5,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], Any] = time.sleep,
    ) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._sleep = sleep
        self._last_request = 0.0

    def close(self) -> None:
        self._http.close()

    def get_json(self, path: str, params: dict[str, str] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def post_json(self, path: str, body: dict[str, Any]) -> Any:
        return self._request("POST", path, json=body)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        for attempt in range(self._max_retries + 1):
            wait = self._min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
            self._last_request = time.monotonic()
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as exc:
                if attempt == self._max_retries:
                    raise SourceError(f"{method} {path}: {exc}") from exc
                self._sleep(2**attempt)
                continue
            if response.status_code in RETRY_STATUSES and attempt < self._max_retries:
                self._sleep(_retry_after(response) or 2**attempt)
                continue
            if response.status_code != 200:
                raise SourceError(f"{method} {path}: HTTP {response.status_code}: {response.text[:200]}")
            return response.json()
        raise AssertionError("unreachable")


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value else None
    except ValueError:
        return None
