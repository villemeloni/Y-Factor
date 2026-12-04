"""Client for the PRH / YTJ open data API, version 3.

Docs: https://avoindata.prh.fi/en/info/swagger-ui
Data licence: CC BY 4.0 (Finnish Patent and Registration Office).
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import httpx

from .businessid import normalize
from .models import Company, Lang

BASE_URL = "https://avoindata.prh.fi/opendata-ytj-api/v3"
_RETRY_STATUSES = {429, 500, 502, 503, 504}


class YTJError(RuntimeError):
    """The API answered with an error that retrying did not fix."""


class YTJClient:
    """Fetches companies by Business ID, politely.

    - waits ``min_interval`` seconds between requests,
    - retries on 429 and 5xx with exponential backoff (honouring Retry-After),
    - optionally keeps each raw response in ``cache_dir`` as JSON, so reruns
      do not hit the API and the raw data can be kept under version control.
    """

    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        cache_dir: Path | None = None,
        min_interval: float = 0.25,
        max_retries: int = 5,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)
        self._cache_dir = cache_dir
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._sleep = sleep
        self._last_request = 0.0
        if cache_dir:
            cache_dir.mkdir(parents=True, exist_ok=True)

    def __enter__(self) -> YTJClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def fetch_raw(self, business_id: str) -> dict[str, Any] | None:
        """Return the raw company object, or None if YTJ has no such company."""
        business_id = normalize(business_id)
        cached = self._cache_path(business_id)
        if cached and cached.exists():
            payload = json.loads(cached.read_text(encoding="utf-8"))
        else:
            payload = self._get("/companies", {"businessId": business_id})
            if cached:
                cached.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        companies = payload.get("companies") or []
        for company in companies:
            if company.get("businessId", {}).get("value") == business_id:
                return company
        return None

    def fetch(self, business_id: str, lang: Lang = "fi") -> Company:
        raw = self.fetch_raw(business_id)
        return Company.from_ytj(raw, lang) if raw else Company.not_found(normalize(business_id))

    def fetch_many(self, business_ids: Iterable[str], lang: Lang = "fi") -> Iterator[Company]:
        seen: set[str] = set()
        for business_id in business_ids:
            business_id = normalize(business_id)
            if business_id in seen:
                continue
            seen.add(business_id)
            yield self.fetch(business_id, lang)

    def _cache_path(self, business_id: str) -> Path | None:
        return self._cache_dir / f"{business_id}.json" if self._cache_dir else None

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        for attempt in range(self._max_retries + 1):
            wait = self._min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
            self._last_request = time.monotonic()
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as exc:
                if attempt == self._max_retries:
                    raise YTJError(f"{path} {params}: {exc}") from exc
                self._sleep(2**attempt)
                continue
            if response.status_code in _RETRY_STATUSES and attempt < self._max_retries:
                self._sleep(_retry_after(response) or 2**attempt)
                continue
            if response.status_code != 200:
                raise YTJError(f"{path} {params}: HTTP {response.status_code}: {response.text[:200]}")
            return response.json()
        raise AssertionError("unreachable")


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value else None
    except ValueError:
        return None
