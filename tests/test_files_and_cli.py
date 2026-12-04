import csv
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest

from yfactor import cli, ytj
from yfactor.files import read_ids_from_csv, write_csv, write_parquet
from yfactor.models import Company

LEGACY_CSV = Path(__file__).parent.parent / "Villen" / "ahjo-output-20-clean-test.csv"


def test_reads_the_2015_csv():
    # 18 rows; old-Mac \r line endings, ';' delimiter and broken encoding.
    ids = read_ids_from_csv(LEGACY_CSV, column="y-tunnus")
    assert len(ids) == 18
    assert ids[0] == "0118647-6"
    assert "6386280-2" in ids  # read as is; validated later


def test_scanning_every_cell_skips_invalid_ids():
    ids = read_ids_from_csv(LEGACY_CSV)
    assert "6386280-2" not in ids
    assert len(ids) == len(set(ids)) == 15


def test_unknown_column():
    with pytest.raises(KeyError):
        read_ids_from_csv(LEGACY_CSV, column="nope")


def test_write_csv_and_parquet(tmp_path, ytj_payload):
    companies = [
        Company.from_ytj(ytj_payload["2427671-4"]["companies"][0]),
        Company.not_found("0201256-6"),
    ]
    assert write_csv(companies, tmp_path / "out.csv") == 2
    with open(tmp_path / "out.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["business_id"] for r in rows] == ["2427671-4", "0201256-6"]
    assert rows[0]["care_of"] == "c/o Is.tsto Westertråhle"

    assert write_parquet(companies, tmp_path / "out.parquet") == 2
    table = pq.read_table(tmp_path / "out.parquet")
    assert table.column_names == Company.columns()
    assert table.column("found").to_pylist() == [True, False]


def test_check_command(capsys):
    assert cli.main(["check", "0118647-6", "6386280-2"]) == 1
    out = capsys.readouterr().out
    assert "0118647-6\tvalid" in out
    assert "6386280-2\tinvalid" in out


def test_lookup_command(tmp_path, monkeypatch, ytj_payload, capsys):
    def handler(request):
        business_id = request.url.params["businessId"]
        return httpx.Response(200, json=ytj_payload.get(business_id, {"companies": []}))

    real_client = ytj.YTJClient

    def fake_client(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(cli, "YTJClient", fake_client)
    output = tmp_path / "companies.csv"
    code = cli.main(
        ["lookup", "--csv", str(LEGACY_CSV), "--column", "y-tunnus", "-o", str(output), "--interval", "0"]
    )
    assert code == 0
    with open(output, encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 15  # 18 rows, 2 duplicates, 1 invalid
    assert sum(r["found"] == "True" for r in rows) == 3
    assert "skipping" in capsys.readouterr().err


def test_lookup_needs_input(capsys):
    assert cli.main(["lookup"]) == 2
