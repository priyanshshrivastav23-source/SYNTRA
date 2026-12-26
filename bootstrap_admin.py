"""Secure one-time CLI bootstrap for the initial Syntra organization and Admin user.

Usage (from d:\\SYNTRA\\syntra-poc):
    .\\venv\\Scripts\\python.exe bootstrap_admin.py --org "Acme Corp" --email "admin@company.com" --name "Your Name"

Alternatively set BOOTSTRAP_ORG_NAME, BOOTSTRAP_ADMIN_EMAIL, and BOOTSTRAP_ADMIN_NAME in .env.
This script never overwrites an existing Admin and never auto-promotes arbitrary OAuth logins.
"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from db import ensure_indexes, get_db  # noqa: E402
from rbac import new_id, normalize_email, utc_now_iso  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap initial Syntra organization and Admin account.")
    parser.add_argument("--org", default=os.getenv("BOOTSTRAP_ORG_NAME", "").strip(), help="Organization name")
    parser.add_argument("--email", default=os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip(), help="Initial Admin Google email")
    parser.add_argument("--name", default=os.getenv("BOOTSTRAP_ADMIN_NAME", "").strip(), help="Initial Admin display name")
    args = parser.parse_args()

    org_name = args.org.strip()
    admin_email = normalize_email(args.email)
    admin_name = args.name.strip() or admin_email.split("@")[0]

    if not org_name or not admin_email or "@" not in admin_email:
        print("Error: --org and a valid --email are required (or set BOOTSTRAP_ORG_NAME / BOOTSTRAP_ADMIN_EMAIL in .env).", file=sys.stderr)
        return 1

    db = get_db()
    ensure_indexes(db)

    existing_user = db.users.find_one({"google_email": admin_email})
    if existing_user:
        print(f"User '{admin_email}' already exists with role '{existing_user['role']}' in organization '{existing_user['organization_id']}'.")
        return 0

    existing_org = db.organizations.find_one({"organization_name": org_name})
    if existing_org:
        org_id = existing_org["organization_id"]
        print(f"Using existing organization '{org_name}' ({org_id}).")
    else:
        org_id = new_id("org")
        db.organizations.insert_one({
            "organization_id": org_id,
            "organization_name": org_name,
            "timezone": "Asia/Kolkata",
            "created_at": utc_now_iso(),
        })
        print(f"Created organization '{org_name}' ({org_id}).")

    user_id = new_id("usr")
    db.users.insert_one({
        "user_id": user_id,
        "google_email": admin_email,
        "name": admin_name,
        "picture": None,
        "google_sub": None,
        "organization_id": org_id,
        "role": "admin",
        "team_ids": [],
        "status": "invited",
        "created_at": utc_now_iso(),
    })
    print(f"Bootstrapped initial Admin '{admin_email}' ({user_id}). Sign in via Google OAuth to activate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
