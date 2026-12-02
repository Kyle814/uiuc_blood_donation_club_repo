# Dashboard User Guide

## Signing in
Open the dashboard link and sign in with your own account. What you see depends on your role:

| Role | Can see | Can do |
|---|---|---|
| viewer | KPIs, eligibility by donor code, drives, reports | Download PII-free CSVs and reports |
| officer | Everything a viewer sees, plus donor contact details | Look up donors, export outreach contacts, register donors, book appointments, record outcomes |
| admin | Everything, plus the PII audit log | Erase a donor's personal data |

**Data as of** in the sidebar defaults to today. Change it to see how things stood on a past date. **↻ Refresh data** pulls the latest changes (the dashboard also refreshes itself every 60 seconds).

## Common tasks

### Check how the semester is going
**Overview** → choose the term. The top row shows units collected, drives held, goal attainment, unique and first-time donors, show rate and deferral rate. "Donor pool today" shows how many registered donors can give right now and how many become eligible within 30 days.

### Plan outreach for the next drive
1. **Donor eligibility** → scroll to **Outreach list**.
2. **Eligible by** defaults to the next drive's date. The list shows consenting donors who will be eligible by then and aren't already booked.
3. Officers: open **Export contact details**, enter a purpose (for example, "Reminder emails for Dec 14 drive") and download. Delete the file once the emails are sent.

### Find O-negative donors who can give now
**Donor eligibility** → Status = Eligible, Blood type = O-. The table and the "O-negative eligible" metric update straight away.

### Register a walk-in donor
**Data entry → Register donor**. Fill in the starred fields, tick consent only if the donor agrees, then click **Register**. Write the new `D-#####` code on their sign-in sheet.

### Book an appointment
**Data entry → Book appointment**. Pick the drive, enter the donor code, type and slot. If the donor isn't eligible on that date, the system says why and when they will be.

### Close out a drive
After each drive, go to **Data entry → Record outcome** and set every appointment to Donated, Deferred (with a reason), No-show or Cancelled. The eligibility clock and the KPIs update immediately.

### Produce the term report
**Reports** → choose the term → **Download report**. The .zip has a Markdown summary (paste it into email or Google Docs) and CSVs for the KPIs, drives, blood-type mix and deferral reasons. It contains no personal data, so it's safe to share with the faculty advisor and partners.

### Look up or update a donor (officers)
**Donor lookup** → enter the donor code and a purpose. Each lookup is logged.

## Updating rules each semester (admin)
If the blood center changes its intervals or deferral lengths, update the reference tables:
```sql
UPDATE donation_type   SET min_interval_days = 56 WHERE name = 'Whole Blood';
UPDATE deferral_reason SET default_length_days = 90 WHERE name = 'Recent travel';
```
Add each new term to `academic_term` and each drive to `drive` before booking it.

## Troubleshooting
| Problem | Fix |
|---|---|
| "No database at …" | Run `python scripts/init_db.py --demo` (demo) or `--empty` (production) |
| Numbers look stale | Click **↻ Refresh data** |
| Can't see Donor lookup | Your role is viewer; ask an admin |
| "not eligible on …" when booking | This is expected. Pick a later drive or check the donor's deferral |
