import sqlite3

import pytest

PII_COLUMNS = {"first_name", "last_name", "email", "phone", "date_of_birth"}


def tables(conn, kind="table"):
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%'", (kind,))]


def columns(conn, name):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({name})")}


def test_pii_only_in_donor_pii(empty_db):
    for t in tables(empty_db):
        if t != "donor_pii":
            assert not (columns(empty_db, t) & PII_COLUMNS), f"PII column found in {t}"


def test_views_are_pii_free(empty_db):
    for v in tables(empty_db, "view"):
        assert not (columns(empty_db, v) & PII_COLUMNS), f"PII column exposed by view {v}"


def test_every_table_has_primary_key(empty_db):
    for t in tables(empty_db):
        pk = [r for r in empty_db.execute(f"PRAGMA table_info({t})") if r[5]]
        assert pk, f"{t} has no primary key"


def test_lookup_values_are_not_repeated_as_text(empty_db):
    """3NF: categorical attributes are FKs to lookup tables, not free text."""
    fk_targets = {}
    for t in tables(empty_db):
        for fk in empty_db.execute(f"PRAGMA foreign_key_list({t})"):
            fk_targets.setdefault(t, set()).add(fk[2])
    assert {"blood_type", "affiliation"} <= fk_targets["donor"]
    assert {"donor", "drive", "donation_type", "appointment_status"} <= fk_targets["appointment"]
    assert {"academic_term", "location", "partner_org"} <= fk_targets["drive"]
    # donation reaches donor/date/type via appointment only (no transitive copies)
    assert columns(empty_db, "donation") == {"donation_id", "appointment_id", "units_collected", "collected_at"}


def test_foreign_keys_enforced(empty_db):
    with pytest.raises(sqlite3.IntegrityError):
        empty_db.execute("INSERT INTO donor (donor_code, affiliation_id, registered_on) VALUES ('D-X', 99, '2026-01-01')")


def test_check_constraints(empty_db):
    with pytest.raises(sqlite3.IntegrityError):
        empty_db.execute("INSERT INTO blood_type (abo_group, rh_factor) VALUES ('C','+')")
    with pytest.raises(sqlite3.IntegrityError):
        empty_db.execute("INSERT INTO academic_term (name,start_date,end_date) VALUES ('Bad','2026-05-01','2026-01-01')")


def test_demo_data_scale(demo_db):
    assert demo_db.execute("SELECT COUNT(*) FROM donor").fetchone()[0] >= 500
    assert demo_db.execute("SELECT COUNT(*) FROM donation").fetchone()[0] > 300
    assert demo_db.execute("PRAGMA foreign_key_check").fetchall() == []
