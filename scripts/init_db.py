"""Create the database, load reference data, and optionally synthetic demo data.

    python scripts/init_db.py --demo            # fresh DB with 540 fictional donors
    python scripts/init_db.py --donors 800      # bigger demo set
    python scripts/init_db.py --empty           # schema + reference data only (production start)
"""
from __future__ import annotations

import argparse
import os
import secrets
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bdc.db import DEFAULT_DB_PATH, create_database  # noqa: E402
from bdc.security import create_user  # noqa: E402
from bdc.synthetic import generate  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(DEFAULT_DB_PATH))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--demo", action="store_true", help="load synthetic demo data (default)")
    g.add_argument("--empty", action="store_true", help="schema and reference data only")
    ap.add_argument("--donors", type=int, default=540)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--today", default=None, help="simulate as if today were YYYY-MM-DD")
    ap.add_argument("--force", action="store_true", help="overwrite an existing database")
    args = ap.parse_args()

    conn = create_database(args.db, overwrite=args.force)
    print(f"Created schema at {args.db}")

    if args.empty:
        pw = os.environ.get("BDC_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        create_user(conn, "admin", pw, "admin")
        print(f"Admin user: admin / {pw}  (change it after first login)")
        return

    today = date.fromisoformat(args.today) if args.today else date.today()
    counts = generate(conn, n_donors=args.donors, today=today, seed=args.seed)
    for k, v in counts.items():
        print(f"  {k:<18} {v:>6}")
    demo = {"admin": ("admin", "admin-demo"), "officer": ("officer", "officer-demo"), "viewer": ("viewer", "viewer-demo")}
    for role, (u, p) in demo.items():
        create_user(conn, u, p, role)
    print("Demo logins: admin/admin-demo, officer/officer-demo, viewer/viewer-demo")


if __name__ == "__main__":
    main()
