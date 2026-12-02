"""Authentication, role-based access and PII handling.

PII rules enforced here (see docs/PII_POLICY.md):
  * Passwords are stored as salted PBKDF2-SHA256 hashes, never in plain text.
  * Only roles with ``can_view_pii`` may call :func:`get_donor_pii` or export
    contact lists, and every such call writes a row to ``pii_access_log``.
  * Everything else in the app works on the pseudonymous ``donor_code``.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass

PBKDF2_ITERATIONS = 200_000


@dataclass(frozen=True)
class User:
    user_id: int
    username: str
    role: str
    can_view_pii: bool
    can_edit: bool


class PermissionDenied(Exception):
    pass


# --------------------------------------------------------------------- passwords
def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return salt, digest.hex()


def create_user(conn: sqlite3.Connection, username: str, password: str, role: str) -> int:
    role_id = conn.execute("SELECT role_id FROM app_role WHERE name = ?", (role,)).fetchone()
    if role_id is None:
        raise ValueError(f"unknown role {role!r}")
    salt, digest = hash_password(password)
    cur = conn.execute(
        "INSERT INTO app_user (username, role_id, password_salt, password_hash) VALUES (?,?,?,?)",
        (username, role_id[0], salt, digest),
    )
    conn.commit()
    return cur.lastrowid


def authenticate(conn: sqlite3.Connection, username: str, password: str) -> User | None:
    row = conn.execute(
        """SELECT u.user_id, u.username, u.password_salt, u.password_hash,
                  r.name AS role, r.can_view_pii, r.can_edit
           FROM app_user u JOIN app_role r ON r.role_id = u.role_id
           WHERE u.username = ? AND u.is_active = 1""",
        (username,),
    ).fetchone()
    if row is None:
        hash_password(password)  # equalise timing for unknown users
        return None
    _, digest = hash_password(password, row["password_salt"])
    if not hmac.compare_digest(digest, row["password_hash"]):
        return None
    return User(row["user_id"], row["username"], row["role"], bool(row["can_view_pii"]), bool(row["can_edit"]))


# --------------------------------------------------------------------- PII access
def _require_pii(user: User) -> None:
    if not user.can_view_pii:
        raise PermissionDenied(f"role '{user.role}' may not access donor PII")


def log_pii_access(conn: sqlite3.Connection, user: User, donor_id: int | None, action: str, purpose: str) -> None:
    if not purpose or not purpose.strip():
        raise ValueError("a purpose is required for every PII access")
    conn.execute(
        "INSERT INTO pii_access_log (user_id, donor_id, action, purpose) VALUES (?,?,?,?)",
        (user.user_id, donor_id, action, purpose.strip()),
    )
    conn.commit()


def get_donor_pii(conn: sqlite3.Connection, user: User, donor_code: str, purpose: str) -> dict | None:
    _require_pii(user)
    row = conn.execute(
        """SELECT d.donor_id, d.donor_code, p.first_name, p.last_name, p.email, p.phone,
                  p.date_of_birth, d.consent_to_contact
           FROM donor d JOIN donor_pii p ON p.donor_id = d.donor_id
           WHERE d.donor_code = ?""",
        (donor_code,),
    ).fetchone()
    if row is None:
        return None
    log_pii_access(conn, user, row["donor_id"], "VIEW", purpose)
    return dict(row)


def export_contact_list(conn: sqlite3.Connection, user: User, donor_ids: list[int], purpose: str) -> list[dict]:
    """Return name/email for consenting donors only; logs one EXPORT row per donor."""
    _require_pii(user)
    if not donor_ids:
        return []
    marks = ",".join("?" * len(donor_ids))
    rows = conn.execute(
        f"""SELECT d.donor_id, d.donor_code, p.first_name, p.last_name, p.email
            FROM donor d JOIN donor_pii p ON p.donor_id = d.donor_id
            WHERE d.donor_id IN ({marks}) AND d.consent_to_contact = 1 AND d.is_active = 1
            ORDER BY p.last_name, p.first_name""",
        donor_ids,
    ).fetchall()
    conn.executemany(
        "INSERT INTO pii_access_log (user_id, donor_id, action, purpose) VALUES (?,?,?,?)",
        [(user.user_id, r["donor_id"], "EXPORT", purpose.strip()) for r in rows],
    )
    conn.commit()
    return [dict(r) for r in rows]


def erase_donor(conn: sqlite3.Connection, user: User, donor_code: str, purpose: str) -> bool:
    """Right-to-erasure: delete PII and deactivate; keeps anonymous donation counts for KPIs."""
    if user.role != "admin":
        raise PermissionDenied("only admins may erase donor records")
    row = conn.execute("SELECT donor_id FROM donor WHERE donor_code = ?", (donor_code,)).fetchone()
    if row is None:
        return False
    conn.execute("DELETE FROM donor_pii WHERE donor_id = ?", (row[0],))
    conn.execute("UPDATE donor SET is_active = 0, consent_to_contact = 0 WHERE donor_id = ?", (row[0],))
    log_pii_access(conn, user, row[0], "DELETE", purpose)
    return True


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return (local[:1] + "***@" + domain) if domain else "***"
