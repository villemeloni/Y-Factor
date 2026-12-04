import csv
import json

import httpx

from yfactor import cli
from yfactor.decisions import Decision, DecisionsClient, build_query, html_to_text, mentions

from .conftest import FIXTURES

PAGE = json.loads((FIXTURES / "decisions-page.json").read_text(encoding="utf-8"))
HITS = PAGE["hits"]["hits"]


def test_decision_from_hit():
    decision = Decision.from_hit(HITS[0])
    assert decision.decision_id == "aaaa1111-0000-0000-0000-000000000001"
    assert decision.issue_id == "HEL-2023-000048"
    assert decision.meeting_date == "2023-01-03"  # 2023-01-03 02:00 in Helsinki
    assert decision.organization == "Tonttipäällikkö"
    assert decision.sector == "Kaupunkiympäristön toimiala"
    assert decision.url.startswith("https://paatokset.hel.fi/fi/asia/hel-2023-000048?paatos=")
    # The en dash in "2382073&#8211;0" counts; diary and phone numbers do not.
    assert decision.business_ids == ("2382073-0", "0118647-6")
    assert decision.invalid_business_ids == ()


def test_invalid_ids_are_kept_apart():
    decision = Decision.from_hit(HITS[1])
    assert decision.business_ids == ()
    assert decision.invalid_business_ids == ("6386280-2",)
    assert decision.sector == ""
    assert mentions(decision) == []


def test_mentions_one_row_per_id():
    rows = [m.as_row() for m in mentions(Decision.from_hit(HITS[0]))]
    assert [r["business_id"] for r in rows] == ["2382073-0", "0118647-6"]
    assert {r["issue_id"] for r in rows} == {"HEL-2023-000048"}


def test_mentions_can_exclude_ids():
    decision = Decision.from_hit(HITS[0])
    assert [m.business_id for m in mentions(decision, exclude=frozenset({"0118647-6"}))] == ["2382073-0"]


def test_html_to_text():
    assert html_to_text("<p>a&nbsp;b</p><p>c</p>") == "\na b\nc"
    assert html_to_text("") == ""


def test_build_query():
    from datetime import date

    query = build_query(text="y-tunnus", business_id="2382073-0", since=date(2025, 1, 1))
    phrases = [m["multi_match"]["query"] for m in query["bool"]["must"]]
    assert phrases == ["y-tunnus", "2382073-0"]
    date_range = query["bool"]["filter"][1]["range"]["meeting_date"]
    assert date_range["gte"] == "2025-01-01"
    assert "lte" not in date_range
    assert build_query(text=None)["bool"]["must"] == [{"match_all": {}}]


def paged_handler(requests):
    """Serve HITS two at a time, honouring search_after like Elasticsearch."""

    def handler(request):
        body = json.loads(request.content)
        requests.append(body)
        start = 0
        if "search_after" in body:
            start = next(i for i, h in enumerate(HITS) if h["sort"] == body["search_after"]) + 1
        page = HITS[start : start + body["size"]]
        return httpx.Response(200, json={"hits": {"total": {"value": 3}, "hits": page}})

    return handler


def test_paging_and_duplicates():
    requests = []
    client = DecisionsClient(
        transport=httpx.MockTransport(paged_handler(requests)), min_interval=0, page_size=2
    )
    decisions = list(client.search(build_query()))
    assert [d.issue_id for d in decisions] == ["HEL-2023-000048", "HEL-2014-010861"]
    assert client.total == 3
    assert len(requests) == 2
    assert requests[1]["search_after"] == HITS[1]["sort"]
    assert all(r["sort"][0] == {"meeting_date": "desc"} for r in requests)


def test_limit():
    requests = []
    client = DecisionsClient(
        transport=httpx.MockTransport(paged_handler(requests)), min_interval=0, page_size=50
    )
    assert len(list(client.search(build_query(), limit=1))) == 1
    assert requests[0]["size"] == 1


def test_decisions_command(tmp_path, monkeypatch):
    requests = []
    real_client = DecisionsClient

    def fake_client(**kwargs):
        return real_client(transport=httpx.MockTransport(paged_handler(requests)), **kwargs)

    monkeypatch.setattr(cli, "DecisionsClient", fake_client)
    out = tmp_path / "mentions.csv"
    assert cli.main(["decisions", "--since", "2023-01-01", "-o", str(out), "--interval", "0"]) == 0
    with open(out, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["business_id"] for r in rows] == ["2382073-0", "0118647-6"]

    # The city's own ID is left out of mention rows unless asked for.
    monkeypatch.setattr(cli, "CITY_OF_HELSINKI", "0118647-6")
    assert cli.main(["decisions", "-o", str(out), "--interval", "0"]) == 0
    with open(out, encoding="utf-8", newline="") as handle:
        assert [r["business_id"] for r in csv.DictReader(handle)] == ["2382073-0"]
    assert cli.main(["decisions", "--include-city", "-o", str(out), "--interval", "0"]) == 0
    with open(out, encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 2

    out = tmp_path / "decisions.csv"
    assert cli.main(["decisions", "--per", "decision", "-o", str(out), "--interval", "0"]) == 0
    with open(out, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["invalid_business_ids"] for r in rows] == ["", "6386280-2"]

    # An invalid Business ID is refused before any request.
    assert cli.main(["decisions", "--business-id", "6386280-2"]) == 2
