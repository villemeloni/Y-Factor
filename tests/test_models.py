from yfactor.models import Company


def test_postal_address_only(ytj_payload):
    company = Company.from_ytj(ytj_payload["0118647-6"]["companies"][0])
    assert company.found
    assert company.name == "Oy Kampintalo"  # not the earlier name "Oy Kampinkatu 2"
    assert company.company_form == "Keskinäinen kiinteistöosakeyhtiö"
    assert company.main_business_line_code == "68203"
    assert company.status == "Voimassa"
    assert company.trade_register_status == "Rekisterissä"
    assert company.street_address == ""
    assert company.postal_address == "PL 52"
    assert company.postal_postcode == "00101"
    assert company.postal_city == "HELSINKI"
    assert company.care_of == "c/o Newsec PAM Finland"


def test_street_and_postal_address(ytj_payload):
    company = Company.from_ytj(ytj_payload["2427671-4"]["companies"][0])
    assert company.street_address == "Vilhonvuorenkatu 12 B"
    assert company.street_postcode == "00500"
    assert company.street_city == "HELSINKI"
    assert company.postal_address == "Vilhonvuorenkatu 12 B"


def test_ceased_company(ytj_payload):
    company = Company.from_ytj(ytj_payload["2017518-2"]["companies"][0])
    assert company.name == "Koulutuskeskus Kallvik Oy"
    assert company.trade_register_status == "Lakannut"
    assert company.end_date == "2014-01-01"
    assert company.street_address == company.postal_address == ""


def test_languages(ytj_payload):
    raw = ytj_payload["0118647-6"]["companies"][0]
    sv = Company.from_ytj(raw, "sv")
    en = Company.from_ytj(raw, "en")
    assert sv.postal_city == "HELSINGFORS"
    assert sv.postal_address == "PB 52"
    assert en.postal_city == "HELSINKI"
    assert en.status == "Valid"
    assert en.main_business_line.startswith("Rental and operating")


def test_rows_have_every_column():
    row = Company.not_found("0201256-6").as_row()
    assert list(row) == Company.columns()
    assert row["found"] is False
