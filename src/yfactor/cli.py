"""Command line interface: ``yfactor``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .businessid import InvalidBusinessId, normalize
from .files import read_ids_from_csv, read_ids_from_text, write_csv, write_parquet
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


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
