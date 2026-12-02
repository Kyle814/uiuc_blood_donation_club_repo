"""PII-free analytical queries used by the dashboard and reports.

Every function takes an explicit ``as_of`` date (ISO string) so results are
reproducible and testable. None of the returned frames contain names,
emails, phone numbers or dates of birth.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

import pandas as pd

MIN_DONOR_AGE = 17  # 16 with parental consent in Illinois; handled off-system

# --------------------------------------------------------------------------- eligibility
ELIGIBILITY_SQL = f"""
WITH hist AS (
    SELECT h.donor_id, h.donation_date,
           date(h.donation_date, '+' || dt.min_interval_days || ' days') AS next_ok
    FROM v_donation_history h
    JOIN donation_type dt ON dt.donation_type_id = h.donation_type_id
    WHERE h.donation_date <= :as_of
),
don AS (
    SELECT donor_id,
           MAX(donation_date) AS last_donation,
           MAX(next_ok)       AS donation_clear_date,
           COUNT(*)           AS lifetime_donations,
           SUM(donation_date > date(:as_of, '-365 days')) AS donations_12mo
    FROM hist GROUP BY donor_id
),
defr AS (
    SELECT f.donor_id,
           MAX(r.is_permanent = 1 OR f.end_date IS NULL) AS permanent,
           MAX(f.end_date) AS deferral_clear_date
    FROM deferral f
    JOIN deferral_reason r ON r.deferral_reason_id = f.deferral_reason_id
    WHERE f.start_date <= :as_of
    GROUP BY f.donor_id
),
base AS (
    SELECT d.donor_id, d.donor_code, d.is_active, d.consent_to_contact,
           bt.abo_group || bt.rh_factor AS blood_type,
           a.name AS affiliation,
           d.registered_on,
           don.last_donation,
           COALESCE(don.lifetime_donations, 0) AS lifetime_donations,
           COALESCE(don.donations_12mo, 0)     AS donations_12mo,
           COALESCE(defr.permanent, 0)         AS permanently_deferred,
           -- age is computed from PII server-side; only the derived values leave this query
           CASE WHEN p.date_of_birth IS NULL THEN NULL
                ELSE CAST(strftime('%Y', :as_of) AS INT) - CAST(strftime('%Y', p.date_of_birth) AS INT)
                     - (strftime('%m-%d', :as_of) < strftime('%m-%d', p.date_of_birth)) END AS age,
           MAX(COALESCE(don.donation_clear_date, '0000-01-01'),
               COALESCE(defr.deferral_clear_date, '0000-01-01'),
               COALESCE(date(p.date_of_birth, '+{MIN_DONOR_AGE} years'), '0000-01-01')) AS next_eligible_date
    FROM donor d
    JOIN affiliation a        ON a.affiliation_id = d.affiliation_id
    LEFT JOIN blood_type bt   ON bt.blood_type_id = d.blood_type_id
    LEFT JOIN donor_pii p     ON p.donor_id = d.donor_id
    LEFT JOIN don             ON don.donor_id = d.donor_id
    LEFT JOIN defr            ON defr.donor_id = d.donor_id
    WHERE d.registered_on <= :as_of
)
SELECT donor_id, donor_code, blood_type, affiliation, registered_on,
       last_donation, lifetime_donations, donations_12mo, consent_to_contact,
       CASE WHEN age IS NULL THEN 'Unknown'
            WHEN age < 18 THEN '<18' WHEN age <= 22 THEN '18-22'
            WHEN age <= 30 THEN '23-30' WHEN age <= 50 THEN '31-50' ELSE '51+' END AS age_band,
       CASE WHEN is_active = 0           THEN 'Inactive'
            WHEN permanently_deferred = 1 THEN 'Permanently deferred'
            WHEN next_eligible_date <= :as_of THEN 'Eligible'
            ELSE 'Not yet eligible' END AS eligibility_status,
       CASE WHEN is_active = 1 AND permanently_deferred = 0 AND next_eligible_date > :as_of
            THEN next_eligible_date END AS next_eligible_date,
       CASE WHEN is_active = 1 AND permanently_deferred = 0 AND next_eligible_date > :as_of
            THEN CAST(julianday(next_eligible_date) - julianday(:as_of) AS INT) END AS days_until_eligible
FROM base
ORDER BY donor_code
"""


def _iso(d: str | date | None) -> str:
    if d is None:
        return date.today().isoformat()
    return d.isoformat() if isinstance(d, date) else d


def donor_eligibility(conn: sqlite3.Connection, as_of: str | date | None = None) -> pd.DataFrame:
    return pd.read_sql_query(ELIGIBILITY_SQL, conn, params={"as_of": _iso(as_of)})


def is_eligible(conn: sqlite3.Connection, donor_id: int, on: str | date) -> bool:
    df = donor_eligibility(conn, on)
    row = df.loc[df.donor_id == donor_id]
    return not row.empty and row.iloc[0].eligibility_status == "Eligible"


# --------------------------------------------------------------------------- lookups
def terms(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT term_id, name, start_date, end_date FROM academic_term ORDER BY start_date", conn)


def term_for_date(conn: sqlite3.Connection, on: str | date) -> pd.Series | None:
    df = pd.read_sql_query(
        "SELECT * FROM academic_term WHERE :d BETWEEN start_date AND end_date", conn, params={"d": _iso(on)}
    )
    return None if df.empty else df.iloc[0]


# --------------------------------------------------------------------------- KPIs
def kpi_summary(conn: sqlite3.Connection, start: str, end: str, as_of: str | date | None = None) -> dict:
    """Program KPIs for drives held between ``start`` and ``end`` (inclusive),
    counting only drives on or before ``as_of``."""
    as_of = _iso(as_of)
    end_eff = min(end, as_of)
    p = {"start": start, "end": end_eff, "as_of": as_of}

    drives = conn.execute(
        """SELECT COUNT(*) AS n, COALESCE(SUM(goal_units),0) AS goal,
                  COALESCE(SUM(units_collected),0) AS units, COALESCE(SUM(donations),0) AS donations,
                  COALESCE(SUM(expected),0) AS expected, COALESCE(SUM(attended),0) AS attended,
                  COALESCE(SUM(deferrals),0) AS deferrals
           FROM v_drive_summary WHERE drive_date BETWEEN :start AND :end""",
        p,
    ).fetchone()

    unique_donors = conn.execute(
        """SELECT COUNT(DISTINCT donor_id) FROM v_appointment_outcome
           WHERE outcome = 'Donated' AND drive_date BETWEEN :start AND :end""",
        p,
    ).fetchone()[0]

    first_time = conn.execute(
        """WITH firsts AS (SELECT donor_id, MIN(donation_date) AS first_date
                           FROM v_donation_history GROUP BY donor_id)
           SELECT COUNT(*) FROM firsts WHERE first_date BETWEEN :start AND :end""",
        p,
    ).fetchone()[0]

    new_registrations = conn.execute(
        "SELECT COUNT(*) FROM donor WHERE registered_on BETWEEN :start AND :end", p
    ).fetchone()[0]

    elig = donor_eligibility(conn, as_of)
    active_pool = elig[elig.eligibility_status.isin(["Eligible", "Not yet eligible"])]

    def pct(num, den):
        return round(100.0 * num / den, 1) if den else None

    return {
        "registered_donors": int(len(elig)),
        "active_pool": int(len(active_pool)),
        "eligible_now": int((elig.eligibility_status == "Eligible").sum()),
        "eligible_next_30d": int(((elig.days_until_eligible.fillna(999)) <= 30).sum()),
        "donors_12mo": int((elig.donations_12mo > 0).sum()),
        "drives_held": int(drives["n"]),
        "units_collected": float(drives["units"]),
        "donations": int(drives["donations"]),
        "unique_donors": int(unique_donors),
        "first_time_donors": int(first_time),
        "new_registrations": int(new_registrations),
        "goal_attainment_pct": pct(drives["units"], drives["goal"]),
        "show_rate_pct": pct(drives["attended"], drives["expected"]),
        "deferral_rate_pct": pct(drives["deferrals"], drives["attended"]),
        "avg_units_per_drive": round(drives["units"] / drives["n"], 1) if drives["n"] else None,
        "repeat_donor_pct": pct(unique_donors - first_time, unique_donors) if unique_donors else None,
    }


def drive_summary(conn: sqlite3.Connection, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    sql = "SELECT * FROM v_drive_summary"
    params: dict = {}
    if start and end:
        sql += " WHERE drive_date BETWEEN :start AND :end"
        params = {"start": start, "end": end}
    return pd.read_sql_query(sql + " ORDER BY drive_date", conn, params=params)


def units_by_term(conn: sqlite3.Connection, as_of: str | date | None = None) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT t.name AS term, t.start_date,
                  COUNT(s.drive_id) AS drives,
                  COALESCE(SUM(s.units_collected),0) AS units,
                  COALESCE(SUM(s.goal_units),0) AS goal,
                  COALESCE(SUM(s.donations),0) AS donations
           FROM academic_term t
           LEFT JOIN v_drive_summary s ON s.term = t.name AND s.drive_date <= :as_of
           GROUP BY t.term_id ORDER BY t.start_date""",
        conn,
        params={"as_of": _iso(as_of)},
    )


def blood_type_mix(conn: sqlite3.Connection, as_of: str | date | None = None) -> pd.DataFrame:
    elig = donor_eligibility(conn, as_of)
    elig["blood_type"] = elig["blood_type"].fillna("Unknown")
    out = (
        elig.groupby("blood_type")
        .agg(donors=("donor_id", "count"), eligible_now=("eligibility_status", lambda s: (s == "Eligible").sum()))
        .reset_index()
    )
    order = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-", "Unknown"]
    out["blood_type"] = pd.Categorical(out["blood_type"], order, ordered=True)
    return out.sort_values("blood_type").reset_index(drop=True)


def monthly_units(conn: sqlite3.Connection, as_of: str | date | None = None) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT substr(drive_date,1,7) AS month, SUM(units_collected) AS units, SUM(donations) AS donations
           FROM v_drive_summary WHERE drive_date <= :as_of GROUP BY month ORDER BY month""",
        conn,
        params={"as_of": _iso(as_of)},
    )


def deferral_reasons(conn: sqlite3.Connection, start: str, end: str) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT r.name AS reason, COUNT(*) AS deferrals
           FROM deferral f JOIN deferral_reason r ON r.deferral_reason_id = f.deferral_reason_id
           WHERE f.start_date BETWEEN :start AND :end
           GROUP BY r.name ORDER BY deferrals DESC""",
        conn,
        params={"start": start, "end": end},
    )


def upcoming_drives(conn: sqlite3.Connection, as_of: str | date | None = None) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT drive_id, drive_date, location, partner, goal_units, expected AS booked,
                  ROUND(100.0 * expected / goal_units, 0) AS pct_booked
           FROM v_drive_summary WHERE drive_date > :as_of ORDER BY drive_date""",
        conn,
        params={"as_of": _iso(as_of)},
    )


def outreach_candidates(conn: sqlite3.Connection, by_date: str | date, as_of: str | date | None = None) -> pd.DataFrame:
    """Consenting, active donors who will be eligible on ``by_date`` and are not already booked after as_of."""
    as_of = _iso(as_of)
    elig = donor_eligibility(conn, as_of)
    booked = pd.read_sql_query(
        """SELECT DISTINCT a.donor_id FROM appointment a JOIN drive d ON d.drive_id = a.drive_id
           JOIN appointment_status s ON s.status_id = a.status_id
           WHERE d.drive_date > :as_of AND s.name = 'Scheduled'""",
        conn,
        params={"as_of": as_of},
    )
    by = _iso(by_date)
    mask = (elig.consent_to_contact == 1) & (
        (elig.eligibility_status == "Eligible")
        | ((elig.eligibility_status == "Not yet eligible") & (elig.next_eligible_date <= by))
    )
    out = elig[mask & ~elig.donor_id.isin(booked.donor_id)]
    return out[["donor_id", "donor_code", "blood_type", "last_donation", "lifetime_donations", "eligibility_status", "next_eligible_date"]]


def pii_access_log(conn: sqlite3.Connection, limit: int = 200) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT l.accessed_at, u.username, d.donor_code, l.action, l.purpose
           FROM pii_access_log l JOIN app_user u ON u.user_id = l.user_id
           LEFT JOIN donor d ON d.donor_id = l.donor_id
           ORDER BY l.log_id DESC LIMIT :n""",
        conn,
        params={"n": limit},
    )


def default_as_of() -> str:
    return date.today().isoformat()


def days_ago(n: int, as_of: str | date | None = None) -> str:
    base = date.fromisoformat(_iso(as_of))
    return (base - timedelta(days=n)).isoformat()
