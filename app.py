"""UIUC Blood Donation Club: donor tracking dashboard.

Run:  streamlit run app.py
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from bdc import ops, queries as q, reports, security
from bdc.db import DEFAULT_DB_PATH, connect

st.set_page_config(page_title="Blood Donation Club Dashboard", page_icon="🩸", layout="wide")


# ----------------------------------------------------------------------------- data access
@st.cache_resource
def get_conn():
    if not DEFAULT_DB_PATH.exists():
        st.error(f"No database at `{DEFAULT_DB_PATH}`. Run `python scripts/init_db.py --demo` first.")
        st.stop()
    return connect(DEFAULT_DB_PATH)


conn = get_conn()


@st.cache_data(ttl=60, show_spinner=False)
def cached(fn_name: str, *args):
    """Short-lived cache so the dashboard stays near real-time but snappy."""
    return getattr(q, fn_name)(conn, *args)


def refresh():
    cached.clear()


# ----------------------------------------------------------------------------- auth
def login_form():
    st.title("🩸 UIUC Blood Donation Club")
    st.caption("Donor tracking & program KPIs")
    with st.form("login"):
        u = st.text_input("Username")
        p = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary"):
            user = security.authenticate(conn, u, p)
            if user:
                st.session_state.user = user
                st.rerun()
            st.error("Invalid username or password.")
    st.info("Demo logins: `viewer / viewer-demo` · `officer / officer-demo` · `admin / admin-demo`")


if "user" not in st.session_state:
    login_form()
    st.stop()

user: security.User = st.session_state.user

# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown(f"**{user.username}** · `{user.role}`")
    if st.button("Sign out"):
        del st.session_state.user
        st.rerun()
    st.divider()
    pages = ["Overview", "Donor eligibility", "Drives", "Reports"]
    if user.can_view_pii:
        pages.insert(3, "Donor lookup")
    if user.can_edit:
        pages.append("Data entry")
    if user.role == "admin":
        pages.append("PII audit log")
    page = st.radio("Navigate", pages, label_visibility="collapsed")
    st.divider()
    as_of = st.date_input("Data as of", value=date.today(), help="Defaults to today. Change it to see history.").isoformat()
    if st.button("↻ Refresh data"):
        refresh()
    st.caption("Donors are shown by pseudonymous code. Personal details appear only in Donor lookup, and every view is logged.")

terms = cached("terms")
current = q.term_for_date(conn, as_of)
term_names = terms.name.tolist()
default_term = current["name"] if current is not None else terms[terms.start_date <= as_of].name.iloc[-1]


def term_picker(key: str) -> pd.Series:
    name = st.selectbox("Term", term_names[::-1], index=term_names[::-1].index(default_term), key=key)
    return terms.set_index("name").loc[name]


def fmt(v, suffix=""):
    return "–" if v is None else f"{v:,.0f}{suffix}" if isinstance(v, (int, float)) and float(v).is_integer() else f"{v}{suffix}"


# ============================================================================= pages
if page == "Overview":
    st.title("Program overview")
    c1, c2 = st.columns([1, 3])
    with c1:
        t = term_picker("ov_term")
    k = cached("kpi_summary", t.start_date, t.end_date, as_of)

    st.subheader(f"{t.name}")
    m = st.columns(6)
    m[0].metric("Units collected", fmt(k["units_collected"]))
    m[1].metric("Drives held", fmt(k["drives_held"]))
    m[2].metric("Goal attainment", fmt(k["goal_attainment_pct"], "%"))
    m[3].metric("Unique donors", fmt(k["unique_donors"]), f"{k['first_time_donors']} first-time", delta_color="off")
    m[4].metric("Show rate", fmt(k["show_rate_pct"], "%"))
    m[5].metric("Deferral rate", fmt(k["deferral_rate_pct"], "%"), delta_color="off")

    st.subheader("Donor pool today")
    m = st.columns(4)
    m[0].metric("Registered donors", fmt(k["registered_donors"]))
    m[1].metric("Eligible now", fmt(k["eligible_now"]))
    m[2].metric("Eligible within 30 days", fmt(k["eligible_next_30d"]))
    m[3].metric("Donated in last 12 months", fmt(k["donors_12mo"]))

    left, right = st.columns(2)
    with left:
        st.markdown("**Units collected vs goal, by term**")
        ut = cached("units_by_term", as_of)
        st.bar_chart(ut.set_index("term")[["units", "goal"]], stack=False, height=300)
    with right:
        st.markdown("**Donor pool by blood type**")
        bt = cached("blood_type_mix", as_of)
        st.bar_chart(bt.assign(blood_type=bt.blood_type.astype(str)).set_index("blood_type")[["donors", "eligible_now"]],
                     stack=False, height=300)

    st.markdown("**Upcoming drives**")
    up = cached("upcoming_drives", as_of)
    if up.empty:
        st.caption("No drives scheduled after this date.")
    else:
        st.dataframe(up, hide_index=True, use_container_width=True,
                     column_config={"pct_booked": st.column_config.ProgressColumn("Booked vs goal", format="%d%%", min_value=0, max_value=150)})

# -----------------------------------------------------------------------------
elif page == "Donor eligibility":
    st.title("Donor eligibility")
    elig = cached("donor_eligibility", as_of)
    f1, f2, f3 = st.columns(3)
    status = f1.multiselect("Status", sorted(elig.eligibility_status.unique()), default=["Eligible", "Not yet eligible"])
    btypes = f2.multiselect("Blood type", ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"])
    affs = f3.multiselect("Affiliation", sorted(elig.affiliation.unique()))
    view = elig[elig.eligibility_status.isin(status or elig.eligibility_status.unique())]
    if btypes:
        view = view[view.blood_type.isin(btypes)]
    if affs:
        view = view[view.affiliation.isin(affs)]

    m = st.columns(4)
    m[0].metric("Donors in view", len(view))
    m[1].metric("Eligible now", int((view.eligibility_status == "Eligible").sum()))
    m[2].metric("O-negative eligible", int(((view.blood_type == "O-") & (view.eligibility_status == "Eligible")).sum()))
    m[3].metric("First-time (0 donations)", int((view.lifetime_donations == 0).sum()))

    st.dataframe(
        view.drop(columns=["donor_id"]), hide_index=True, use_container_width=True, height=420,
        column_config={"consent_to_contact": st.column_config.CheckboxColumn("Consent"),
                       "days_until_eligible": st.column_config.NumberColumn("Days until eligible")},
    )
    st.download_button("Download this view (CSV, no PII)", view.drop(columns=["donor_id"]).to_csv(index=False),
                       file_name=f"eligibility_{as_of}.csv", mime="text/csv")

    st.divider()
    st.subheader("Outreach list")
    st.caption("Consenting donors who will be eligible by a target date and aren't already booked.")
    up = cached("upcoming_drives", as_of)
    default_target = date.fromisoformat(up.drive_date.iloc[0]) if not up.empty else date.fromisoformat(as_of) + timedelta(days=14)
    target = st.date_input("Eligible by", value=default_target).isoformat()
    cands = cached("outreach_candidates", target, as_of)
    st.write(f"**{len(cands)}** donors to contact")
    st.dataframe(cands.drop(columns=["donor_id"]), hide_index=True, use_container_width=True, height=250)
    if user.can_view_pii and len(cands):
        with st.expander("Export contact details (officers only, logged)"):
            purpose = st.text_input("Purpose of export", placeholder="e.g. Reminder emails for Dec 14 drive")
            if st.button("Generate contact list", disabled=not purpose.strip()):
                rows = security.export_contact_list(conn, user, cands.donor_id.astype(int).tolist(), purpose)
                df = pd.DataFrame(rows).drop(columns=["donor_id"])
                st.download_button("Download contacts CSV", df.to_csv(index=False), file_name=f"outreach_{target}.csv",
                                   mime="text/csv")
                st.warning("This file contains personal data. Use it only for the stated purpose and delete it afterwards.")

# -----------------------------------------------------------------------------
elif page == "Drives":
    st.title("Drives")
    ds = cached("drive_summary")
    ds_past = ds[ds.drive_date <= as_of]
    st.dataframe(ds.drop(columns=["drive_id"]), hide_index=True, use_container_width=True, height=300,
                 column_config={"pct_of_goal": st.column_config.ProgressColumn("% of goal", format="%.0f%%", min_value=0, max_value=130)})
    st.markdown("**Units per drive**")
    st.line_chart(ds_past.set_index("drive_date")[["units_collected", "goal_units"]], height=260)

    st.divider()
    labels = {f"{r.drive_date} · {r.location}": r.drive_id for r in ds.itertuples()}
    sel = st.selectbox("Drive detail", list(labels)[::-1])
    did = labels[sel]
    row = ds.set_index("drive_id").loc[did]
    m = st.columns(5)
    m[0].metric("Goal", int(row.goal_units))
    m[1].metric("Units", fmt(row.units_collected))
    m[2].metric("Appointments", int(row.appointments))
    m[3].metric("No-shows", int(row.no_shows or 0))
    m[4].metric("Deferrals", int(row.deferrals or 0))
    appts = pd.read_sql_query(
        """SELECT d.donor_code, a.slot_time, o.donation_type, o.outcome, o.units_collected, o.appointment_id
           FROM v_appointment_outcome o JOIN appointment a ON a.appointment_id = o.appointment_id
           JOIN donor d ON d.donor_id = o.donor_id WHERE o.drive_id = ? ORDER BY a.slot_time""",
        conn, params=(int(did),))
    st.dataframe(appts, hide_index=True, use_container_width=True)

# -----------------------------------------------------------------------------
elif page == "Donor lookup":
    st.title("Donor lookup")
    st.warning("Personal information. Every lookup is recorded with your username and stated purpose.")
    c1, c2 = st.columns([1, 2])
    code = c1.text_input("Donor code", placeholder="D-00042").strip().upper()
    purpose = c2.text_input("Purpose", placeholder="e.g. Donor asked to update phone number")
    if st.button("Look up", type="primary", disabled=not (code and purpose.strip())):
        # fetched (and logged) once per button press, not on every rerun
        st.session_state.lookup = (code, purpose, security.get_donor_pii(conn, user, code, purpose))
    if "lookup" in st.session_state:
        code, purpose, pii = st.session_state.lookup
        if pii is None:
            st.error("No donor with that code (or their personal data was erased).")
        else:
            elig = cached("donor_eligibility", as_of)
            e = elig.set_index("donor_code").loc[code]
            a, b = st.columns(2)
            with a:
                st.markdown(f"### {pii['first_name']} {pii['last_name']}")
                st.write(f"📧 {pii['email']}  \n📞 {pii['phone'] or '–'}  \n🎂 {pii['date_of_birth']}")
                st.write(f"Contact consent: {'✅' if pii['consent_to_contact'] else '❌'}")
            with b:
                st.metric("Status", e.eligibility_status)
                st.write(f"Blood type: **{e.blood_type or 'Unknown'}** · lifetime donations: **{e.lifetime_donations}**")
                if isinstance(e.next_eligible_date, str):
                    st.write(f"Next eligible: **{e.next_eligible_date}**")
            hist = pd.read_sql_query(
                """SELECT h.donation_date, dt.name AS type, h.source, h.units_collected
                   FROM v_donation_history h JOIN donation_type dt USING (donation_type_id)
                   WHERE h.donor_id = ? ORDER BY h.donation_date DESC""", conn, params=(int(pii["donor_id"]),))
            st.markdown("**Donation history**")
            st.dataframe(hist, hide_index=True, use_container_width=True)
            if user.role == "admin":
                with st.expander("Erase personal data (right to deletion)"):
                    st.caption("Deletes name, email, phone and DOB; keeps anonymous donation counts for KPIs. Cannot be undone.")
                    confirm = st.text_input("Type the donor code to confirm")
                    if st.button("Erase", disabled=confirm.strip().upper() != code):
                        security.erase_donor(conn, user, code, f"Erasure request · {purpose}")
                        refresh()
                        del st.session_state.lookup
                        st.success(f"Personal data for {code} erased.")

# -----------------------------------------------------------------------------
elif page == "Data entry":
    st.title("Data entry")
    tab1, tab2, tab3 = st.tabs(["Register donor", "Book appointment", "Record outcome"])
    with tab1:
        with st.form("register", clear_on_submit=True):
            c1, c2 = st.columns(2)
            fn = c1.text_input("First name*")
            ln = c2.text_input("Last name*")
            em = c1.text_input("Email*")
            ph = c2.text_input("Phone")
            dob = c1.date_input("Date of birth*", value=date(2005, 1, 1), min_value=date(1930, 1, 1), max_value=date.today())
            aff = c2.selectbox("Affiliation*", ["Student", "Faculty", "Staff", "Community"])
            bt = c1.selectbox("Blood type", ["Unknown", "O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"])
            consent = c2.checkbox("Donor consents to be contacted about future drives")
            if st.form_submit_button("Register", type="primary"):
                try:
                    code = ops.register_donor(conn, user, first_name=fn, last_name=ln, email=em, phone=ph or None,
                                              date_of_birth=dob.isoformat(), affiliation=aff,
                                              blood_type=None if bt == "Unknown" else bt, consent_to_contact=consent)
                    refresh()
                    st.success(f"Registered as **{code}**")
                except Exception as ex:  # noqa: BLE001 - show validation errors to the user
                    st.error(str(ex))
    with tab2:
        drives = pd.read_sql_query("SELECT drive_id, drive_date, start_time, end_time, l.name AS location FROM drive "
                                   "JOIN location l USING (location_id) WHERE drive_date >= ? ORDER BY drive_date",
                                   conn, params=(as_of,))
        if drives.empty:
            st.info("No upcoming drives. Add drives to the `drive` table first.")
        else:
            with st.form("book"):
                opts = {f"{r.drive_date} · {r.location} ({r.start_time}-{r.end_time})": r.drive_id for r in drives.itertuples()}
                dsel = st.selectbox("Drive", list(opts))
                c1, c2, c3 = st.columns(3)
                code = c1.text_input("Donor code").strip().upper()
                dtype = c2.selectbox("Donation type", ["Whole Blood", "Power Red", "Platelets", "Plasma"])
                slot = c3.text_input("Slot (HH:MM)", "12:00")
                if st.form_submit_button("Book", type="primary"):
                    try:
                        aid = ops.book_appointment(conn, user, donor_code=code, drive_id=int(opts[dsel]),
                                                   donation_type=dtype, slot_time=slot)
                        refresh()
                        st.success(f"Booked (appointment #{aid}).")
                    except Exception as ex:  # noqa: BLE001
                        st.error(str(ex))
    with tab3:
        open_appts = pd.read_sql_query(
            """SELECT a.appointment_id, d.donor_code, dr.drive_date, a.slot_time, dt.name AS type
               FROM appointment a JOIN donor d USING (donor_id) JOIN drive dr USING (drive_id)
               JOIN donation_type dt USING (donation_type_id) JOIN appointment_status s USING (status_id)
               WHERE s.name = 'Scheduled' AND dr.drive_date <= ? ORDER BY dr.drive_date, a.slot_time""",
            conn, params=(max(as_of, date.today().isoformat()),))
        if open_appts.empty:
            st.info("No open appointments to close out.")
        else:
            with st.form("outcome"):
                opts = {f"#{r.appointment_id} · {r.donor_code} · {r.drive_date} {r.slot_time} · {r.type}": r.appointment_id
                        for r in open_appts.itertuples()}
                asel = st.selectbox("Appointment", list(opts))
                outcome = st.radio("Outcome", ["Donated", "Deferred", "No-show", "Cancelled"], horizontal=True)
                reasons = pd.read_sql_query("SELECT name FROM deferral_reason ORDER BY deferral_reason_id", conn).name.tolist()
                reason = st.selectbox("Deferral reason (if deferred)", reasons)
                if st.form_submit_button("Save outcome", type="primary"):
                    try:
                        ops.record_outcome(conn, user, appointment_id=int(opts[asel]), outcome=outcome,
                                           deferral_reason=reason if outcome == "Deferred" else None)
                        refresh()
                        st.success("Saved.")
                    except Exception as ex:  # noqa: BLE001
                        st.error(str(ex))

# -----------------------------------------------------------------------------
elif page == "Reports":
    st.title("Reports")
    st.caption("One-click term report for club leadership and partners. Contains no personal information.")
    t = term_picker("rep_term")
    rep = reports.term_report(conn, t.name, as_of)
    st.download_button(f"⬇ Download {t.name} report (.zip: Markdown + CSVs)",
                       reports.term_report_zip(conn, t.name, as_of),
                       file_name=f"{t.name.lower().replace(' ', '_')}_report.zip", mime="application/zip", type="primary")
    with st.container(border=True):
        st.markdown(rep["markdown"])

# -----------------------------------------------------------------------------
elif page == "PII audit log":
    st.title("PII audit log")
    st.caption("Every view, export, edit and erasure of personal data.")
    st.dataframe(q.pii_access_log(conn, 500), hide_index=True, use_container_width=True, height=500)
