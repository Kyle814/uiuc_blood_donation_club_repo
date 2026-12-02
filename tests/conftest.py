import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bdc.db import create_database  # noqa: E402
from bdc.security import authenticate, create_user  # noqa: E402
from bdc.synthetic import generate  # noqa: E402

TODAY = date(2026, 12, 1)


@pytest.fixture
def empty_db():
    conn = create_database(":memory:")
    for role in ("viewer", "officer", "admin"):
        create_user(conn, role, f"{role}-pw", role)
    yield conn
    conn.close()


@pytest.fixture
def demo_db(empty_db):
    generate(empty_db, n_donors=520, today=TODAY, seed=7)
    return empty_db


@pytest.fixture
def users(empty_db):
    return {r: authenticate(empty_db, r, f"{r}-pw") for r in ("viewer", "officer", "admin")}
