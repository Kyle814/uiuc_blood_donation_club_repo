"""Write operations used by the dashboard's data-entry page.

Each function validates business rules before writing so the database
cannot drift into states the eligibility logic doesn't expect.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from .queries import donor_eligibility
from .security import PermissionDenied, User


def _require_edit(user: User) -> None:
    if not user.can_edit:
        raise PermissionDenied(f"role '{user.role}' is read-only")


def _lookup(conn, table: str, key: str, name: str) -> int:
    row = conn.execute(f"SELECT {key} FROM {table} WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise ValueError(f"unknown {table} {name!r}")
    return row[0]


def next_donor_code(conn: sqlite3.Connection) -> str:
    n = conn.execute("SELECT COALESCE(MAX(donor_id),0) + 1 FROM donor").fetchone()[0]
    return f"D-{n:05d}"


def register_donor(
    conn: sqlite3.Connection,
    user: User,
    *,
    first_name: str,
    last_name: str,
    email: str,
    date_of_birth: str,
    affiliation: str,
    phone: str | None = None,
    blood_type: str | None = None,
    consent_to_contact: bool = False,
    registered_on: str | None = None,
) -> str:
    _require_edit(user)
    if not (first_name.strip() and last_name.strip() and "@" in email):
        raise ValueError("first name, last name and a valid email are required")
    dob = date.fromisoformat(date_of_birth)
    if dob > date.today() - timedelta(days=365 * 16):
        raise ValueError("donor must be at least 16")
    bt_id = None
    if blood_type:
        abo, rh = blood_type[:-1], blood_type[-1]
        row = conn.execute("SELECT blood_type_id FROM blood_type WHERE abo_group=? AND rh_factor=?", (abo, rh)).fetchone()
        if row is None:
            raise ValueError(f"unknown blood type {blood_type!r}")
        bt_id = row[0]
    code = next_donor_code(conn)
    with conn:
        cur = conn.execute(
            """INSERT INTO donor (donor_code, blood_type_id, affiliation_id, registered_on, consent_to_contact)
               VALUES (?,?,?,?,?)""",
            (code, bt_id, _lookup(conn, "affiliation", "affiliation_id", affiliation),
             registered_on or date.today().isoformat(), int(consent_to_contact)),
        )
        conn.execute(
            """INSERT INTO donor_pii (donor_id, first_name, last_name, email, phone, date_of_birth)
               VALUES (?,?,?,?,?,?)""",
            (cur.lastrowid, first_name.strip(), last_name.strip(), email.strip().lower(), phone, dob.isoformat()),
        )
        conn.execute(
            "INSERT INTO pii_access_log (user_id, donor_id, action, purpose) VALUES (?,?,?,?)",
            (user.user_id, cur.lastrowid, "EDIT", "Donor registration"),
        )
    return code


def book_appointment(
    conn: sqlite3.Connection, user: User, *, donor_code: str, drive_id: int,
    donation_type: str, slot_time: str, booked_on: str | None = None,
) -> int:
    _require_edit(user)
    drive = conn.execute("SELECT drive_date, start_time, end_time FROM drive WHERE drive_id=?", (drive_id,)).fetchone()
    if drive is None:
        raise ValueError("unknown drive")
    if not (drive["start_time"] <= slot_time < drive["end_time"]):
        raise ValueError("slot is outside drive hours")
    elig = donor_eligibility(conn, drive["drive_date"])
    row = elig.loc[elig.donor_code == donor_code]
    if row.empty:
        raise ValueError("unknown donor (or registered after the drive date)")
    if conn.execute("SELECT 1 FROM appointment WHERE donor_id=? AND drive_id=?",
                    (int(row.iloc[0].donor_id), drive_id)).fetchone():
        raise ValueError(f"{donor_code} already has an appointment at this drive")
    if row.iloc[0].eligibility_status != "Eligible":
        r = row.iloc[0]
        raise ValueError(f"{donor_code} is not eligible on {drive['drive_date']}: {r.eligibility_status}"
                         + (f" until {r.next_eligible_date}" if r.next_eligible_date else ""))
    with conn:
        cur = conn.execute(
            """INSERT INTO appointment (donor_id, drive_id, donation_type_id, slot_time, status_id, booked_on)
               VALUES (?,?,?,?,?,?)""",
            (int(row.iloc[0].donor_id), drive_id,
             _lookup(conn, "donation_type", "donation_type_id", donation_type), slot_time,
             _lookup(conn, "appointment_status", "status_id", "Scheduled"),
             booked_on or date.today().isoformat()),
        )
    return cur.lastrowid


def record_outcome(
    conn: sqlite3.Connection, user: User, *, appointment_id: int, outcome: str,
    deferral_reason: str | None = None, collected_at: str | None = None,
) -> None:
    """outcome ∈ {'Donated','Deferred','No-show','Cancelled'}"""
    _require_edit(user)
    appt = conn.execute(
        """SELECT a.appointment_id, a.donor_id, a.donation_type_id, d.drive_date, s.name AS status
           FROM appointment a JOIN drive d ON d.drive_id = a.drive_id
           JOIN appointment_status s ON s.status_id = a.status_id WHERE a.appointment_id=?""",
        (appointment_id,),
    ).fetchone()
    if appt is None:
        raise ValueError("unknown appointment")
    if appt["status"] != "Scheduled":
        raise ValueError(f"appointment already closed ({appt['status']})")
    status = {"Donated": "Attended", "Deferred": "Attended", "No-show": "No-show", "Cancelled": "Cancelled"}.get(outcome)
    if status is None:
        raise ValueError(f"unknown outcome {outcome!r}")
    with conn:
        conn.execute("UPDATE appointment SET status_id=? WHERE appointment_id=?",
                     (_lookup(conn, "appointment_status", "status_id", status), appointment_id))
        if outcome == "Donated":
            units = conn.execute("SELECT units_per_donation FROM donation_type WHERE donation_type_id=?",
                                 (appt["donation_type_id"],)).fetchone()[0]
            conn.execute("INSERT INTO donation (appointment_id, units_collected, collected_at) VALUES (?,?,?)",
                         (appointment_id, units, collected_at))
        elif outcome == "Deferred":
            if not deferral_reason:
                raise ValueError("deferral reason required")
            r = conn.execute("SELECT deferral_reason_id, default_length_days, is_permanent FROM deferral_reason WHERE name=?",
                             (deferral_reason,)).fetchone()
            if r is None:
                raise ValueError(f"unknown deferral reason {deferral_reason!r}")
            start = appt["drive_date"]
            end = None if r["is_permanent"] or r["default_length_days"] is None else \
                (date.fromisoformat(start) + timedelta(days=r["default_length_days"])).isoformat()
            conn.execute(
                "INSERT INTO deferral (donor_id, deferral_reason_id, appointment_id, start_date, end_date) VALUES (?,?,?,?,?)",
                (appt["donor_id"], r["deferral_reason_id"], appointment_id, start, end),
            )
