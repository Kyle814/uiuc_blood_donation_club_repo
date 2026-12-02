"""Measure real, reproducible metrics from the system.

    python scripts/benchmark.py                 # synthetic DBs at several sizes
    python scripts/benchmark.py --db data/bdc.sqlite   # your real database

Prints schema stats, query latency, report-generation time and test results.
These describe the *software*. Business impact (e.g. time saved for officers)
must be measured with real people; see --manual-minutes.
"""
from __future__ import annotations

import argparse
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bdc import queries as q, reports  # noqa: E402
from bdc.db import connect, create_database  # noqa: E402
from bdc.synthetic import generate  # noqa: E402

TODAY = date(2026, 12, 1)


def timeit(fn, runs=7):
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def schema_stats(conn):
    n = lambda kind: conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%'", (kind,)).fetchone()[0]
    fks = sum(len(conn.execute(f"PRAGMA foreign_key_list({t[0]})").fetchall())
              for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    return {"tables": n("table"), "views": n("view"), "indexes": n("index"), "foreign_keys": fks}


def bench(conn, label):
    t = q.terms(conn).iloc[-1]
    counts = {k: conn.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0] for k in ["donor", "drive", "appointment", "donation"]}
    r = {
        "label": label, **counts,
        "eligibility_ms": timeit(lambda: q.donor_eligibility(conn, TODAY)),
        "kpi_ms": timeit(lambda: q.kpi_summary(conn, t.start_date, t.end_date, TODAY)),
        "report_ms": timeit(lambda: reports.term_report_zip(conn, t["name"], TODAY), runs=5),
    }
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", help="benchmark an existing database instead of synthetic ones")
    ap.add_argument("--sizes", default="540,2000,5000")
    ap.add_argument("--manual-minutes", type=float, help="your measured minutes for the OLD manual report process")
    ap.add_argument("--new-minutes", type=float, help="your measured minutes for the NEW process (incl. writing commentary)")
    args = ap.parse_args()

    rows = []
    if args.db:
        conn = connect(args.db)
        rows.append(bench(conn, Path(args.db).name))
    else:
        for n in map(int, args.sizes.split(",")):
            conn = create_database(":memory:")
            generate(conn, n_donors=n, today=TODAY, seed=42)
            rows.append(bench(conn, f"{n} donors"))

    print("\n== Schema")
    for k, v in schema_stats(conn).items():
        print(f"  {k:<14}{v}")

    print("\n== Performance (median ms)")
    print(f"  {'dataset':<12}{'donors':>7}{'appts':>7}{'eligibility':>13}{'KPIs':>8}{'term report':>13}")
    for r in rows:
        print(f"  {r['label']:<12}{r['donor']:>7}{r['appointment']:>7}{r['eligibility_ms']:>13.1f}{r['kpi_ms']:>8.1f}{r['report_ms']:>13.1f}")

    print("\n== Tests")
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", str(ROOT / "tests")], capture_output=True, text=True, cwd=ROOT)
    print("  " + (out.stdout.strip().splitlines() or ["(no output)"])[-1])

    if args.manual_minutes and args.new_minutes:
        saved = 100 * (args.manual_minutes - args.new_minutes) / args.manual_minutes
        print(f"\n== Report time: {args.manual_minutes:g} min -> {args.new_minutes:g} min  ({saved:.0f}% reduction)")


if __name__ == "__main__":
    main()
