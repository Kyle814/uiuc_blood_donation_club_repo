-- =====================================================================
-- UIUC Blood Donation Club — relational schema (Third Normal Form)
-- Target: SQLite 3.35+  (portable to PostgreSQL with minor type edits)
--
-- Design rules
--   * Every non-key attribute depends on the key, the whole key, and
--     nothing but the key (3NF). Repeating values live in lookup tables.
--   * PII is isolated in `donor_pii`. Analytics, KPIs and the dashboard's
--     default views never join to it; only privileged roles can, and each
--     access is written to `pii_access_log`.
--   * Medical eligibility rules (intervals, deferral lengths) are data,
--     not code, so club leadership can update them without a release.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- Lookup / reference tables
-- ---------------------------------------------------------------------
CREATE TABLE blood_type (
    blood_type_id   INTEGER PRIMARY KEY,
    abo_group       TEXT NOT NULL CHECK (abo_group IN ('O','A','B','AB')),
    rh_factor       TEXT NOT NULL CHECK (rh_factor IN ('+','-')),
    UNIQUE (abo_group, rh_factor)
);

CREATE TABLE donation_type (
    donation_type_id    INTEGER PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,      -- e.g. 'Whole Blood'
    min_interval_days   INTEGER NOT NULL CHECK (min_interval_days > 0),
    max_per_year        INTEGER CHECK (max_per_year > 0),
    units_per_donation  REAL NOT NULL DEFAULT 1.0 CHECK (units_per_donation > 0)
);

CREATE TABLE affiliation (
    affiliation_id  INTEGER PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE           -- Student, Faculty, Staff, Community
);

CREATE TABLE appointment_status (
    status_id   INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE               -- Scheduled, Attended, No-show, Cancelled
);

CREATE TABLE deferral_reason (
    deferral_reason_id      INTEGER PRIMARY KEY,
    name                    TEXT NOT NULL UNIQUE,
    default_length_days     INTEGER CHECK (default_length_days > 0),  -- NULL = indefinite
    is_permanent            INTEGER NOT NULL DEFAULT 0 CHECK (is_permanent IN (0,1))
);

CREATE TABLE partner_org (
    partner_id  INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE               -- collecting blood center
);

CREATE TABLE location (
    location_id INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    building    TEXT,
    capacity_per_hour INTEGER CHECK (capacity_per_hour > 0)
);

CREATE TABLE academic_term (
    term_id     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,              -- 'Fall 2025'
    start_date  TEXT NOT NULL,                     -- ISO yyyy-mm-dd
    end_date    TEXT NOT NULL,
    CHECK (end_date > start_date)
);

-- ---------------------------------------------------------------------
-- Core entities
-- ---------------------------------------------------------------------

-- Non-identifying donor profile. Safe for analytics.
CREATE TABLE donor (
    donor_id            INTEGER PRIMARY KEY,
    donor_code          TEXT NOT NULL UNIQUE,      -- pseudonymous ID shown in dashboards, e.g. 'D-00042'
    blood_type_id       INTEGER REFERENCES blood_type(blood_type_id),  -- NULL until known
    affiliation_id      INTEGER NOT NULL REFERENCES affiliation(affiliation_id),
    registered_on       TEXT NOT NULL,
    consent_to_contact  INTEGER NOT NULL DEFAULT 0 CHECK (consent_to_contact IN (0,1)),
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

-- Personally identifiable information. One row per donor (1:1).
-- Restricted: only 'officer' and 'admin' dashboard roles may read it.
CREATE TABLE donor_pii (
    donor_id        INTEGER PRIMARY KEY REFERENCES donor(donor_id) ON DELETE CASCADE,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone           TEXT,
    date_of_birth   TEXT NOT NULL
);

CREATE TABLE drive (
    drive_id        INTEGER PRIMARY KEY,
    term_id         INTEGER NOT NULL REFERENCES academic_term(term_id),
    location_id     INTEGER NOT NULL REFERENCES location(location_id),
    partner_id      INTEGER NOT NULL REFERENCES partner_org(partner_id),
    drive_date      TEXT NOT NULL,
    start_time      TEXT NOT NULL,                 -- HH:MM
    end_time        TEXT NOT NULL,
    goal_units      INTEGER NOT NULL CHECK (goal_units > 0),
    UNIQUE (location_id, drive_date),
    CHECK (end_time > start_time)
);

CREATE TABLE appointment (
    appointment_id      INTEGER PRIMARY KEY,
    donor_id            INTEGER NOT NULL REFERENCES donor(donor_id),
    drive_id            INTEGER NOT NULL REFERENCES drive(drive_id),
    donation_type_id    INTEGER NOT NULL REFERENCES donation_type(donation_type_id),
    slot_time           TEXT NOT NULL,             -- HH:MM
    status_id           INTEGER NOT NULL REFERENCES appointment_status(status_id),
    booked_on           TEXT NOT NULL,
    UNIQUE (donor_id, drive_id)                    -- one appointment per donor per drive
);

-- A completed collection. Donor, date and type are reached through the
-- appointment (no transitive duplicates).
CREATE TABLE donation (
    donation_id         INTEGER PRIMARY KEY,
    appointment_id      INTEGER NOT NULL UNIQUE REFERENCES appointment(appointment_id),
    units_collected     REAL NOT NULL CHECK (units_collected > 0),
    collected_at        TEXT                       -- HH:MM actual time
);

-- Self-reported donations made outside club drives; needed so the
-- eligibility clock is correct.
CREATE TABLE external_donation (
    external_donation_id    INTEGER PRIMARY KEY,
    donor_id                INTEGER NOT NULL REFERENCES donor(donor_id),
    donation_type_id        INTEGER NOT NULL REFERENCES donation_type(donation_type_id),
    donation_date           TEXT NOT NULL,
    UNIQUE (donor_id, donation_date, donation_type_id)
);

CREATE TABLE deferral (
    deferral_id         INTEGER PRIMARY KEY,
    donor_id            INTEGER NOT NULL REFERENCES donor(donor_id),
    deferral_reason_id  INTEGER NOT NULL REFERENCES deferral_reason(deferral_reason_id),
    appointment_id      INTEGER UNIQUE REFERENCES appointment(appointment_id),  -- NULL if reported outside a drive
    start_date          TEXT NOT NULL,
    end_date            TEXT,                      -- NULL = indefinite / permanent
    CHECK (end_date IS NULL OR end_date > start_date)
);

-- ---------------------------------------------------------------------
-- Access control & audit (PII compliance)
-- ---------------------------------------------------------------------
CREATE TABLE app_role (
    role_id     INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,              -- viewer, officer, admin
    can_view_pii INTEGER NOT NULL DEFAULT 0 CHECK (can_view_pii IN (0,1)),
    can_edit    INTEGER NOT NULL DEFAULT 0 CHECK (can_edit IN (0,1))
);

CREATE TABLE app_user (
    user_id         INTEGER PRIMARY KEY,
    username        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role_id         INTEGER NOT NULL REFERENCES app_role(role_id),
    password_salt   TEXT NOT NULL,
    password_hash   TEXT NOT NULL,                 -- PBKDF2-SHA256
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE pii_access_log (
    log_id      INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES app_user(user_id),
    donor_id    INTEGER REFERENCES donor(donor_id) ON DELETE SET NULL,
    action      TEXT NOT NULL,                     -- VIEW, EXPORT, EDIT, DELETE
    purpose     TEXT NOT NULL,
    accessed_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---------------------------------------------------------------------
-- Indexes for dashboard queries
-- ---------------------------------------------------------------------
CREATE INDEX ix_appointment_donor   ON appointment(donor_id);
CREATE INDEX ix_appointment_drive   ON appointment(drive_id);
CREATE INDEX ix_drive_date          ON drive(drive_date);
CREATE INDEX ix_deferral_donor      ON deferral(donor_id);
CREATE INDEX ix_external_donor      ON external_donation(donor_id);
CREATE INDEX ix_donor_blood_type    ON donor(blood_type_id);

-- ---------------------------------------------------------------------
-- Views (PII-free). Dashboards read from these.
-- ---------------------------------------------------------------------

-- Every donation, club or external, in one shape.
CREATE VIEW v_donation_history AS
SELECT a.donor_id,
       dr.drive_date        AS donation_date,
       a.donation_type_id,
       d.units_collected,
       a.drive_id,
       'club'               AS source
FROM donation d
JOIN appointment a  ON a.appointment_id = d.appointment_id
JOIN drive dr       ON dr.drive_id = a.drive_id
UNION ALL
SELECT e.donor_id, e.donation_date, e.donation_type_id, NULL, NULL, 'external'
FROM external_donation e;

-- Appointment outcomes with derived result.
CREATE VIEW v_appointment_outcome AS
SELECT a.appointment_id,
       a.donor_id,
       a.drive_id,
       dr.drive_date,
       dr.term_id,
       dt.name  AS donation_type,
       s.name   AS status,
       CASE
           WHEN d.donation_id IS NOT NULL THEN 'Donated'
           WHEN f.deferral_id IS NOT NULL THEN 'Deferred'
           ELSE s.name
       END      AS outcome,
       d.units_collected
FROM appointment a
JOIN drive dr               ON dr.drive_id = a.drive_id
JOIN donation_type dt       ON dt.donation_type_id = a.donation_type_id
JOIN appointment_status s   ON s.status_id = a.status_id
LEFT JOIN donation d        ON d.appointment_id = a.appointment_id
LEFT JOIN deferral f        ON f.appointment_id = a.appointment_id;

-- Drive-level performance.
CREATE VIEW v_drive_summary AS
SELECT dr.drive_id,
       dr.drive_date,
       t.name                                   AS term,
       l.name                                   AS location,
       p.name                                   AS partner,
       dr.goal_units,
       COUNT(o.appointment_id)                  AS appointments,
       SUM(o.status <> 'Cancelled')             AS expected,
       SUM(o.status = 'Attended')               AS attended,
       SUM(o.status = 'No-show')                AS no_shows,
       SUM(o.outcome = 'Donated')               AS donations,
       SUM(o.outcome = 'Deferred')              AS deferrals,
       COALESCE(SUM(o.units_collected), 0)      AS units_collected,
       ROUND(100.0 * COALESCE(SUM(o.units_collected),0) / dr.goal_units, 1) AS pct_of_goal
FROM drive dr
JOIN academic_term t    ON t.term_id = dr.term_id
JOIN location l         ON l.location_id = dr.location_id
JOIN partner_org p      ON p.partner_id = dr.partner_id
LEFT JOIN v_appointment_outcome o ON o.drive_id = dr.drive_id
GROUP BY dr.drive_id;
