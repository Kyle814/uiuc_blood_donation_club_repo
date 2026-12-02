"""Synthetic data generator.

Produces a realistic, fully fictional dataset (default 540 donors, Fall 2023 to
Fall 2026) by simulating drives in date order, so every generated donation
respects the same eligibility rules the database enforces. Names come from
small generic lists, emails use the reserved ``example.edu`` domain, and phone
numbers use the fictional 555-01xx range: no real person's data is involved.
"""
from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

FIRST = ["Aarav", "Abigail", "Aiden", "Amara", "Andre", "Ava", "Benjamin", "Bianca", "Caleb", "Camila", "Chen",
         "Chloe", "Daniel", "Diego", "Elena", "Emma", "Ethan", "Fatima", "Gabriel", "Grace", "Hana", "Isaac",
         "Isabella", "Jamal", "Jasmine", "Jin", "Jordan", "Julia", "Kai", "Kiara", "Liam", "Lucas", "Maya",
         "Mia", "Mohammed", "Nadia", "Noah", "Olivia", "Omar", "Priya", "Rahul", "Riley", "Rosa", "Ryan",
         "Sakura", "Samuel", "Sofia", "Tariq", "Valentina", "Wei", "Xavier", "Yara", "Zoe"]
LAST = ["Adams", "Ahmed", "Alvarez", "Brown", "Chen", "Clark", "Davis", "Diaz", "Evans", "Garcia", "Gupta",
        "Hall", "Han", "Harris", "Hernandez", "Jackson", "Johnson", "Kim", "Kowalski", "Lee", "Lopez", "Martin",
        "Martinez", "Miller", "Moore", "Nguyen", "Novak", "Okafor", "Patel", "Perez", "Rivera", "Robinson",
        "Rodriguez", "Shah", "Singh", "Smith", "Taylor", "Thomas", "Thompson", "Walker", "Wang", "White",
        "Williams", "Wilson", "Wright", "Young", "Zhang"]

# approximate U.S. donor-population distribution, ids match reference_data.sql
BLOOD_TYPE_WEIGHTS = {1: 37, 2: 7, 3: 36, 4: 6, 5: 9, 6: 2, 7: 3, 8: 1}
DONATION_TYPE = {1: (56, 1.0), 2: (112, 2.0), 3: (7, 1.0), 4: (28, 1.0)}  # id: (interval, units)
DEFERRAL = {1: 56, 2: 90, 3: 90, 4: 7, 5: 30, 6: 1, 7: None}  # id: days (None = permanent)
DEFERRAL_WEIGHTS = {1: 55, 2: 10, 3: 8, 4: 10, 5: 8, 6: 8, 7: 1}
STATUS = {"Scheduled": 1, "Attended": 2, "No-show": 3, "Cancelled": 4}

TERMS = [
    ("Fall 2023", "2023-08-21", "2023-12-15"), ("Spring 2024", "2024-01-16", "2024-05-10"),
    ("Fall 2024", "2024-08-26", "2024-12-18"), ("Spring 2025", "2025-01-21", "2025-05-14"),
    ("Fall 2025", "2025-08-25", "2025-12-17"), ("Spring 2026", "2026-01-20", "2026-05-13"),
    ("Fall 2026", "2026-08-24", "2026-12-16"),
]
LOCATION_HOURS = {1: ("10:00", "16:00"), 2: ("11:00", "17:00"), 3: ("10:00", "15:00"),
                  4: ("12:00", "18:00"), 5: ("10:00", "14:00")}
LOCATION_CAP = {1: 12, 2: 10, 3: 8, 4: 8, 5: 6}


@dataclass
class SimDonor:
    donor_id: int
    registered_on: date
    dob: date
    propensity: float
    active: bool = True
    clear_date: date = date.min
    permanent: bool = False
    history: list = field(default_factory=list)

    def eligible(self, on: date) -> bool:
        return self.active and not self.permanent and self.registered_on <= on and self.clear_date <= on \
            and _add_years(self.dob, 17) <= on


def _add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # Feb 29 -> Mar 1, matching SQLite's date(x, '+N years')
        return date(d.year + years, 3, 1)


def _rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def _weekday(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def generate(conn: sqlite3.Connection, n_donors: int = 540, today: date | None = None, seed: int = 42) -> dict:
    rng = random.Random(seed)
    today = today or date.today()
    cur = conn.cursor()

    # terms & drives -------------------------------------------------------
    drives = []
    for tid, (name, s, e) in enumerate(TERMS, start=1):
        cur.execute("INSERT INTO academic_term (term_id,name,start_date,end_date) VALUES (?,?,?,?)", (tid, name, s, e))
        start, end = date.fromisoformat(s), date.fromisoformat(e)
        n = rng.choice([3, 4, 4])
        span = (end - start).days - 14
        used_locs = set()
        for i in range(n):
            # spread drives across the term, ≥56 days apart where possible
            d = _weekday(start + timedelta(days=10 + int(span * i / max(n - 1, 1)) + rng.randint(-3, 3)))
            d = min(d, end - timedelta(days=2))
            loc = rng.choice([l for l in LOCATION_HOURS if l not in used_locs] or list(LOCATION_HOURS))
            used_locs.add(loc)
            st, et = LOCATION_HOURS[loc]
            hours = int(et[:2]) - int(st[:2])
            goal = int(LOCATION_CAP[loc] * hours * rng.uniform(0.45, 0.6))
            drives.append(dict(term_id=tid, location_id=loc, partner_id=rng.choice([1, 1, 2]),
                               drive_date=d, start_time=st, end_time=et, goal_units=goal))
    drives.sort(key=lambda x: x["drive_date"])
    # keep only drives up to one beyond "today" so there is an upcoming drive to book
    past = [d for d in drives if d["drive_date"] <= today]
    future = [d for d in drives if d["drive_date"] > today][:2]
    drives = past + future
    for i, d in enumerate(drives, start=1):
        d["drive_id"] = i
        cur.execute(
            """INSERT INTO drive (drive_id,term_id,location_id,partner_id,drive_date,start_time,end_time,goal_units)
               VALUES (?,?,?,?,?,?,?,?)""",
            (i, d["term_id"], d["location_id"], d["partner_id"], d["drive_date"].isoformat(),
             d["start_time"], d["end_time"], d["goal_units"]))

    # donors ---------------------------------------------------------------
    first_reg = date.fromisoformat(TERMS[0][1]) - timedelta(days=30)
    last_reg = min(today, date.fromisoformat(TERMS[-1][2]))
    donors: list[SimDonor] = []
    used_emails = set()
    for i in range(1, n_donors + 1):
        aff = rng.choices([1, 2, 3, 4], weights=[80, 5, 8, 7])[0]
        reg = _rand_date(rng, first_reg, last_reg)
        age = rng.randint(18, 24) if aff == 1 else rng.randint(24, 64)
        dob = _rand_date(rng, date(reg.year - age - 1, reg.month, 1), date(reg.year - age, reg.month, 1))
        fn, ln = rng.choice(FIRST), rng.choice(LAST)
        base = f"{fn[0]}{ln}".lower()
        email = f"{base}{rng.randint(1, 99)}@example.edu"
        while email in used_emails:
            email = f"{base}{rng.randint(100, 9999)}@example.edu"
        used_emails.add(email)
        bt = rng.choices(list(BLOOD_TYPE_WEIGHTS), weights=list(BLOOD_TYPE_WEIGHTS.values()))[0]
        if rng.random() < 0.08:
            bt = None  # first-timers whose type isn't known yet
        sd = SimDonor(i, reg, dob, propensity=rng.betavariate(2, 3), active=rng.random() > 0.03)
        donors.append(sd)
        cur.execute(
            """INSERT INTO donor (donor_id,donor_code,blood_type_id,affiliation_id,registered_on,consent_to_contact,is_active)
               VALUES (?,?,?,?,?,?,?)""",
            (i, f"D-{i:05d}", bt, aff, reg.isoformat(), int(rng.random() < 0.78), int(sd.active)))
        cur.execute(
            "INSERT INTO donor_pii (donor_id,first_name,last_name,email,phone,date_of_birth) VALUES (?,?,?,?,?,?)",
            (i, fn, ln, email, f"217-555-01{rng.randint(0, 99):02d}", dob.isoformat()))

    # simulate drives in order --------------------------------------------
    appt_id = 0
    prev_date = first_reg
    for d in drives:
        ddate = d["drive_date"]
        is_future = ddate > today

        # self-reported donations elsewhere since the previous drive
        for sd in donors:
            if rng.random() < 0.025:
                when = _rand_date(rng, prev_date + timedelta(days=1), ddate - timedelta(days=1)) if (ddate - prev_date).days > 2 else None
                if when and when <= today and sd.eligible(when):
                    t = 1 if rng.random() < 0.85 else 3
                    cur.execute("INSERT OR IGNORE INTO external_donation (donor_id,donation_type_id,donation_date) VALUES (?,?,?)",
                                (sd.donor_id, t, when.isoformat()))
                    sd.clear_date = max(sd.clear_date, when + timedelta(days=DONATION_TYPE[t][0]))
        prev_date = ddate

        pool = [sd for sd in donors if sd.eligible(ddate)]
        target = min(len(pool), int(d["goal_units"] * rng.uniform(1.05, 1.35)))
        weights = [sd.propensity + (0.25 if sd.history else 0) for sd in pool]
        chosen: list[SimDonor] = []
        pool_idx = list(range(len(pool)))
        while len(chosen) < target and pool_idx:
            k = rng.choices(pool_idx, weights=[weights[j] for j in pool_idx])[0]
            pool_idx.remove(k)
            chosen.append(pool[k])

        sh, eh = int(d["start_time"][:2]), int(d["end_time"][:2])
        for sd in chosen:
            appt_id += 1
            dtype = rng.choices([1, 2, 3, 4], weights=[80, 12, 5, 3])[0]
            slot = f"{rng.randint(sh, eh - 1):02d}:{rng.choice(['00', '15', '30', '45'])}"
            booked = max(sd.registered_on, ddate - timedelta(days=rng.randint(1, 21)))
            if is_future:
                status = "Scheduled"
            else:
                status = rng.choices(["Attended", "No-show", "Cancelled"], weights=[80, 12, 8])[0]
            cur.execute(
                """INSERT INTO appointment (appointment_id,donor_id,drive_id,donation_type_id,slot_time,status_id,booked_on)
                   VALUES (?,?,?,?,?,?,?)""",
                (appt_id, sd.donor_id, d["drive_id"], dtype, slot, STATUS[status], booked.isoformat()))
            if status != "Attended":
                continue
            if rng.random() < 0.12:
                reason = rng.choices(list(DEFERRAL_WEIGHTS), weights=list(DEFERRAL_WEIGHTS.values()))[0]
                days = DEFERRAL[reason]
                end = None if days is None else ddate + timedelta(days=days)
                cur.execute(
                    "INSERT INTO deferral (donor_id,deferral_reason_id,appointment_id,start_date,end_date) VALUES (?,?,?,?,?)",
                    (sd.donor_id, reason, appt_id, ddate.isoformat(), end.isoformat() if end else None))
                if end is None:
                    sd.permanent = True
                else:
                    sd.clear_date = max(sd.clear_date, end)
            else:
                interval, units = DONATION_TYPE[dtype]
                collected = f"{int(slot[:2]):02d}:{min(59, int(slot[3:]) + rng.randint(5, 14)):02d}"
                cur.execute("INSERT INTO donation (appointment_id,units_collected,collected_at) VALUES (?,?,?)",
                            (appt_id, units, collected))
                sd.clear_date = max(sd.clear_date, ddate + timedelta(days=interval))
                sd.history.append(ddate)

    conn.commit()
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ["donor", "drive", "appointment", "donation", "deferral", "external_donation"]}
    return counts
