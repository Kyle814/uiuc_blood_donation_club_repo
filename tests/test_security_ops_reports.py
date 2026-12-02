import io
import zipfile

import pytest

from bdc import ops, reports, security
from bdc.queries import donor_eligibility, kpi_summary
from bdc.synthetic import generate
from tests.conftest import TODAY


# ------------------------------------------------------------------ security
def test_passwords_are_hashed(empty_db):
    row = empty_db.execute("SELECT password_hash FROM app_user WHERE username='admin'").fetchone()
    assert row[0] != "admin-pw" and len(row[0]) == 64


def test_authentication(empty_db):
    assert security.authenticate(empty_db, "officer", "officer-pw").role == "officer"
    assert security.authenticate(empty_db, "officer", "wrong") is None
    assert security.authenticate(empty_db, "nobody", "x") is None


def test_viewer_cannot_read_pii(empty_db, users):
    generate(empty_db, n_donors=50, today=TODAY, seed=1)
    with pytest.raises(security.PermissionDenied):
        security.get_donor_pii(empty_db, users["viewer"], "D-00001", "curious")
    with pytest.raises(security.PermissionDenied):
        security.export_contact_list(empty_db, users["viewer"], [1, 2], "curious")


def test_pii_access_is_logged_and_needs_purpose(empty_db, users):
    generate(empty_db, n_donors=50, today=TODAY, seed=1)
    with pytest.raises(ValueError):
        security.get_donor_pii(empty_db, users["officer"], "D-00001", "  ")
    pii = security.get_donor_pii(empty_db, users["officer"], "D-00001", "update phone")
    assert pii["email"].endswith("@example.edu")
    log = empty_db.execute("SELECT action, purpose FROM pii_access_log").fetchall()
    assert [tuple(r) for r in log] == [("VIEW", "update phone")]


def test_export_only_includes_consenting_donors(empty_db, users):
    generate(empty_db, n_donors=80, today=TODAY, seed=2)
    ids = [r[0] for r in empty_db.execute("SELECT donor_id FROM donor")]
    rows = security.export_contact_list(empty_db, users["officer"], ids, "drive reminder")
    consenting = empty_db.execute("SELECT COUNT(*) FROM donor WHERE consent_to_contact=1 AND is_active=1").fetchone()[0]
    assert len(rows) == consenting < len(ids)


def test_erasure_keeps_anonymous_counts(empty_db, users):
    generate(empty_db, n_donors=80, today=TODAY, seed=3)
    before = kpi_summary(empty_db, "2023-01-01", "2026-12-31", TODAY)
    with pytest.raises(security.PermissionDenied):
        security.erase_donor(empty_db, users["officer"], "D-00005", "request")
    assert security.erase_donor(empty_db, users["admin"], "D-00005", "request")
    assert empty_db.execute("SELECT COUNT(*) FROM donor_pii WHERE donor_id=5").fetchone()[0] == 0
    after = kpi_summary(empty_db, "2023-01-01", "2026-12-31", TODAY)
    assert after["units_collected"] == before["units_collected"]


# ------------------------------------------------------------------ operations
def _upcoming_drive(conn):
    return conn.execute("SELECT drive_id, drive_date FROM drive WHERE drive_date > ? ORDER BY drive_date",
                        (TODAY.isoformat(),)).fetchone()


def test_register_book_and_donate(empty_db, users):
    generate(empty_db, n_donors=60, today=TODAY, seed=4)
    officer = users["officer"]
    code = ops.register_donor(empty_db, officer, first_name="Test", last_name="Person", email="tp@example.edu",
                              date_of_birth="2003-05-05", affiliation="Student", blood_type="O-",
                              consent_to_contact=True, registered_on=TODAY.isoformat())
    drive_id, drive_date = _upcoming_drive(empty_db)
    aid = ops.book_appointment(empty_db, officer, donor_code=code, drive_id=drive_id,
                               donation_type="Whole Blood", slot_time="12:00")
    with pytest.raises(ValueError, match="already has an appointment"):
        ops.book_appointment(empty_db, officer, donor_code=code, drive_id=drive_id,
                             donation_type="Whole Blood", slot_time="12:30")
    ops.record_outcome(empty_db, officer, appointment_id=aid, outcome="Donated")
    with pytest.raises(ValueError, match="already closed"):
        ops.record_outcome(empty_db, officer, appointment_id=aid, outcome="No-show")
    e = donor_eligibility(empty_db, drive_date).set_index("donor_code").loc[code]
    assert e.eligibility_status == "Not yet eligible" and e.lifetime_donations == 1


def test_booking_rejects_ineligible_donor(empty_db, users):
    generate(empty_db, n_donors=200, today=TODAY, seed=5)
    drive_id, drive_date = _upcoming_drive(empty_db)
    elig = donor_eligibility(empty_db, drive_date)
    booked = {r[0] for r in empty_db.execute("SELECT donor_id FROM appointment WHERE drive_id=?", (drive_id,))}
    blocked = elig[(elig.eligibility_status != "Eligible") & ~elig.donor_id.isin(booked)].donor_code.iloc[0]
    with pytest.raises(ValueError, match="not eligible"):
        ops.book_appointment(empty_db, users["officer"], donor_code=blocked, drive_id=drive_id,
                             donation_type="Whole Blood", slot_time="12:00")


def test_viewer_is_read_only(empty_db, users):
    with pytest.raises(security.PermissionDenied):
        ops.register_donor(empty_db, users["viewer"], first_name="a", last_name="b", email="a@b.c",
                           date_of_birth="2000-01-01", affiliation="Student")


def test_deferral_outcome_sets_clear_date(empty_db, users):
    generate(empty_db, n_donors=60, today=TODAY, seed=6)
    aid = empty_db.execute("""SELECT a.appointment_id FROM appointment a JOIN appointment_status s USING (status_id)
                              WHERE s.name='Scheduled' LIMIT 1""").fetchone()[0]
    ops.record_outcome(empty_db, users["officer"], appointment_id=aid, outcome="Deferred", deferral_reason="Low hemoglobin")
    row = empty_db.execute("SELECT start_date, end_date FROM deferral WHERE appointment_id=?", (aid,)).fetchone()
    assert row["end_date"] > row["start_date"]


# ------------------------------------------------------------------ reports
def test_term_report_is_pii_free(demo_db):
    blob = reports.term_report_zip(demo_db, "Fall 2026", TODAY)
    emails = [r[0] for r in demo_db.execute("SELECT email FROM donor_pii")]
    lasts = {r[0] for r in demo_db.execute("SELECT last_name FROM donor_pii")}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert len(z.namelist()) == 5
        text = " ".join(z.read(n).decode() for n in z.namelist())
    assert not any(e in text for e in emails)
    assert not any(f" {ln} " in text for ln in lasts)
    assert "Units collected" in text


def test_kpis_reconcile_with_raw_tables(demo_db):
    k = kpi_summary(demo_db, "2023-01-01", "2026-12-31", TODAY)
    raw_units = demo_db.execute("""SELECT SUM(units_collected) FROM donation dn JOIN appointment a USING (appointment_id)
                                   JOIN drive d USING (drive_id) WHERE d.drive_date <= ?""", (TODAY.isoformat(),)).fetchone()[0]
    assert k["units_collected"] == raw_units
    assert k["registered_donors"] >= 500
