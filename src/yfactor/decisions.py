"""City of Helsinki decisions (paatokset.hel.fi), searched for Business IDs.

Helsinki has no documented open API for decisions since OpenAhjo closed.
This module uses the search service behind the paatokset.hel.fi search page,
with the same kind of ``_search`` queries the page itself sends. It is not a
published API: it may change without notice and has no stated terms of use,
so keep the request rate low and check with the city before publishing data
gathered with it.

Decisions on paatokset.hel.fi date from 2017 onwards.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime
from html import unescape
from html.parser import HTMLParser
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .businessid import find_all
from .http import PoliteClient

SEARCH_URL = "https://paatokset-elastic-proxy.api.hel.ninja"
SITE_URL = "https://paatokset.hel.fi"
INDEX = "paatokset_decisions"
HELSINKI = ZoneInfo("Europe/Helsinki")

# The City of Helsinki itself. It is a party to most of its own decisions,
# and the YTJ open data has no record of it.
CITY_OF_HELSINKI = "0201256-6"

_TEXT_FIELDS = ["decision_content", "decision_motion"]
_SOURCE_FIELDS = [
    "id",
    "search_api_id",
    "issue_id",
    "subject",
    "issue_subject",
    "organization_name",
    "organization_above_name",
    "organization_type",
    "top_category_name",
    "category_name",
    "meeting_date",
    "decision_url",
    "_language",
    *_TEXT_FIELDS,
]
_SORT = [{"meeting_date": "desc"}, {"search_api_id": "asc"}]


@dataclass(frozen=True)
class Decision:
    decision_id: str
    issue_id: str
    meeting_date: str
    subject: str
    organization: str
    sector: str
    top_category: str
    category: str
    url: str
    language: str
    business_ids: tuple[str, ...] = field(default=())
    invalid_business_ids: tuple[str, ...] = field(default=())

    @classmethod
    def from_hit(cls, hit: dict[str, Any]) -> Decision:
        source = hit.get("_source") or {}
        text = " ".join(html_to_text(_join(source.get(name))) for name in _TEXT_FIELDS)
        text = f"{_first(source.get('subject'))} {text}"
        valid = find_all(text)
        candidates = find_all(text, include_invalid=True)
        return cls(
            decision_id=_first(source.get("id")).strip("{}").lower() or hit.get("_id", ""),
            issue_id=_first(source.get("issue_id")),
            meeting_date=_date(source.get("meeting_date")),
            subject=_first(source.get("subject")),
            organization=_first(source.get("organization_name")),
            sector=_first(source.get("organization_above_name")),
            top_category=_first(source.get("top_category_name")),
            category=_first(source.get("category_name")),
            url=_url(_first(source.get("decision_url"))),
            language=_first(source.get("_language")),
            business_ids=tuple(valid),
            invalid_business_ids=tuple(c for c in candidates if c not in valid),
        )


@dataclass(frozen=True)
class Mention:
    """One Business ID in one decision: the 'long' table."""

    business_id: str
    decision_id: str
    issue_id: str
    meeting_date: str
    subject: str
    organization: str
    top_category: str
    category: str
    url: str

    @classmethod
    def columns(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


DECISION_COLUMNS = [f.name for f in fields(Decision)]


def decision_row(decision: Decision) -> dict[str, Any]:
    row = asdict(decision)
    row["business_ids"] = " ".join(decision.business_ids)
    row["invalid_business_ids"] = " ".join(decision.invalid_business_ids)
    return row


def mentions(decision: Decision, *, exclude: frozenset[str] = frozenset()) -> list[Mention]:
    return [
        Mention(
            business_id=business_id,
            decision_id=decision.decision_id,
            issue_id=decision.issue_id,
            meeting_date=decision.meeting_date,
            subject=decision.subject,
            organization=decision.organization,
            top_category=decision.top_category,
            category=decision.category,
            url=decision.url,
        )
        for business_id in decision.business_ids
        if business_id not in exclude
    ]


def build_query(
    *,
    text: str | None = "y-tunnus",
    business_id: str | None = None,
    since: date | None = None,
    until: date | None = None,
) -> dict[str, Any]:
    """Elasticsearch query: phrase in the decision text, optional date range."""
    must: list[dict[str, Any]] = []
    for phrase in (text, business_id):
        if phrase:
            must.append({"multi_match": {"query": phrase, "type": "phrase", "fields": _TEXT_FIELDS}})
    filters: list[dict[str, Any]] = [{"term": {"field_is_decision": True}}]
    if since or until:
        bounds: dict[str, str] = {"format": "yyyy-MM-dd", "time_zone": "Europe/Helsinki"}
        if since:
            bounds["gte"] = since.isoformat()
        if until:
            bounds["lte"] = until.isoformat()
        filters.append({"range": {"meeting_date": bounds}})
    return {"bool": {"must": must or [{"match_all": {}}], "filter": filters}}


class DecisionsClient:
    """Pages through decisions with ``search_after``, newest first."""

    def __init__(
        self,
        *,
        base_url: str = SEARCH_URL,
        min_interval: float = 1.0,
        page_size: int = 50,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], Any] = time.sleep,
    ) -> None:
        self._http = PoliteClient(base_url, min_interval=min_interval, transport=transport, sleep=sleep)
        self._page_size = page_size
        self.total: int | None = None

    def __enter__(self) -> DecisionsClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self._http.close()

    def search(self, query: dict[str, Any], limit: int | None = None) -> Iterator[Decision]:
        seen: set[str] = set()
        search_after: list[Any] | None = None
        count = 0
        while True:
            size = self._page_size if limit is None else min(self._page_size, limit - count)
            if size <= 0:
                return
            body: dict[str, Any] = {
                "query": query,
                "size": size,
                "sort": _SORT,
                "_source": _SOURCE_FIELDS,
                "track_total_hits": True,
            }
            if search_after:
                body["search_after"] = search_after
            result = self._http.post_json(f"/{INDEX}/_search", body)
            hits = result.get("hits", {})
            self.total = (hits.get("total") or {}).get("value", self.total)
            page = hits.get("hits") or []
            for hit in page:
                decision = Decision.from_hit(hit)
                if decision.decision_id in seen:
                    continue
                seen.add(decision.decision_id)
                count += 1
                yield decision
            if len(page) < size:
                return
            search_after = page[-1]["sort"]


class _TextExtractor(HTMLParser):
    _BLOCKS = {"p", "br", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "table"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(markup: str) -> str:
    """Plain text from decision HTML; block elements become line breaks."""
    if not markup:
        return ""
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    text = unescape("".join(parser.parts)).replace("\xa0", " ")
    # Normalise the dashes that word processors put into IDs: 1234567–8.
    return text.replace("‐", "-").replace("‑", "-").replace("–", "-")


def _first(value: Any) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    return "" if value is None else str(value)


def _join(value: Any) -> str:
    if isinstance(value, list):
        return "\n".join(str(v) for v in value if v)
    return value or ""


def _date(value: Any) -> str:
    raw = _first(value)
    if not raw:
        return ""
    return datetime.fromtimestamp(int(raw), HELSINKI).date().isoformat()


def _url(path: str) -> str:
    if not path:
        return ""
    return path if path.startswith("http") else f"{SITE_URL}{path}"
