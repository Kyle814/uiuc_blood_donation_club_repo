"""Database connection and initialisation helpers."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "db" / "schema.sql"
REFERENCE_PATH = ROOT / "db" / "reference_data.sql"
DEFAULT_DB_PATH = Path(os.environ.get("BDC_DB_PATH", ROOT / "data" / "bdc.sqlite"))


def connect(path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a connection with foreign keys enforced and dict-like rows."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create all tables/views and load reference data."""
    conn.executescript(SCHEMA_PATH.read_text())
    conn.executescript(REFERENCE_PATH.read_text())
    conn.commit()


def create_database(path: str | Path = DEFAULT_DB_PATH, overwrite: bool = False) -> sqlite3.Connection:
    if str(path) != ":memory:" and Path(path).exists():
        if not overwrite:
            raise FileExistsError(f"{path} already exists (use overwrite=True)")
        Path(path).unlink()
    conn = connect(path)
    init_schema(conn)
    return conn
