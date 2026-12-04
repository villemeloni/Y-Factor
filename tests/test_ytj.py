import httpx
import pytest

from yfactor.ytj import YTJClient, YTJError

EMPTY = {"totalResults": 0, "companies": []}


def make_client(handler, **kwargs):
    sleeps: list[float] = []
    client = YTJClient(transport=httpx.MockTransport(handler), min_interval=0, sleep=sleeps.append, **kwargs)
    return client, sleeps


def test_fetch_found_and_not_found(ytj_payload):
    def handler(request):
        business_id = request.url.params["businessId"]
        return httpx.Response(200, json=ytj_payload.get(business_id, EMPTY))

    client, _ = make_client(handler)
    companies = list(client.fetch_many(["0118647-6", "0201256-6", "118647-6"]))
    assert [c.business_id for c in companies] == ["0118647-6", "0201256-6"]  # duplicate dropped
    assert [c.found for c in companies] == [True, False]


def test_retries_on_429(ytj_payload):
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": "3"}),
            httpx.Response(503),
            httpx.Response(200, json=ytj_payload["0118647-6"]),
        ]
    )
    client, sleeps = make_client(lambda request: next(responses))
    assert client.fetch("0118647-6").name == "Oy Kampintalo"
    assert sleeps == [3.0, 2]


def test_gives_up(ytj_payload):
    client, _ = make_client(lambda request: httpx.Response(500), max_retries=2)
    with pytest.raises(YTJError):
        client.fetch("0118647-6")


def test_bad_request_is_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(400, json={"message": "bad"})

    client, _ = make_client(handler)
    with pytest.raises(YTJError):
        client.fetch("0118647-6")
    assert len(calls) == 1


def test_cache(tmp_path, ytj_payload):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=ytj_payload["0118647-6"])

    client, _ = make_client(handler, cache_dir=tmp_path)
    first = client.fetch("0118647-6")
    second = client.fetch("0118647-6")
    assert first == second
    assert len(calls) == 1
    assert (tmp_path / "0118647-6.json").exists()
