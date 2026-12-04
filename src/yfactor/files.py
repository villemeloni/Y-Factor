"""Reading Business IDs from files and writing company records."""

from __future__ import annotations

import csv
import sys
from collections.abc import Iterable
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from typing import Any

from .businessid import find_all
from .models import Company


def read_ids_from_csv(path: Path, column: str | None = None) -> list[str]:
    """Read Business IDs from a CSV file.

    The delimiter (``,`` ``;`` or tab) is sniffed. Line endings may be
    \\n, \\r\\n or the old-Mac \\r. Text that is not UTF-8 is decoded as
    Latin-1, so that broken files still yield their IDs.

    With ``column``, the IDs are taken from that column; without it, every
    cell is scanned for valid IDs.
    """
    text = _read_text(path)
    dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    rows = list(csv.reader(StringIO(text, newline=""), dialect))
    if not rows:
        return []
    if column is None:
        return find_all("\n".join(" ".join(row) for row in rows))
    header = [h.strip() for h in rows[0]]
    if column not in header:
        raise KeyError(f"column {column!r} not in {header}")
    index = header.index(column)
    return [row[index].strip() for row in rows[1:] if len(row) > index and row[index].strip()]


def read_ids_from_text(path: Path) -> list[str]:
    """Find every valid Business ID in a text file."""
    return find_all(_read_text(path))


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def write_csv(companies: Iterable[Company], path: Path | None) -> int:
    """Write company records as UTF-8 CSV (to stdout when ``path`` is None)."""
    return write_rows((c.as_row() for c in companies), Company.columns(), path)


def write_parquet(companies: Iterable[Company], path: Path) -> int:
    """Write company records as Parquet. Needs the ``parquet`` extra (pyarrow)."""
    return write_rows((c.as_row() for c in companies), Company.columns(), path, types={"found": "bool"})


def write_rows(
    rows: Iterable[dict[str, Any]],
    columns: list[str],
    path: Path | None,
    *,
    types: dict[str, str] | None = None,
) -> int:
    """Write rows to CSV or, for a ``.parquet`` path, Parquet. Returns the row count.

    ``types`` gives Parquet types ("bool", "int", "float") by column; the rest is text.
    With no path, CSV goes to stdout.
    """
    if path and path.suffix.lower() == ".parquet":
        return _write_parquet(list(rows), columns, path, types or {})
    target = open(path, "w", newline="", encoding="utf-8") if path else nullcontext(sys.stdout)  # noqa: SIM115
    with target as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        count = 0
        for row in rows:
            writer.writerow(row)
            count += 1
        return count


def _write_parquet(rows: list[dict[str, Any]], columns: list[str], path: Path, types: dict[str, str]) -> int:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise SystemExit("Parquet output needs pyarrow: pip install 'y-factor[parquet]'") from exc
    arrow_types = {"bool": pa.bool_(), "int": pa.int64(), "float": pa.float64()}
    schema = pa.schema([(name, arrow_types.get(types.get(name, ""), pa.string())) for name in columns])
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)
    return len(rows)
