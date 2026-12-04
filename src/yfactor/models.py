"""Flat company records built from YTJ open data (API v3) responses."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any, Literal

Lang = Literal["fi", "sv", "en"]

# YTJ language codes in "descriptions" and "postOffices".
_LANG_CODE = {"fi": "1", "sv": "2", "en": "3"}

# Code lists STATUS3 and REK_KDI, from /v3/description?code=...
_STATUS = {
    "1": {"fi": "Vireillä", "sv": "Anhängig", "en": "Pending"},
    "2": {"fi": "Voimassa", "sv": "Giltig", "en": "Valid"},
    "5": {
        "fi": "Yritystunnus poistettu käytöstä",
        "sv": "FO-nummer avregistrerat",
        "en": "Business ID withdrawn",
    },
}
_TRADE_REGISTER_STATUS = {
    "0": {"fi": "Rekisteröimätön", "sv": "Oregistrerad", "en": "Unregistered"},
    "1": {"fi": "Rekisterissä", "sv": "Registrerad", "en": "Registered"},
    "2": {"fi": "Poistettu rekisteristä", "sv": "Avförd ur registret", "en": "Removed from register"},
    "3": {
        "fi": "Ei rekisteröity perustaminen",
        "sv": "Bildandet ej registrerat",
        "en": "Formation not registered",
    },
    "4": {"fi": "Lakannut", "sv": "Upphört", "en": "Ceased"},
}
_PO_BOX = {"fi": "PL", "sv": "PB", "en": "P.O. Box"}

STREET_ADDRESS = 1
POSTAL_ADDRESS = 2


@dataclass(frozen=True)
class Company:
    """One row of company data. ``found`` is False when YTJ had no record."""

    business_id: str
    found: bool = False
    name: str = ""
    company_form: str = ""
    main_business_line_code: str = ""
    main_business_line: str = ""
    status: str = ""
    trade_register_status: str = ""
    registration_date: str = ""
    end_date: str = ""
    street_address: str = ""
    street_postcode: str = ""
    street_city: str = ""
    postal_address: str = ""
    postal_postcode: str = ""
    postal_city: str = ""
    care_of: str = ""
    website: str = ""
    last_modified: str = ""

    @classmethod
    def columns(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    def as_row(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def not_found(cls, business_id: str) -> Company:
        return cls(business_id=business_id, found=False)

    @classmethod
    def from_ytj(cls, data: dict[str, Any], lang: Lang = "fi") -> Company:
        """Build a record from one item of the ``companies`` list."""
        street = _address(data, STREET_ADDRESS)
        postal = _address(data, POSTAL_ADDRESS)
        line = data.get("mainBusinessLine") or {}
        return cls(
            business_id=data["businessId"]["value"],
            found=True,
            name=_current_name(data.get("names") or []),
            company_form=_current_description(data.get("companyForms") or [], lang),
            main_business_line_code=line.get("type", ""),
            main_business_line=_description(line.get("descriptions") or [], lang),
            status=_label(_STATUS, data.get("status"), lang),
            trade_register_status=_label(_TRADE_REGISTER_STATUS, data.get("tradeRegisterStatus"), lang),
            registration_date=data.get("registrationDate") or "",
            end_date=data.get("endDate") or "",
            street_address=_street_line(street, lang) if street else "",
            street_postcode=(street or {}).get("postCode", ""),
            street_city=_city(street, lang) if street else "",
            postal_address=_street_line(postal, lang) if postal else "",
            postal_postcode=(postal or {}).get("postCode", ""),
            postal_city=_city(postal, lang) if postal else "",
            care_of=((street or {}).get("co") or (postal or {}).get("co") or "").strip(),
            website=(data.get("website") or {}).get("url", ""),
            last_modified=data.get("lastModified") or "",
        )


def _label(table: dict[str, dict[str, str]], code: str | None, lang: Lang) -> str:
    if code is None:
        return ""
    return table.get(str(code), {}).get(lang, str(code))


def _description(descriptions: list[dict[str, Any]], lang: Lang) -> str:
    wanted = _LANG_CODE[lang]
    for item in descriptions:
        if item.get("languageCode") == wanted:
            return item.get("description", "")
    return descriptions[0].get("description", "") if descriptions else ""


def _current_description(entries: list[dict[str, Any]], lang: Lang) -> str:
    current = [e for e in entries if e.get("version") == 1] or entries
    return _description(current[0].get("descriptions") or [], lang) if current else ""


def _current_name(names: list[dict[str, Any]]) -> str:
    """The company name proper (type 1), current version first."""

    def rank(n: dict[str, Any]) -> tuple[int, int, int]:
        return (n.get("type") != "1", n.get("endDate") is not None, n.get("version") or 99)

    return min(names, key=rank)["name"] if names else ""


def _address(data: dict[str, Any], kind: int) -> dict[str, Any] | None:
    for address in data.get("addresses") or []:
        if address.get("type") == kind:
            return address
    return None


def _street_line(address: dict[str, Any], lang: Lang) -> str:
    parts = [
        address.get("street", ""),
        address.get("buildingNumber", ""),
        address.get("entrance", ""),
        f"{address.get('apartmentNumber', '')}{address.get('apartmentIdSuffix', '')}",
    ]
    line = " ".join(p.strip() for p in parts if p and p.strip())
    box = (address.get("postOfficeBox") or "").strip()
    if box:
        box_text = f"{_PO_BOX[lang]} {box}"
        line = f"{line}, {box_text}" if line else box_text
    return line


def _city(address: dict[str, Any], lang: Lang) -> str:
    offices = address.get("postOffices") or []
    wanted = _LANG_CODE[lang]
    for office in offices:
        if office.get("languageCode") == wanted:
            return office.get("city", "")
    # English has no city names of its own: use the Finnish one.
    for office in offices:
        if office.get("languageCode") == _LANG_CODE["fi"]:
            return office.get("city", "")
    return offices[0].get("city", "") if offices else ""
