# Data Dictionary & Normalization Notes

## Entity-relationship diagram

```mermaid
erDiagram
    blood_type ||--o{ donor : "has"
    affiliation ||--o{ donor : "classifies"
    donor ||--|| donor_pii : "identified by (restricted)"
    donor ||--o{ appointment : books
    donor ||--o{ external_donation : reports
    donor ||--o{ deferral : receives
    academic_term ||--o{ drive : contains
    location ||--o{ drive : hosts
    partner_org ||--o{ drive : collects
    drive ||--o{ appointment : schedules
    donation_type ||--o{ appointment : "planned as"
    donation_type ||--o{ external_donation : "given as"
    appointment_status ||--o{ appointment : "is in"
    appointment ||--o| donation : "results in"
    appointment ||--o| deferral : "results in"
    deferral_reason ||--o{ deferral : explains
    app_role ||--o{ app_user : grants
    app_user ||--o{ pii_access_log : performs
    donor ||--o{ pii_access_log : "subject of"
```

## Tables

### Core
| Table | Grain | Key columns | Notes |
|---|---|---|---|
| `donor` | one row per donor | `donor_id` PK, `donor_code` UNIQUE | Pseudonymous profile: blood type, affiliation, registration date, consent, active flag. **No PII.** |
| `donor_pii` | 1:1 with donor | `donor_id` PK/FK | first/last name, email (unique, case-insensitive), phone, date of birth. **Restricted.** |
| `drive` | one blood drive | `drive_id` PK; UNIQUE(location, date) | Term, location, partner, date, hours, unit goal |
| `appointment` | donor × drive | UNIQUE(donor_id, drive_id) | Planned donation type, slot, status, booking date |
| `donation` | successful collection | `appointment_id` UNIQUE | Units collected, time. Donor/date/type reached via appointment |
| `deferral` | one deferral event | `appointment_id` UNIQUE (nullable) | Reason, start, end (NULL = indefinite) |
| `external_donation` | self-reported donation elsewhere | UNIQUE(donor, date, type) | Keeps the eligibility clock correct |

### Lookups (rules as data)
| Table | Contents |
|---|---|
| `blood_type` | 8 ABO/Rh combinations |
| `donation_type` | Whole Blood 56d, Power Red 112d, Platelets 7d, Plasma 28d; annual caps; units per donation |
| `deferral_reason` | default length in days or permanent flag |
| `affiliation`, `appointment_status`, `partner_org`, `location`, `academic_term` | reference values |

### Access control
| Table | Contents |
|---|---|
| `app_role` | viewer / officer / admin with `can_view_pii`, `can_edit` |
| `app_user` | username, role, PBKDF2-SHA256 salt + hash |
| `pii_access_log` | user, donor, action (VIEW/EXPORT/EDIT/DELETE), purpose, UTC timestamp |

### Views (PII-free)
| View | Purpose |
|---|---|
| `v_donation_history` | Union of club and external donations: donor, date, type, units, source |
| `v_appointment_outcome` | Appointment with derived outcome (Donated / Deferred / No-show / Cancelled / Scheduled) |
| `v_drive_summary` | Per-drive appointments, attendance, donations, deferrals, units, % of goal |

## Eligibility logic (`bdc/queries.py → ELIGIBILITY_SQL`)

`next_eligible_date = MAX(`
- latest `donation_date + min_interval_days` across **all** prior donations (club and external), so the longest outstanding interval wins,
- latest temporary deferral `end_date`,
- 17th birthday
`)`

Status: `Inactive` → `Permanently deferred` → `Eligible` (next date ≤ as-of) → `Not yet eligible`.

Simplifications (documented for leadership): it doesn't enforce annual caps per type, cross-type interval tables, or the Illinois 16-year-old parental-consent path. Those checks happen at the blood center.

## Why this is 3NF

1. **1NF:** atomic columns, no repeating groups (for example, each donation is a row, not a list on the donor).
2. **2NF:** composite uniqueness (`appointment(donor_id, drive_id)`) has no partial dependencies: slot, type and status depend on the whole pair.
3. **3NF:** no transitive dependencies:
   - Drive date, location and partner live on `drive`, not repeated on appointments.
   - `donation` doesn't copy donor, date or type; it references its `appointment`.
   - Interval rules depend on `donation_type`, not on individual donations.
   - Blood group text, affiliation and status names are FKs to lookups.
   - Age isn't stored. It's derived from `date_of_birth` when a query runs, so there's no `age`/`birth_year` column to drift out of sync.

Derived values (eligibility status, KPIs, outcome) are computed in views and queries, never stored.
