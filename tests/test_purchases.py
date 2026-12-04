"""Purchases: small made-up files in each city's format."""

import csv
import io
from datetime import datetime

import httpx
import openpyxl
import pytest

from yfactor import cli
from yfactor.purchases import (
    CITIES,
    by_supplier,
    collect,
    header_mapping,
    helsinki_monthly_resources,
    parse_amount,
    parse_month,
    parse_years,
    purchases_from_totals,
    read_file,
    resources_from_package,
    select,
    summarise,
)

HELSINKI_NEW = (
    '"Vuosi";"Kausi";"Tositenumero";"Toimiala + nimi";"Kumppaniyhtiö + nimi";"Y Tunnus";'
    '"Toimittaja nro";"Toimittaja nimi 1";"Hkik Tiliryhmä nimi8";"Pääkirjatili nimi";"Toteuma Yht (ULV)"\n'
    '"2026";"202610";"1";"1100 Tarkastusvirasto";"N/A";"1712792-1";"1";"Lindström Oy";'
    '"Vuokrakulut";"Työvaatevuokrat";"3,04"\n'
    '"2026";"202610";"2";"1100 Tarkastusvirasto";"N/A";"1712792-1";"1";"Lindström Oy";'
    '"Vuokrakulut";"Työvaatevuokrat";"1 000,00"\n'
    '"2026";"202610";"3";"1400 Kasvatus";"N/A";"0201256-6";"2";"Palvelukeskus";'
    '"Palvelut";"Ravitsemus";"500,00"\n'
    '"2026";"202610";"4";"1400 Kasvatus";"N/A";"";"3";"Matti Meikäläinen";'
    '"Palvelut";"Tulkkaus";"-20,50"\n'
)
HELSINKI_OLD = (
    "id,hallintokunta,hallintokunta_id,toimittajaryhma_id,toimittajaryhma,toimittaja_id,toimittaja,"
    "toimittaja_ytunnus,tiliryhma_id,tiliryhma,tili_id,tili,summa,date\n"
    '201406-0,Yleishallinto,1000,Z000,Kotimainen,1,ELISA OYJ,0116510-6,243,"Posti- ja telepalvelut",'
    "437700,Tele- ja puhelinpalvelut,127.82,2014-06\n"
)
ESPOO_2022_CSV = (
    "Kuntanumero; Ostajan Y-tunnus; Tulosyksikön tai toimialan nimi; Osasto; Kirjauspäivä; "
    "Tiliryhmän nimi; Tili; Tilin selite;Toimittaja; Toimittajan Y-tunnus; "
    "EUR-määrä kahdella decimaalilla ja edessä –merkki jos negatiivinen; Kokonaissumma euroina; Kausi\n"
    "049;0101263-6;Tilapalvelut;Kaupunkiympäristö;15032022;Palvelujen ostot;438000;Siivous;"
    "HSY;2274241-9;100,50;124,62;03-22\n"
)


def write_xlsx(path, rows):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    return path


@pytest.fixture
def espoo_xlsx(tmp_path):
    return write_xlsx(
        tmp_path / "espoo.xlsx",
        [
            ["Kuntakoodi", "Tulosyksikön_tai_toimialan_nimi", "Osasto", "Tiliryhmän_nimi", "Tilin_selite",
             "Kausi", "Kirjauspäivä", "Toimittaja", "Toimittajan_Y_tunnus", "Nettosumma_euroina",
             "Kokonaissumma_euroina"],
            ["049", "Lukiot", "Kasvun ja oppimisen toimiala", "Aineet", "Elintarvikkeet", "01-25", "01012025",
             "HOK-Elanto Liiketoiminta Oy", "1837957-3", 181.58, 207],
            ["049", "Lukiot", "Kasvun ja oppimisen toimiala", "Aineet", "Elintarvikkeet", "01-25", "31012025",
             "HOK-Elanto Liiketoiminta Oy", "1837957-3", 18.42, 21],
        ],
    )  # fmt: skip


@pytest.fixture
def vantaa_xlsx(tmp_path):
    return write_xlsx(
        tmp_path / "vantaa.xlsx",
        [
            ["Yritys", "Tulosalue", "Kustannuspaikka", "Kirjauspäivämäärä", "Tosite", "Tiliryhmä",
             "Tilin nimi", "Tilinumero", "Toimittaja", "Y-tunnus", "Euroa", "Tilaus", "Kumppaniyhtiö"],
            ["Vantaan kaupunki", "Kaupunkiympäristö", 1, datetime(2026, 1, 1), 2, "MUUT TOIMINTAKULUT",
             "Vuokrat", 482000, "Erikoissijoitusrahasto Aktia", "2920506-9", 44266.82, 3, 9060],
            ["Vantaan kaupunki", "Kasvatus ja oppiminen", 1, datetime(2026, 1, 30), 2, "AINEET",
             "Elintarvikkeet", 452000, "K-Market Kivistö", "3250504-6", "PE", 3001, 1],
        ],
    )  # fmt: skip


def test_parse_amount():
    assert parse_amount("3,04") == 3.04
    assert parse_amount("1 000,00") == 1000.0
    assert parse_amount("1.234,56") == 1234.56
    assert parse_amount("–20,50") == -20.5
    assert parse_amount(12) == 12.0
    assert parse_amount(None) == 0.0
    with pytest.raises(ValueError):
        parse_amount("PE")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("202610", "2026-10"),
        ("2014-06", "2014-06"),
        ("01-25", "2025-01"),
        (" 1-22", "2022-01"),
        ("31012025", "2025-01"),
        (datetime(2026, 1, 30), "2026-01"),
        ("2026-01-30", "2026-01"),
        ("30.1.2026", "2026-01"),
    ],
)
def test_parse_month(value, expected):
    assert parse_month(value) == expected


def test_parse_years():
    assert parse_years(["2025", "2021-2023"]) == {2021, 2022, 2023, 2025}
    with pytest.raises(ValueError):
        parse_years(["last year"])


def test_header_mapping_requires_every_field():
    with pytest.raises(ValueError, match="business_id"):
        header_mapping(["Toimittaja", "Euroa"])


def test_helsinki_current_format(tmp_path):
    path = tmp_path / "helsingin-ostot-2026-10.csv"
    path.write_text(HELSINKI_NEW, encoding="utf-8")
    totals = summarise(CITIES["helsinki"], read_file(path), years={2026})
    purchases = purchases_from_totals(totals)
    by_id = {p.business_id: p for p in purchases}
    assert set(by_id) == {"1712792-1", ""}  # the city's own ID is left out
    lindstrom = by_id["1712792-1"]
    assert (lindstrom.month, lindstrom.amount_eur, lindstrom.lines) == ("2026-10", 1003.04, 2)
    assert lindstrom.unit == "1100 Tarkastusvirasto"
    assert lindstrom.account_group == "Vuokrakulut"
    assert by_id[""].supplier == ""  # no Business ID, no name: it may be a person


def test_helsinki_internal_kept_on_request(tmp_path):
    path = tmp_path / "h.csv"
    path.write_text(HELSINKI_NEW, encoding="utf-8")
    totals = summarise(CITIES["helsinki"], read_file(path), years={2026}, include_internal=True)
    assert "0201256-6" in {p.business_id for p in purchases_from_totals(totals)}


def test_helsinki_old_format(tmp_path):
    path = tmp_path / "helsingin-ostot-2014-06.csv"
    path.write_text(HELSINKI_OLD, encoding="utf-8")
    [purchase] = purchases_from_totals(summarise(CITIES["helsinki"], read_file(path), years={2014}))
    assert (purchase.month, purchase.supplier, purchase.amount_eur) == ("2014-06", "ELISA OYJ", 127.82)
    assert purchase.unit == "Yleishallinto"
    assert purchase.account == "Tele- ja puhelinpalvelut"


def test_years_filter(tmp_path):
    path = tmp_path / "h.csv"
    path.write_text(HELSINKI_OLD, encoding="utf-8")
    assert summarise(CITIES["helsinki"], read_file(path), years={2015}) == {}


def test_espoo_xlsx(espoo_xlsx):
    [purchase] = purchases_from_totals(summarise(CITIES["espoo"], read_file(espoo_xlsx), years={2025}))
    assert purchase.month == "2025-01"
    assert purchase.amount_eur == 200.0  # net, not the total with VAT
    assert purchase.unit == "Kasvun ja oppimisen toimiala"
    assert purchase.lines == 2


def test_espoo_2022_csv_cp1252(tmp_path):
    path = tmp_path / "espoo_2022.csv"
    path.write_bytes(ESPOO_2022_CSV.encode("cp1252"))
    [purchase] = purchases_from_totals(summarise(CITIES["espoo"], read_file(path), years={2022}))
    assert purchase.business_id == "2274241-9"
    assert purchase.amount_eur == 100.5
    assert purchase.month == "2022-03"
    assert purchase.unit == "Kaupunkiympäristö"


def test_vantaa_xlsx_skips_unreadable_amounts(vantaa_xlsx):
    skipped = []
    totals = summarise(CITIES["vantaa"], read_file(vantaa_xlsx), years={2026}, skipped=skipped)
    [purchase] = purchases_from_totals(totals)
    assert (purchase.business_id, purchase.amount_eur, purchase.month) == ("2920506-9", 44266.82, "2026-01")
    assert len(skipped) == 1


def test_by_supplier_uses_latest_name(tmp_path):
    rows = [
        {"business_id": "1712792-1", "supplier": "LINDSTRÖM OY", "unit": "a", "account_group": "g",
         "account": "x", "amount": "10", "period": "202501"},
        {"business_id": "1712792-1", "supplier": "Lindström Oy", "unit": "b", "account_group": "g",
         "account": "x", "amount": "5", "period": "202503"},
    ]  # fmt: skip
    [total] = by_supplier(purchases_from_totals(summarise(CITIES["helsinki"], rows, years={2025})))
    assert (total.year, total.supplier, total.amount_eur, total.lines) == ("2025", "Lindström Oy", 15.0, 2)


def test_resources():
    package = {
        "resources": [
            {"name": "2025", "url": "https://x/Ostolaskudata_2025.xlsx"},
            {"name": "2022, osa 1", "url": "https://x/Espoo_2022_osa1.csv"},
            {"name": "Ostolaskut 2026 (tammi-elokuu)", "url": "https://x/Vantaan ostolaskut 1-7_2026.xlsx"},
            {"name": "Kuvaus", "url": "https://x/kuvaus.pdf"},
        ]
    }
    resources = resources_from_package(CITIES["espoo"], package)
    assert [r.years for r in resources] == [(2025,), (2022,), (2026,)]
    assert [r.name for r in select(resources, {2022})] == ["2022, osa 1"]
    assert resources[2].filename == "Vantaan_ostolaskut_1-7_2026.xlsx"

    index = '<a href="helsingin-ostot-2012-01.csv">x</a> <a href="helsingin-ostot-2026-10.csv">x</a>'
    index += '<a href="helsingin-ostot-all-from-2017.csv">x</a>'
    monthly = helsinki_monthly_resources("https://h/ostot/", index)
    assert [(r.name, r.years) for r in monthly] == [("2012-01", (2012,)), ("2026-10", (2026,))]
    assert monthly[1].url == "https://h/ostot/helsingin-ostot-2026-10.csv"


@pytest.fixture
def mock_sources(espoo_xlsx, vantaa_xlsx):
    packages = {
        "helsingin-kaupungin-ostot": [{"name": "kk", "url": "https://h.example/ostot/"}],
        "espoon-kaupungin-ostot": [{"name": "2025", "url": "https://e.example/Ostolaskudata_2025.xlsx"}],
        "vantaan-kaupungin-ostot": [{"name": "Ostolaskut 2026", "url": "https://v.example/v%202026.xlsx"}],
    }
    files = {
        "https://h.example/ostot/": b'<a href="helsingin-ostot-2026-10.csv">',
        "https://h.example/ostot/helsingin-ostot-2026-10.csv": HELSINKI_NEW.encode(),
        "https://e.example/Ostolaskudata_2025.xlsx": espoo_xlsx.read_bytes(),
        "https://v.example/v%202026.xlsx": vantaa_xlsx.read_bytes(),
    }
    requested = []

    def handler(request):
        url = str(request.url)
        requested.append(url)
        if "package_show" in url:
            dataset = request.url.params["id"]
            return httpx.Response(200, json={"success": True, "result": {"resources": packages[dataset]}})
        if url in files:
            return httpx.Response(200, content=files[url])
        return httpx.Response(404)

    return httpx.MockTransport(handler), requested


def test_collect(tmp_path, mock_sources):
    transport, requested = mock_sources
    messages = []
    purchases = collect(
        ["helsinki", "espoo", "vantaa"], {2025, 2026}, tmp_path / "cache", transport=transport,
        log=messages.append,
    )  # fmt: skip
    assert {p.city for p in purchases} == {"helsinki", "espoo", "vantaa"}
    assert (tmp_path / "cache" / "vantaa" / "v_202026.xlsx").exists()
    assert any("skipped 1 rows" in m for m in messages)

    # Downloaded files are reused.
    downloads = len([u for u in requested if "package_show" not in u])
    collect(["espoo"], {2025}, tmp_path / "cache", transport=transport, log=messages.append)
    assert len([u for u in requested if "package_show" not in u]) == downloads


def test_purchases_command(tmp_path, monkeypatch, mock_sources):
    transport, _ = mock_sources
    real_collect = collect

    def fake_collect(*args, **kwargs):
        return real_collect(*args, transport=transport, log=lambda m: None, **kwargs)

    monkeypatch.setattr(cli, "collect", fake_collect)
    out = tmp_path / "suppliers.csv"
    args = ["purchases", "--year", "2026", "--city", "vantaa", "--per", "supplier"]
    assert cli.main([*args, "--cache-dir", str(tmp_path / "c"), "-o", str(out)]) == 0
    rows = list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8"))))
    assert [(r["year"], r["business_id"], r["amount_eur"]) for r in rows] == [
        ("2026", "2920506-9", "44266.82")
    ]

    out = tmp_path / "purchases.parquet"
    assert cli.main(["purchases", "--year", "2025", "--cache-dir", str(tmp_path / "c"), "-o", str(out)]) == 0
    import pyarrow.parquet as pq

    table = pq.read_table(out)
    assert str(table.schema.field("amount_eur").type) == "double"
    assert set(table.column("city").to_pylist()) == {"espoo"}

    assert cli.main(["purchases", "--year", "soon"]) == 2
