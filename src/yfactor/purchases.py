"""Purchases of the cities of Helsinki, Espoo and Vantaa (open data, CC BY 4.0).

The cities publish their purchase invoices on avoindata.fi, each in its own
format: Helsinki as monthly CSV files of totals from 2012, Espoo and Vantaa as
yearly invoice-line files (XLSX, older Espoo years CSV). This module finds the
files through the avoindata.fi (CKAN) API, downloads them to a cache, reads
them by column name and sums them to one row per city, month, supplier,
organisation unit and account.

Amounts are as each city publishes them: Helsinki "Toteuma Yht (ULV)",
Espoo the net amount without VAT, Vantaa "Euroa".
"""

from __future__ import annotations

import csv
import re
import sys
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx

from .businessid import InvalidBusinessId, normalize
from .http import PoliteClient

CKAN_URL = "https://avoindata.suomi.fi/data/api/3/action"
NO_BUSINESS_ID = ""


@dataclass(frozen=True)
class City:
    key: str
    name: str
    dataset: str
    business_id: str  # the city itself: its internal purchases


CITIES = {
    "helsinki": City("helsinki", "Helsinki", "helsingin-kaupungin-ostot", "0201256-6"),
    "espoo": City("espoo", "Espoo", "espoon-kaupungin-ostot", "0101263-6"),
    "vantaa": City("vantaa", "Vantaa", "vantaan-kaupungin-ostot", "0124610-9"),
}

# Canonical field -> header names seen in the files, compared after _key().
# The first match in each list wins.
# Helsinki has two formats: lower-case names until 2018 ("toimittaja_ytunnus",
# "summa", "date") and the current one ("Y Tunnus", "Toteuma Yht (ULV)", "Kausi").
HEADERS: dict[str, list[str]] = {
    "business_id": [
        "y tunnus",
        "toimittaja ytunnus",
        "toimittajan y tunnus",
        "y-tunnus",
        "toimittajan y-tunnus",
    ],
    "supplier": ["toimittaja nimi 1", "toimittaja", "toimittajan nimi"],
    "unit": ["toimiala + nimi", "hallintokunta", "osasto", "tulosalue"],
    "account_group": ["hkik tiliryhmä nimi8", "tiliryhma", "tiliryhmän nimi", "tiliryhmä"],
    "account": ["pääkirjatili nimi", "tili", "tilin selite", "tilin nimi"],
    "amount": ["toteuma yht (ulv)", "summa", "nettosumma euroina", "euroa", "eur-määrä*"],
    "period": ["kausi", "date", "kirjauspäivä", "kirjauspäivämäärä"],
}


@dataclass(frozen=True)
class Purchase:
    """Purchases summed by city, month, supplier, unit and account."""

    city: str
    month: str
    business_id: str
    supplier: str
    unit: str
    account_group: str
    account: str
    amount_eur: float
    lines: int

    @classmethod
    def columns(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SupplierTotal:
    """Purchases summed by city, year and supplier."""

    city: str
    year: str
    business_id: str
    supplier: str
    amount_eur: float
    lines: int

    @classmethod
    def columns(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Resource:
    city: str
    name: str
    url: str
    years: tuple[int, ...]

    @property
    def filename(self) -> str:
        return re.sub(r"[^\w.-]+", "_", self.url.rsplit("/", 1)[-1])


# --- finding and downloading files ---------------------------------------------------------------


def list_resources(city: City, client: PoliteClient, files: httpx.Client) -> list[Resource]:
    """The city's purchase files listed on avoindata.fi.

    Helsinki lists a directory of monthly files there; the directory's index
    page is read for the file names.
    """
    result = client.get_json("/package_show", {"id": city.dataset})["result"]
    if city.key != "helsinki":
        return resources_from_package(city, result)
    found: list[Resource] = []
    for item in result.get("resources") or []:
        url = item.get("url") or ""
        if url.endswith("/"):
            response = files.get(url)
            response.raise_for_status()
            found.extend(helsinki_monthly_resources(url, response.text))
    return found


def helsinki_monthly_resources(index_url: str, index_html: str) -> list[Resource]:
    """Monthly files (helsingin-ostot-2026-1.csv, helsingin-ostot-2012-01.csv) in a directory index."""
    names = sorted(set(re.findall(r'href="(helsingin-ostot-(20\d\d)-(\d{1,2})\.csv)"', index_html)))
    return [
        Resource("helsinki", f"{year}-{int(month):02d}", index_url + name, (int(year),))
        for name, year, month in names
    ]


def resources_from_package(city: City, package: dict[str, Any]) -> list[Resource]:
    found = []
    for item in package.get("resources") or []:
        url = item.get("url") or ""
        name = item.get("name") or ""
        if not re.search(r"\.(csv|xlsx)$", url, re.IGNORECASE):
            continue
        match = re.search(r"\b(20\d\d)\b", name)
        if match:
            found.append(Resource(city.key, name, url, (int(match.group(1)),)))
    return found


def select(resources: Iterable[Resource], years: set[int]) -> list[Resource]:
    return [r for r in resources if set(r.years) & years]


def download(
    files: httpx.Client,
    url: str,
    target: Path,
    *,
    refresh: bool = False,
    log: Callable[[str], Any] | None = None,
) -> Path:
    """Download ``url`` to ``target`` unless it is already there."""
    if target.exists() and not refresh:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(4):
        try:
            with files.stream("GET", url) as response:
                response.raise_for_status()
                if log:
                    size = int(response.headers.get("Content-Length", 0)) // 1_000_000
                    log(f"downloading {url} ({size} MB)")
                with open(partial, "wb") as handle:
                    for chunk in response.iter_bytes(1 << 20):
                        handle.write(chunk)
            partial.replace(target)
            return target
        except (httpx.TransportError, httpx.HTTPStatusError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


# --- reading -------------------------------------------------------------------------------------


def read_file(path: Path) -> Iterator[dict[str, Any]]:
    """Rows of a purchase file as dicts with the canonical keys of HEADERS."""
    if path.suffix.lower() == ".xlsx":
        yield from _read_xlsx(path)
    else:
        yield from _read_csv(path)


def _read_xlsx(path: Path) -> Iterator[dict[str, Any]]:
    import openpyxl

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            mapping = None
            for row in rows:
                if mapping is None:
                    mapping = header_mapping([str(c) if c is not None else "" for c in row])
                    continue
                yield {key: row[index] if index < len(row) else None for key, index in mapping.items()}
    finally:
        workbook.close()


def _read_csv(path: Path) -> Iterator[dict[str, Any]]:
    with open(path, "rb") as raw:
        sample = raw.read(65536)
    encoding = "utf-8-sig"
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(sample) - 4:  # not just a character cut in half
            encoding = "cp1252"
    first_line = sample.split(b"\n", 1)[0].decode(encoding, errors="replace")
    delimiter = max(";,\t", key=first_line.count)
    with open(path, encoding=encoding, errors="replace", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        mapping = header_mapping(next(reader, []))
        for row in reader:
            if row:
                yield {key: row[index] if index < len(row) else None for key, index in mapping.items()}


def _key(header: str) -> str:
    return re.sub(r"\s+", " ", header.replace("_", " ")).strip().lower()


def header_mapping(header: list[str]) -> dict[str, int]:
    """Column index for each canonical field. Raises ValueError if one is missing."""
    keys = [_key(h) for h in header]
    mapping: dict[str, int] = {}
    for field_name, aliases in HEADERS.items():
        for alias in aliases:
            if alias.endswith("*"):
                index = next((i for i, k in enumerate(keys) if k.startswith(alias[:-1])), None)
            else:
                index = keys.index(alias) if alias in keys else None
            if index is not None:
                mapping[field_name] = index
                break
        else:
            raise ValueError(f"no column for {field_name!r} in {header}")
    return mapping


# --- normalising and summing ---------------------------------------------------------------------


def parse_amount(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    text = str(value).strip().replace("\xa0", "").replace(" ", "").replace("–", "-").replace("−", "-")
    if "," in text and "." in text:
        text = text.replace(".", "")  # 1.234,56
    return float(text.replace(",", "."))


def parse_month(value: Any) -> str:
    """'YYYY-MM' from the date formats the cities use."""
    if isinstance(value, datetime | date):
        return f"{value.year:04d}-{value.month:02d}"
    text = str(value or "").strip()
    if re.fullmatch(r"\d{6}", text):  # Helsinki: 202011
        return f"{text[:4]}-{text[4:]}"
    if match := re.fullmatch(r"(\d{1,2})-(\d{2})", text):  # Espoo: mm-yy or m-yy
        return f"20{match.group(2)}-{int(match.group(1)):02d}"
    if re.fullmatch(r"\d{8}", text):  # Espoo: ddmmyyyy
        return f"{text[4:]}-{text[2:4]}"
    if match := re.fullmatch(r"(\d{4})-(\d{2})(-\d{2}.*)?", text):
        return f"{match.group(1)}-{match.group(2)}"
    if match := re.fullmatch(r"\d{1,2}\.(\d{1,2})\.(\d{4})", text):
        return f"{match.group(2)}-{int(match.group(1)):02d}"
    raise ValueError(f"unknown date {value!r}")


def clean_business_id(value: Any) -> str:
    try:
        return normalize(str(value or ""))
    except InvalidBusinessId:
        return NO_BUSINESS_ID


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""


def summarise(
    city: City,
    rows: Iterable[dict[str, Any]],
    *,
    years: set[int],
    include_internal: bool = False,
    totals: dict[tuple[str, ...], list[float]] | None = None,
    skipped: list[dict[str, Any]] | None = None,
) -> dict[tuple[str, ...], list[float]]:
    """Add rows to ``totals``, keyed by (city, month, business_id, supplier, unit, group, account).

    Rows without a valid Business ID lose the supplier name, which may be a
    person's name, and are summed together. Rows whose amount or date cannot
    be read are left out and appended to ``skipped``.
    """
    totals = totals if totals is not None else defaultdict(lambda: [0.0, 0])
    for row in rows:
        try:
            month = parse_month(row["period"])
            amount = parse_amount(row["amount"])
        except ValueError:
            if skipped is not None:
                skipped.append(row)
            continue
        if int(month[:4]) not in years:
            continue
        business_id = clean_business_id(row["business_id"])
        if business_id == city.business_id and not include_internal:
            continue
        supplier = _text(row["supplier"]) if business_id else ""
        key = (
            city.key,
            month,
            business_id,
            supplier,
            _text(row["unit"]),
            _text(row["account_group"]),
            _text(row["account"]),
        )
        total = totals[key]
        total[0] += amount
        total[1] += 1
    return totals


def purchases_from_totals(totals: dict[tuple[str, ...], list[float]]) -> list[Purchase]:
    return [
        Purchase(*key, amount_eur=round(amount, 2), lines=int(lines))
        for key, (amount, lines) in sorted(totals.items())
    ]


def by_supplier(purchases: Iterable[Purchase]) -> list[SupplierTotal]:
    """Sum to one row per city, year and supplier; names: the most recent one."""
    sums: dict[tuple[str, str, str], list[Any]] = {}
    for p in purchases:
        key = (p.city, p.month[:4], p.business_id)
        entry = sums.setdefault(key, [p.supplier, p.month, 0.0, 0])
        if p.month >= entry[1]:
            entry[0], entry[1] = p.supplier, p.month
        entry[2] += p.amount_eur
        entry[3] += p.lines
    return [
        SupplierTotal(city, year, business_id, supplier, round(amount, 2), lines)
        for (city, year, business_id), (supplier, _, amount, lines) in sorted(sums.items())
    ]


def parse_years(values: Iterable[str]) -> set[int]:
    """'2025' and '2023-2025' to a set of years."""
    years: set[int] = set()
    for value in values:
        if match := re.fullmatch(r"(\d{4})-(\d{4})", value):
            years.update(range(int(match.group(1)), int(match.group(2)) + 1))
        elif re.fullmatch(r"\d{4}", value):
            years.add(int(value))
        else:
            raise ValueError(f"not a year or range of years: {value!r}")
    return years


def collect(
    cities: Iterable[str],
    years: set[int],
    cache_dir: Path,
    *,
    include_internal: bool = False,
    refresh: bool = False,
    transport: httpx.BaseTransport | None = None,
    log: Callable[[str], Any] = lambda message: print(message, file=sys.stderr),
) -> list[Purchase]:
    """Find, download, read and sum the purchases of the given cities and years."""
    totals: dict[tuple[str, ...], list[float]] = defaultdict(lambda: [0.0, 0])
    client = PoliteClient(CKAN_URL, min_interval=0.5, transport=transport)
    files = httpx.Client(transport=transport, timeout=120, follow_redirects=True)
    try:
        for key in cities:
            city = CITIES[key]
            resources = select(list_resources(city, client, files), years)
            if not resources:
                log(f"{city.name}: no files for {sorted(years)}")
            for resource in resources:
                target = cache_dir / city.key / resource.filename
                path = download(files, resource.url, target, refresh=refresh, log=log)
                log(f"{city.name}: reading {path.name}")
                skipped: list[dict[str, Any]] = []
                summarise(
                    city,
                    read_file(path),
                    years=years,
                    include_internal=include_internal,
                    totals=totals,
                    skipped=skipped,
                )
                if skipped:
                    log(f"{city.name}: skipped {len(skipped)} rows with an unreadable amount or date")
    finally:
        client.close()
        files.close()
    return purchases_from_totals(totals)
