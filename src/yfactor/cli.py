"""Command line interface: ``yfactor``."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .businessid import InvalidBusinessId, normalize
from .decisions import (
    CITY_OF_HELSINKI,
    DECISION_COLUMNS,
    DecisionsClient,
    Mention,
    build_query,
    decision_row,
    mentions,
)
from .files import read_ids_from_csv, read_ids_from_text, write_csv, write_parquet, write_rows
from .purchases import CITIES, Purchase, SupplierTotal, by_supplier, collect, parse_years
from .ytj import YTJClient


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.func(args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yfactor",
        description="Explore Finnish open data through Business IDs (Y-tunnus).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(required=True, metavar="COMMAND")

    check = sub.add_parser("check", help="validate Business IDs")
    check.add_argument("ids", nargs="+", metavar="ID")
    check.set_defaults(func=_check)

    extract = sub.add_parser("extract", help="find Business IDs in text or CSV files")
    extract.add_argument("files", nargs="+", type=Path, metavar="FILE")
    extract.set_defaults(func=_extract)

    lookup = sub.add_parser("lookup", help="fetch company data from YTJ (PRH open data)")
    lookup.add_argument("ids", nargs="*", metavar="ID")
    lookup.add_argument("--csv", type=Path, help="read IDs from this CSV file")
    lookup.add_argument("--column", help="CSV column holding the IDs (default: scan every cell)")
    lookup.add_argument("-o", "--output", type=Path, help="output .csv or .parquet (default: CSV to stdout)")
    lookup.add_argument("--lang", choices=["fi", "sv", "en"], default="fi", help="language of descriptions")
    lookup.add_argument("--cache-dir", type=Path, help="keep raw API responses here and reuse them")
    lookup.add_argument("--interval", type=float, default=0.25, help="seconds between requests")
    lookup.set_defaults(func=_lookup)

    decisions = sub.add_parser(
        "decisions",
        help="find Business IDs in City of Helsinki decisions (paatokset.hel.fi, 2017-)",
        description=(
            "Search City of Helsinki decisions and list the Business IDs in them. "
            "Uses the search service behind paatokset.hel.fi, which is not a published API: "
            "keep the pace slow and check its terms before publishing the data."
        ),
    )
    decisions.add_argument(
        "--text",
        help="phrase the decision must contain (default: y-tunnus, or none with --business-id)",
    )
    decisions.add_argument("--business-id", help="only decisions that mention this Business ID")
    decisions.add_argument("--since", type=date.fromisoformat, help="meeting date from (YYYY-MM-DD)")
    decisions.add_argument("--until", type=date.fromisoformat, help="meeting date until (YYYY-MM-DD)")
    decisions.add_argument("--limit", type=int, help="stop after this many decisions")
    decisions.add_argument(
        "--include-city",
        action="store_true",
        help="keep the City of Helsinki's own Business ID (0201256-6) in mention rows",
    )
    decisions.add_argument(
        "--per",
        choices=["mention", "decision"],
        default="mention",
        help="one row per Business ID in a decision (default) or one row per decision",
    )
    decisions.add_argument(
        "-o", "--output", type=Path, help="output .csv or .parquet (default: CSV to stdout)"
    )
    decisions.add_argument("--interval", type=float, default=1.0, help="seconds between requests")
    decisions.set_defaults(func=_decisions)

    purchases = sub.add_parser(
        "purchases",
        help="purchases of Helsinki, Espoo and Vantaa by supplier (avoindata.fi)",
        description=(
            "Download the cities' purchase invoice data from avoindata.fi and sum it by month, "
            "supplier, organisation unit and account (or by year and supplier with --per supplier). "
            "Rows without a valid Business ID are summed without a supplier name."
        ),
    )
    purchases.add_argument(
        "--year", action="append", required=True, help="year or range, e.g. 2025 or 2023-2025; repeatable"
    )
    purchases.add_argument(
        "--city", action="append", choices=sorted(CITIES), help="city (repeatable; default: all)"
    )
    purchases.add_argument(
        "--per",
        choices=["month", "supplier"],
        default="month",
        help="one row per city/month/supplier/unit/account (default) or per city/year/supplier",
    )
    purchases.add_argument(
        "--include-internal", action="store_true", help="keep the city's purchases from itself"
    )
    purchases.add_argument(
        "--cache-dir", type=Path, default=Path("data/raw/purchases"), help="where downloaded files are kept"
    )
    purchases.add_argument("--refresh", action="store_true", help="download the files again")
    purchases.add_argument(
        "-o", "--output", type=Path, help="output .csv or .parquet (default: CSV to stdout)"
    )
    purchases.set_defaults(func=_purchases)
    return parser


def _check(args: argparse.Namespace) -> int:
    failures = 0
    for value in args.ids:
        try:
            print(f"{normalize(value)}\tvalid")
        except InvalidBusinessId as exc:
            print(f"{value}\tinvalid: {exc}")
            failures += 1
    return 1 if failures else 0


def _extract(args: argparse.Namespace) -> int:
    for path in args.files:
        reader = read_ids_from_csv if path.suffix.lower() == ".csv" else read_ids_from_text
        for business_id in reader(path):
            print(business_id)
    return 0


def _lookup(args: argparse.Namespace) -> int:
    if bool(args.ids) == bool(args.csv):
        print("give either IDs or --csv", file=sys.stderr)
        return 2
    raw_ids = read_ids_from_csv(args.csv, args.column) if args.csv else args.ids
    ids: list[str] = []
    for value in raw_ids:
        try:
            ids.append(normalize(value))
        except InvalidBusinessId as exc:
            print(f"skipping {exc}", file=sys.stderr)
    with YTJClient(cache_dir=args.cache_dir, min_interval=args.interval) as client:
        companies = client.fetch_many(ids, lang=args.lang)
        if args.output and args.output.suffix.lower() == ".parquet":
            count = write_parquet(companies, args.output)
        else:
            count = write_csv(companies, args.output)
    if args.output:
        print(f"wrote {count} companies to {args.output}", file=sys.stderr)
    return 0


def _decisions(args: argparse.Namespace) -> int:
    business_id = None
    if args.business_id:
        try:
            business_id = normalize(args.business_id)
        except InvalidBusinessId as exc:
            print(exc, file=sys.stderr)
            return 2
    text = args.text if args.text is not None else (None if business_id else "y-tunnus")
    query = build_query(text=text or None, business_id=business_id, since=args.since, until=args.until)
    with DecisionsClient(min_interval=args.interval) as client:
        found = client.search(query, limit=args.limit)
        if args.per == "decision":
            count = write_rows((decision_row(d) for d in found), DECISION_COLUMNS, args.output)
        else:
            exclude = frozenset() if args.include_city else frozenset({CITY_OF_HELSINKI})
            rows = (m.as_row() for d in found for m in mentions(d, exclude=exclude))
            count = write_rows(rows, Mention.columns(), args.output)
        total = client.total
    if args.output:
        print(f"wrote {count} rows to {args.output} ({total} matching decisions)", file=sys.stderr)
    return 0


def _purchases(args: argparse.Namespace) -> int:
    try:
        years = parse_years(args.year)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    cities = args.city or sorted(CITIES)
    found = collect(
        cities, years, args.cache_dir, include_internal=args.include_internal, refresh=args.refresh
    )
    if args.per == "supplier":
        rows = [t.as_row() for t in by_supplier(found)]
        columns = SupplierTotal.columns()
    else:
        rows = [p.as_row() for p in found]
        columns = Purchase.columns()
    count = write_rows(rows, columns, args.output, types={"amount_eur": "float", "lines": "int"})
    total = sum(r["amount_eur"] for r in rows)
    print(f"{count} rows, {total:,.2f} EUR in total", file=sys.stderr)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
