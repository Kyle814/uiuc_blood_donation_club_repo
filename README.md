# UIUC Blood Donation Club: Donor Database & KPI Dashboard

A normalized (3NF) donor database plus a Streamlit dashboard that gives club leadership real-time visibility into donor eligibility, drive performance and program KPIs, with personal data kept separate, role-restricted and audit-logged.

**Stack:** SQLite (SQL schema, views, constraints) · Python 3.10+ · pandas · Streamlit

## Quick start

```bash
pip install -r requirements.txt
python scripts/init_db.py --demo          # builds data/bdc.sqlite with 540 fictional donors
streamlit run app.py
```

Demo logins: `viewer / viewer-demo` (read-only, no PII) · `officer / officer-demo` (PII + data entry) · `admin / admin-demo` (everything + audit log + erasure).

For a real deployment start empty: `python scripts/init_db.py --empty` (this prints a random admin password, or set `BDC_ADMIN_PASSWORD`). Set `BDC_DB_PATH` to keep the database outside the repo.

Run the tests with `python -m pytest`.

## What's inside

```
db/schema.sql            18 tables + 3 PII-free views, all constraints and indexes
db/reference_data.sql    blood types, donation intervals, deferral rules, roles (editable)
bdc/queries.py           eligibility engine + KPI queries (all PII-free)
bdc/security.py          PBKDF2 auth, role checks, PII access logging, erasure
bdc/ops.py               register donor / book appointment / record outcome, with validation
bdc/reports.py           one-click term report (Markdown + CSV zip)
bdc/synthetic.py         date-ordered simulation that generates realistic demo data
app.py                   Streamlit dashboard
docs/                    user guide, data dictionary + ERD, PII policy, requirements & backlog
tests/                   32 pytest tests: schema/3NF, eligibility rules, security, ops, reports
```

## Dashboard pages

| Page | Who | What |
|---|---|---|
| Overview | all | Term KPIs (units, goal %, show rate, deferral rate, donor counts), donor pool, units-by-term and blood-type charts, upcoming drives |
| Donor eligibility | all | Filterable eligibility table by pseudonymous code; outreach list of donors eligible by a target date; officers can export consenting contacts (logged) |
| Drives | all | Per-drive goal vs actual, no-shows, deferrals, appointment outcomes |
| Donor lookup | officer, admin | Personal details and donation history; purpose required; every view logged; admin erasure |
| Data entry | officer, admin | Register donors, book appointments (rejected if the donor is ineligible), record outcomes |
| Reports | all | Term report preview and .zip download |
| PII audit log | admin | Who accessed whose data, when, and why |

## Design highlights

- **3NF:** every categorical value lives in a lookup table. `donation` reaches donor, date and type only through `appointment`, so nothing is stored twice. Date of birth is kept only in `donor_pii`, and age is computed when a query runs. See `docs/DATA_DICTIONARY.md`.
- **PII separation:** names, email, phone and DOB live only in `donor_pii`. Views, KPIs, reports and CSV exports never include them (the tests check this).
- **Rules as data:** donation intervals and deferral lengths are rows in `donation_type` / `deferral_reason`, so officers can update them each semester without changing code.
- **Reproducible metrics:** every query takes an `as_of` date, which makes past states reproducible and the tests deterministic.

## Measuring the report-time improvement

The Reports page replaces a manual spreadsheet roll-up. To measure the time saved for your own records, time 2–3 report cycles both ways: the old process (export, clean, pivot, write up) versus the new one (pick the term, download, add commentary). Report the median of each.

## Demo data

All demo data is fictional: names come from generic lists, emails use the reserved `example.edu` domain, and phone numbers are in the 555-01xx range. The generator simulates drives in date order, so every generated donation follows the eligibility rules (a test checks this).
