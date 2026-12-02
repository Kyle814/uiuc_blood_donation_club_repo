# PII Handling Policy

**Scope:** donor names, email addresses, phone numbers and dates of birth.

## Principles
1. **Minimize.** We collect only what the club needs to contact donors and confirm age. We do **not** collect UINs, addresses, SSNs, or health details beyond the deferral category the donor tells us.
2. **Separate.** PII is stored only in `donor_pii`. All analytics, charts, reports and non-contact exports use the pseudonymous `donor_code`.
3. **Restrict.** Only `officer` and `admin` roles can see PII. `viewer` accounts (general members, faculty advisor, partners) cannot.
4. **Justify and log.** Every PII view, export, edit and erasure requires a stated purpose and is written to `pii_access_log`. Admins review the log each month.
5. **Consent.** Contact exports include only donors with `consent_to_contact = 1` who are active.
6. **Erase on request.** Admins can delete a donor's PII (Donor lookup → Erase). Anonymous donation records stay in place so historical KPIs don't change.

## Operational rules
- Exported contact CSVs are for the stated purpose only. Delete them after use and never put them in shared drives or group chats.
- Database file: store it on university-approved storage with restricted permissions, never commit it to Git (`data/` is git-ignored), and back it up encrypted.
- Accounts: one per person, with no shared logins. Deactivate officers at the end of their term (`UPDATE app_user SET is_active = 0`).
- Passwords are stored as salted PBKDF2-SHA256 hashes (200k iterations).
- Incident: if PII is exposed, tell the club president and faculty advisor within 24 hours and follow university guidance.

## Officer transition checklist
- [ ] Deactivate outgoing officer accounts
- [ ] Create accounts for incoming officers with the correct role
- [ ] Review the last term's `pii_access_log`
- [ ] Confirm donation intervals and deferral rules with the partner blood center
