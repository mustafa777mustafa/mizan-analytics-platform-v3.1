"""Secure first-run platform administrator bootstrap CLI.

Usage:
    cd backend && .venv/bin/python scripts/bootstrap_admin.py --email admin@company.com --name "Platform Owner"
Or via environment variables:
    MIZAN_ADMIN_EMAIL=admin@company.com MIZAN_ADMIN_NAME="Platform Owner" .venv/bin/python scripts/bootstrap_admin.py

Generates a strong one-time temporary password (never hardcoded or stored in plaintext),
hashes it with Argon2id, sets is_platform_admin=True and must_change_password=True,
and prints the temporary password once to stdout for secure deployment handoff.
"""

from __future__ import annotations

import argparse
import os
import secrets
import string
import sys
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.db.engine import create_db_engine, create_session_factory
from app.modules.auth.models import UserModel
from app.modules.auth.security import PasswordHasher


def _generate_strong_temp_password(length: int = 20) -> str:
    upper = string.ascii_uppercase
    lower = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%^&*-_=+"
    all_chars = upper + lower + digits + symbols
    required = [
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(symbols),
    ]
    rest = [secrets.choice(all_chars) for _ in range(max(12, length) - len(required))]
    chars = required + rest
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def bootstrap_admin(
    *,
    email: str,
    full_name: str,
    database_url: str | None = None,
) -> tuple[str, str | None]:
    """Idempotent admin bootstrap: creates account once; never overwrites an existing admin."""
    settings = get_settings()
    db_url = database_url or settings.migrator_database_url
    engine = create_db_engine(db_url, pool_size=1, max_overflow=0)
    session_factory = create_session_factory(engine)
    normalized_email = email.strip().lower()
    if "@" not in normalized_email or len(normalized_email) < 5:
        raise ValueError("A valid administrator email address is required.")

    with session_factory() as session, session.begin():
        existing = session.execute(
            select(UserModel).where(UserModel.email == normalized_email)
        ).scalar_one_or_none()
        if existing is not None:
            # Idempotent & safe: never overwrite an existing user/admin password
            return str(existing.id), None

        temp_password = _generate_strong_temp_password(20)
        pw_hash = PasswordHasher().hash_password(temp_password)
        user = UserModel(
            email=normalized_email,
            full_name=full_name.strip() or "Platform Administrator",
            password_hash=pw_hash,
            status="active",
            is_platform_admin=True,
            must_change_password=True,
        )
        session.add(user)
        session.flush()
        user_id = str(user.id)
    return user_id, temp_password


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap initial Mizan platform administrator")
    parser.add_argument("--email", default=os.environ.get("MIZAN_ADMIN_EMAIL", ""))
    parser.add_argument("--name", default=os.environ.get("MIZAN_ADMIN_NAME", "Platform Administrator"))
    args = parser.parse_args()

    if not args.email:
        print("ERROR: Provide --email or set MIZAN_ADMIN_EMAIL.", file=sys.stderr)
        return 1

    user_id, temp_password = bootstrap_admin(email=args.email, full_name=args.name)
    print("=== Mizan Platform Administrator Bootstrap ===")
    print(f"User ID            : {user_id}")
    print(f"Email              : {args.email.strip().lower()}")
    if temp_password is None:
        print("Status             : ALREADY_INITIALIZED (existing credentials preserved; no overwrite)")
    else:
        print(f"Temporary Password : {temp_password}")
        print("NOTE: This temporary credential is shown ONCE and must be changed on first login.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
