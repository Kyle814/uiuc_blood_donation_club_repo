"""One-click stakeholder reports (PII-free).

Replaces the manual spreadsheet roll-up: a term report bundles the KPI
summary, drive table, blood-type mix and deferral reasons into a Markdown
narrative plus CSV extracts, packaged as a single .zip.
"""
from __future__ import annotations

import io
import sqlite3
import zipfile
from datetime import date, datetime

import pandas as pd

from . import queries as q

KPI_LABELS = {
    "drives_held": "Drives held",
    "units_collected": "Units collected",
    "donations": "Successful donations",
    "unique_donors": "Unique donors",
    "first_time_donors": "First-time donors",
    "new_registrations": "New registrations",
    "goal_attainment_pct": "Goal attainment (%)",
    "show_rate_pct": "Show rate (%)",
    "deferral_rate_pct": "Deferral rate (%)",
    "avg_units_per_drive": "Avg units per drive",
    "repeat_donor_pct": "Repeat donors (%)",
    "registered_donors": "Registered donors (to date)",
    "eligible_now": "Eligible to donate today",
    "eligible_next_30d": "Becoming eligible in 30 days",
}


def _md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |")
    return "\n".join(lines)


def term_report(conn: sqlite3.Connection, term_name: str, as_of: str | date | None = None) -> dict:
    as_of = q._iso(as_of)
    t = q.terms(conn).set_index("name").loc[term_name]
    start, end = t.start_date, t.end_date
    kpis = q.kpi_summary(conn, start, end, as_of)
    drives = q.drive_summary(conn, start, min(end, as_of))
    btype = q.blood_type_mix(conn, as_of)
    reasons = q.deferral_reasons(conn, start, min(end, as_of))
    def _fmt(v):
        if v is None:
            return "–"
        return f"{v:,.0f}" if float(v).is_integer() else f"{v:,.1f}"

    kpi_df = pd.DataFrame([(KPI_LABELS[k], _fmt(kpis[k])) for k in KPI_LABELS], columns=["Metric", "Value"])

    md = [
        f"# UIUC Blood Donation Club — {term_name} Report",
        f"_Generated {datetime.now():%Y-%m-%d %H:%M} · data as of {as_of} · contains no personal information_",
        "",
        "## Headline",
        f"The club ran **{kpis['drives_held']} drives** and collected **{kpis['units_collected']:.0f} units** "
        f"from **{kpis['unique_donors']} donors** ({kpis['first_time_donors']} first-time), reaching "
        f"**{kpis['goal_attainment_pct'] or 0}%** of the combined goal. "
        f"{kpis['eligible_now']} registered donors are eligible to give today.",
        "",
        "## KPIs",
        _md_table(kpi_df),
        "",
        "## Drives",
        _md_table(drives[["drive_date", "location", "partner", "goal_units", "appointments", "donations",
                          "deferrals", "no_shows", "units_collected", "pct_of_goal"]]) if not drives.empty else "_No drives yet._",
        "",
        "## Donor pool by blood type",
        _md_table(btype.astype({"blood_type": str})),
        "",
        "## Deferral reasons",
        _md_table(reasons) if not reasons.empty else "_No deferrals recorded._",
        "",
    ]
    return {"markdown": "\n".join(md), "kpis": kpi_df, "drives": drives, "blood_types": btype, "deferrals": reasons}


def term_report_zip(conn: sqlite3.Connection, term_name: str, as_of: str | date | None = None) -> bytes:
    rep = term_report(conn, term_name, as_of)
    slug = term_name.lower().replace(" ", "_")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{slug}_report.md", rep["markdown"])
        for key in ["kpis", "drives", "blood_types", "deferrals"]:
            z.writestr(f"{slug}_{key}.csv", rep[key].to_csv(index=False))
    return buf.getvalue()
