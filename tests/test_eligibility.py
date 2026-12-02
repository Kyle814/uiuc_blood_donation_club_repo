from datetime import date, timedelta

import pytest

from bdc.queries import donor_eligibility


def add_donor(conn, did, dob="2004-03-10", active=1, registered="2024-01-01"):
    conn.execute("INSERT INTO donor (donor_id, donor_code, blood_type_id, affiliation_id, registered_on, is_active) "
                 "VALUES (?,?,1,1,?,?)", (did, f"D-{did:05d}", registered, active))
    conn.execute("INSERT INTO donor_pii VALUES (?,?,?,?,?,?)", (did, "A", "B", f"d{did}@example.edu", None, dob))


def add_club_donation(conn, did, on, dtype=1, units=1.0):
    conn.execute("INSERT OR IGNORE INTO academic_term (term_id,name,start_date,end_date) VALUES (1,'T','2020-01-01','2030-01-01')")
    drive_id = conn.execute("SELECT drive_id FROM drive WHERE drive_date=?", (on,)).fetchone()
    if drive_id is None:
        cur = conn.execute("INSERT INTO drive (term_id,location_id,partner_id,drive_date,start_time,end_time,goal_units) "
                           "VALUES (1,1,1,?,'10:00','16:00',30)", (on,))
        drive_id = cur.lastrowid
    else:
        drive_id = drive_id[0]
    cur = conn.execute("INSERT INTO appointment (donor_id,drive_id,donation_type_id,slot_time,status_id,booked_on) "
                       "VALUES (?,?,?,'11:00',2,?)", (did, drive_id, dtype, on))
    conn.execute("INSERT INTO donation (appointment_id, units_collected) VALUES (?,?)", (cur.lastrowid, units))


def status(conn, did, as_of):
    df = donor_eligibility(conn, as_of).set_index("donor_id")
    return df.loc[did, "eligibility_status"], df.loc[did, "next_eligible_date"]


def d(s, days=0):
    return (date.fromisoformat(s) + timedelta(days=days)).isoformat()


def test_never_donated_is_eligible(empty_db):
    add_donor(empty_db, 1)
    assert status(empty_db, 1, "2026-01-01")[0] == "Eligible"


@pytest.mark.parametrize("dtype,interval", [(1, 56), (2, 112), (3, 7), (4, 28)])
def test_interval_by_donation_type(empty_db, dtype, interval):
    add_donor(empty_db, 1)
    add_club_donation(empty_db, 1, "2026-02-02", dtype)
    s, nxt = status(empty_db, 1, d("2026-02-02", interval - 1))
    assert s == "Not yet eligible" and nxt == d("2026-02-02", interval)
    assert status(empty_db, 1, d("2026-02-02", interval))[0] == "Eligible"


def test_longest_outstanding_interval_wins(empty_db):
    """Power Red on day 0 then platelets on day 20: still blocked until day 112."""
    add_donor(empty_db, 1)
    add_club_donation(empty_db, 1, "2026-01-05", 2)
    empty_db.execute("INSERT INTO external_donation (donor_id,donation_type_id,donation_date) VALUES (1,3,?)", (d("2026-01-05", 20),))
    assert status(empty_db, 1, d("2026-01-05", 60)) == ("Not yet eligible", d("2026-01-05", 112))


def test_external_donation_counts(empty_db):
    add_donor(empty_db, 1)
    empty_db.execute("INSERT INTO external_donation (donor_id,donation_type_id,donation_date) VALUES (1,1,'2026-03-01')")
    assert status(empty_db, 1, "2026-03-20")[0] == "Not yet eligible"
    assert status(empty_db, 1, d("2026-03-01", 56))[0] == "Eligible"


def test_temporary_deferral(empty_db):
    add_donor(empty_db, 1)
    empty_db.execute("INSERT INTO deferral (donor_id,deferral_reason_id,start_date,end_date) VALUES (1,2,'2026-04-01','2026-06-30')")
    assert status(empty_db, 1, "2026-03-31")[0] == "Eligible"      # deferral not started yet
    assert status(empty_db, 1, "2026-05-01") == ("Not yet eligible", "2026-06-30")
    assert status(empty_db, 1, "2026-06-30")[0] == "Eligible"


def test_permanent_deferral(empty_db):
    add_donor(empty_db, 1)
    empty_db.execute("INSERT INTO deferral (donor_id,deferral_reason_id,start_date,end_date) VALUES (1,7,'2025-01-01',NULL)")
    assert status(empty_db, 1, "2030-01-01")[0] == "Permanently deferred"


def test_minimum_age(empty_db):
    add_donor(empty_db, 1, dob="2010-06-15")
    assert status(empty_db, 1, "2027-06-14") == ("Not yet eligible", "2027-06-15")
    assert status(empty_db, 1, "2027-06-15")[0] == "Eligible"


def test_inactive_and_unregistered(empty_db):
    add_donor(empty_db, 1, active=0)
    add_donor(empty_db, 2, registered="2026-09-01")
    df = donor_eligibility(empty_db, "2026-08-01")
    assert df.set_index("donor_id").loc[1, "eligibility_status"] == "Inactive"
    assert 2 not in df.donor_id.values


def test_eligibility_output_has_no_pii(demo_db):
    cols = set(donor_eligibility(demo_db, "2026-12-01").columns)
    assert not cols & {"first_name", "last_name", "email", "phone", "date_of_birth", "age"}


def test_simulated_donations_respect_rules(demo_db):
    """Every club donation in the demo data happened when the donor was eligible."""
    bad = demo_db.execute("""
        SELECT a.appointment_id FROM donation dn
        JOIN appointment a ON a.appointment_id = dn.appointment_id
        JOIN drive dr ON dr.drive_id = a.drive_id
        WHERE EXISTS (SELECT 1 FROM v_donation_history h JOIN donation_type t USING (donation_type_id)
                      WHERE h.donor_id = a.donor_id AND h.donation_date < dr.drive_date
                        AND date(h.donation_date, '+' || t.min_interval_days || ' days') > dr.drive_date)
           OR EXISTS (SELECT 1 FROM deferral f WHERE f.donor_id = a.donor_id AND f.start_date < dr.drive_date
                        AND (f.end_date IS NULL OR f.end_date > dr.drive_date))
    """).fetchall()
    assert bad == []
