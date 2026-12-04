"""Finnish Business ID (Y-tunnus) handling.

A Business ID has seven digits, a hyphen and a check digit, e.g. ``0118647-6``.
The check digit is computed with the weights 7, 9, 10, 5, 8, 4, 2:
the remainder of the weighted sum modulo 11 gives the check digit
(0 -> 0, 1 -> no valid ID, otherwise 11 - remainder).
"""

from __future__ import annotations

import re

WEIGHTS = (7, 9, 10, 5, 8, 4, 2)

# Old IDs may have been written with six digits ("123456-7"); a leading
# zero makes them current. VAT numbers ("FI01186476") carry the same digits.
_LOOSE = re.compile(r"^(?:FI)?\s*(\d{6,7})-?(\d)$", re.IGNORECASE)

# For free text, only the canonical form is accepted, so that dates,
# diary numbers and phone numbers are not picked up.
_IN_TEXT = re.compile(r"(?<![\d-])(\d{7})-(\d)(?![\d-])")


class InvalidBusinessId(ValueError):
    """Raised when a string is not a valid Finnish Business ID."""


def check_digit(digits: str) -> int | None:
    """Return the check digit for seven digits, or None if none exists."""
    if len(digits) != 7 or not digits.isdigit():
        raise ValueError(f"expected seven digits, got {digits!r}")
    remainder = sum(int(d) * w for d, w in zip(digits, WEIGHTS, strict=True)) % 11
    if remainder == 0:
        return 0
    if remainder == 1:
        return None
    return 11 - remainder


def is_valid(business_id: str) -> bool:
    """True if ``business_id`` is in canonical form and its check digit matches."""
    match = re.fullmatch(r"(\d{7})-(\d)", business_id)
    if not match:
        return False
    return check_digit(match.group(1)) == int(match.group(2))


def normalize(value: str) -> str:
    """Return the canonical ``NNNNNNN-N`` form of a Business ID.

    Accepts surrounding whitespace, six-digit legacy IDs, a missing hyphen
    and the ``FI`` VAT prefix. Raises InvalidBusinessId if the result
    does not pass the checksum.
    """
    match = _LOOSE.match(value.strip())
    if not match:
        raise InvalidBusinessId(f"not a Business ID: {value!r}")
    body, check = match.groups()
    candidate = f"{body.zfill(7)}-{check}"
    if not is_valid(candidate):
        raise InvalidBusinessId(f"check digit does not match: {value!r}")
    return candidate


def find_all(text: str, *, include_invalid: bool = False) -> list[str]:
    """Find Business IDs in free text, in order of appearance, without duplicates.

    IDs whose check digit does not match are left out unless
    ``include_invalid`` is set.
    """
    found: list[str] = []
    for match in _IN_TEXT.finditer(text):
        candidate = f"{match.group(1)}-{match.group(2)}"
        if candidate in found:
            continue
        if include_invalid or is_valid(candidate):
            found.append(candidate)
    return found
