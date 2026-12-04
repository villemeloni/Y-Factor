import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def ytj_payload():
    """Raw YTJ v3 responses by Business ID (recorded 2026-12-04)."""
    return {
        business_id: load_fixture(f"ytj-{business_id}.json")
        for business_id in ("0118647-6", "2427671-4", "2017518-2")
    }
