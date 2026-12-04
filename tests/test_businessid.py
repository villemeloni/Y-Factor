import pytest

from yfactor.businessid import InvalidBusinessId, check_digit, find_all, is_valid, normalize


@pytest.mark.parametrize(
    "business_id",
    ["0118647-6", "2017518-2", "2427673-0", "0201256-6", "0116297-6"],
)
def test_valid_ids(business_id):
    assert is_valid(business_id)


def test_wrong_check_digit():
    # Appears in a 2014 Helsinki decision; the check digit should be 4.
    assert not is_valid("6386280-2")
    assert check_digit("6386280") == 4


def test_remainder_one_has_no_valid_id():
    body = next(f"{n:07d}" for n in range(10_000_000) if check_digit(f"{n:07d}") is None)
    assert all(not is_valid(f"{body}-{d}") for d in range(10))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" 0118647-6 ", "0118647-6"),
        ("118647-6", "0118647-6"),  # old six-digit form
        ("01186476", "0118647-6"),  # no hyphen
        ("FI01186476", "0118647-6"),  # VAT number
        ("fi01186476", "0118647-6"),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "0118647-7", "12345678-9", "0118647-66"])
def test_normalize_rejects(raw):
    with pytest.raises(InvalidBusinessId):
        normalize(raw)


def test_find_all_in_text():
    text = (
        "Kioskipaikan vuokraaminen Heading Oy:lle (0761641-4) ajalle 27.4.-30.9.2015. "
        "Diaari hel-2015-001461. Puhelin 040-1234567. Toistuu: 0761641-4. "
        "Virheellinen 6386280-2, toinen yritys 2382073-0."
    )
    assert find_all(text) == ["0761641-4", "2382073-0"]
    assert find_all(text, include_invalid=True) == ["0761641-4", "6386280-2", "2382073-0"]


def test_find_all_ignores_longer_numbers():
    assert find_all("tilinumero 12345678-90 ja 10118647-6") == []
