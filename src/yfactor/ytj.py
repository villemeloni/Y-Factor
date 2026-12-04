"""Client for the PRH / YTJ open data API, version 3.

Docs: https://avoindata.prh.fi/en/info/swagger-ui
Data licence: CC BY 4.0 (Finnish Patent and Registration Office).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

import httpx

from .businessid import normalize
from .http import PoliteClient, SourceError
from .models import Company, Lang

BASE_URL = "https://avoindata.prh.fi/opendata-ytj-api/v3"

YTJError = SourceError  # kept for callers of version 0.2


class YTJClient:
    """Fetches companies by Business ID, politely.

    Waits ``min_interval`` seconds between requests and retries on 429 and 5xx.
    With ``cache_dir``, each raw response is kept as JSON, so reruns do not hit
    the API and the raw data can be kept under version control.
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
        sleep: Callable[[float], Any] = time.sleep,
    ) -> None:
        self._http = PoliteClient(
            base_url,
            min_interval=min_interval,
            max_retries=max_retries,
            timeout=timeout,
            transport=transport,
            sleep=sleep,
        )
        self._cache_dir = cache_dir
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
        cached = self._cache_dir / f"{business_id}.json" if self._cache_dir else None
        if cached and cached.exists():
            payload = json.loads(cached.read_text(encoding="utf-8"))
        else:
            payload = self._http.get_json("/companies", {"businessId": business_id})
            if cached:
                cached.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        for company in payload.get("companies") or []:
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
