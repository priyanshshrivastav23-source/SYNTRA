import hashlib
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, HTTPException, Request
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from pymongo.database import Database

from db import get_db

logger = logging.getLogger("syntra.rbac")

Role = Literal["admin", "manager", "employee"]
UserStatus = Literal["active", "invited", "disabled"]

VALID_ROLES: tuple[str, ...] = ("admin", "manager", "employee")

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": [
        "org:read",
        "org:write",
        "users:read",
        "users:invite",
        "users:update_role",
        "access_requests:manage",
        "invitations:manage",
        "teams:read",
        "teams:write",
        "teams:assign",
        "meetings:read_org",
        "meetings:assign_team",
        "reports:read_org",
    ],
    "manager": [
        "org:read",
        "users:read_team",
        "teams:read_assigned",
        "meetings:read_team",
        "meetings:assign_team",
        "participants:read_team",
        "reports:read_team",
    ],
    "employee": [
        "org:read",
        "teams:read_assigned",
        "meetings:read_self_team",
        "attendance:read_self",
        "participants:read_self_team",
        "reports:read_self_team",
    ],
}

BASE_DIR = Path(__file__).resolve().parent
TOKENS_DIR = BASE_DIR / "tokens"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_email(email: str | None) -> str:
    return (email or "").strip().lower()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _safe_token_filename(identity_key: str) -> str:
    digest = hashlib.sha256(identity_key.encode("utf-8")).hexdigest()[:32]
    return f"{digest}.json"


def _token_path_for_email(google_email: str) -> Path:
    normalized = normalize_email(google_email)
    return TOKENS_DIR / _safe_token_filename(normalized)


def save_user_google_token(google_email: str, token_data: dict[str, Any]) -> None:
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)
    path = _token_path_for_email(google_email)

    # Preserve existing refresh_token if Google omitted one on re-authorization.
    if not token_data.get("refresh_token") and path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            if existing.get("refresh_token"):
                token_data["refresh_token"] = existing["refresh_token"]
        except (OSError, json.JSONDecodeError):
            pass

    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def get_google_connection_status(google_email: str) -> dict[str, Any]:
    path = _token_path_for_email(google_email)
    if not path.exists():
        return {
            "connected": False,
            "status": "not_connected",
            "has_calendar_scope": False,
            "has_meet_scope": False,
            "has_gmail_send_scope": False,
            "needs_reconnect": False,
        }

    try:
        creds = Credentials.from_authorized_user_file(str(path))
    except (ValueError, json.JSONDecodeError, OSError):
        return {
            "connected": False,
            "status": "reconnect_required",
            "has_calendar_scope": False,
            "has_meet_scope": False,
            "has_gmail_send_scope": False,
            "needs_reconnect": True,
        }

    has_cal = creds.has_scopes(["https://www.googleapis.com/auth/calendar.readonly"])
    has_meet = creds.has_scopes(["https://www.googleapis.com/auth/meetings.space.readonly"])
    has_gmail = creds.has_scopes(["https://www.googleapis.com/auth/gmail.send"])
    needs_reconnect = (creds.expired and not creds.refresh_token) or not (has_cal and has_meet)

    return {
        "connected": True,
        "status": "reconnect_required" if needs_reconnect else "connected",
        "has_calendar_scope": has_cal,
        "has_meet_scope": has_meet,
        "has_gmail_send_scope": has_gmail,
        "needs_reconnect": needs_reconnect,
    }


def load_user_credentials(
    google_email: str,
    required_scopes: list[str] | None = None,
) -> Credentials:
    path = _token_path_for_email(google_email)
    if not path.exists():
        raise HTTPException(
            status_code=401,
            detail="Google account not connected. Please sign in with Google via /auth/google/login.",
        )

    try:
        creds = Credentials.from_authorized_user_file(str(path))
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        raise HTTPException(
            status_code=401,
            detail="Stored Google credentials are invalid. Please reconnect via /auth/google/login.",
        ) from exc

    if creds.expired:
        if not creds.refresh_token:
            raise HTTPException(
                status_code=401,
                detail="Google authentication expired and no refresh token is available. Please reconnect via /auth/google/login.",
            )
        try:
            creds.refresh(GoogleRequest())
            path.write_text(creds.to_json(), encoding="utf-8")
        except RefreshError as exc:
            raise HTTPException(
                status_code=401,
                detail="Google authentication expired or was revoked. Please reconnect via /auth/google/login.",
            ) from exc
        except OSError as exc:
            logger.exception("Failed to update refreshed token for user.")
            raise HTTPException(
                status_code=500,
                detail="Token refreshed, but failed to persist updated credentials.",
            ) from exc

    if not creds.valid:
        raise HTTPException(
            status_code=401,
            detail="Google authentication is invalid or expired. Please reconnect via /auth/google/login.",
        )

    if required_scopes and not creds.has_scopes(required_scopes):
        missing = [scope for scope in required_scopes if not creds.has_scopes([scope])]
        raise HTTPException(
            status_code=403,
            detail=(
                "Missing required Google OAuth permission(s): "
                f"{', '.join(missing)}. Please reconnect via /auth/google/login."
            ),
        )

    return creds


def serialize_user(doc: dict[str, Any], include_connection: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "user_id": doc["user_id"],
        "google_email": doc["google_email"],
        "name": doc.get("name") or doc["google_email"].split("@")[0],
        "picture": doc.get("picture"),
        "google_sub": doc.get("google_sub"),
        "organization_id": doc.get("organization_id"),
        "role": doc["role"],
        "team_ids": list(doc.get("team_ids") or []),
        "status": doc.get("status", "active"),
        "created_at": doc.get("created_at"),
    }
    if include_connection:
        out["google_connection"] = get_google_connection_status(doc["google_email"])
    return out


def serialize_team(doc: dict[str, Any]) -> dict[str, Any]:
    manager_ids = list(doc.get("manager_ids") or [])
    reporting_manager_id = doc.get("reporting_manager_id") or doc.get("manager_id") or (manager_ids[0] if manager_ids else None)
    return {
        "team_id": doc["team_id"],
        "organization_id": doc["organization_id"],
        "team_name": doc["team_name"],
        "description": doc.get("description") or "",
        "reporting_manager_id": reporting_manager_id,
        "manager_id": reporting_manager_id,
        "spoc_id": doc.get("spoc_id"),
        "spoc_designation": doc.get("spoc_designation") or "",
        "manager_ids": manager_ids,
        "employee_ids": list(doc.get("employee_ids") or []),
        "assignment_history": list(doc.get("assignment_history") or []),
        "created_at": doc.get("created_at"),
    }


def serialize_org(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "organization_id": doc["organization_id"],
        "organization_name": doc["organization_name"],
        "timezone": doc.get("timezone") or "Asia/Kolkata",
        "created_at": doc.get("created_at"),
    }


def hash_invitation_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def serialize_invitation(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "invitation_id": doc["invitation_id"],
        "organization_id": doc["organization_id"],
        "code": doc.get("code"),
        "code_hint": doc.get("code_hint"),
        "role": doc["role"],
        "email": doc.get("email"),
        "team_id": doc.get("team_id"),
        "team_name": doc.get("team_name"),
        "manager_name": doc.get("manager_name"),
        "invited_by": doc.get("invited_by") or doc.get("created_by"),
        "template_id": doc.get("template_id"),
        "max_uses": doc.get("max_uses", 1),
        "used_count": doc.get("used_count", 0),
        "status": doc.get("status", "active"),
        "email_status": doc.get("email_status"),
        "email_error": doc.get("email_error"),
        "gmail_message_id": doc.get("gmail_message_id"),
        "delivery_attempts": doc.get("delivery_attempts", 0),
        "last_attempt_at": doc.get("last_attempt_at"),
        "expires_at": doc.get("expires_at"),
        "accepted_at": doc.get("accepted_at"),
        "created_by": doc.get("created_by"),
        "created_at": doc.get("created_at"),
    }


def serialize_access_request(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "request_id": doc["request_id"],
        "organization_id": doc.get("organization_id"),
        "organization_name": doc.get("organization_name") or "",
        "work_email": doc["work_email"],
        "full_name": doc.get("full_name") or "",
        "requested_role": doc["requested_role"],
        "job_title": doc.get("job_title") or "",
        "department": doc.get("department") or "",
        "team_name": doc.get("team_name") or "",
        "team_size": doc.get("team_size"),
        "invite_code_used": doc.get("invite_code_used"),
        "approved_role": doc.get("approved_role"),
        "status": doc.get("status", "pending"),
        "rejection_reason": doc.get("rejection_reason"),
        "reviewed_by": doc.get("reviewed_by"),
        "reviewed_at": doc.get("reviewed_at"),
        "created_at": doc.get("created_at"),
    }


def get_session_identity(request: Request) -> dict[str, Any]:
    email = normalize_email(request.session.get("google_email"))
    if not email:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in with Google.",
        )
    return {
        "google_email": email,
        "google_name": request.session.get("google_name"),
        "google_picture": request.session.get("google_picture"),
        "google_sub": request.session.get("google_sub"),
    }


def get_current_user(request: Request) -> dict[str, Any]:
    identity = get_session_identity(request)
    db: Database = get_db()
    user = db.users.find_one({"google_email": identity["google_email"]})
    if not user:
        raise HTTPException(
            status_code=403,
            detail="Your Google account is not yet registered in a Syntra organization. Contact your Admin for an invite.",
        )
    if user.get("status") == "disabled":
        raise HTTPException(
            status_code=403,
            detail="Your Syntra account has been disabled. Contact your organization Admin.",
        )

    # Activate an invited user on first verified Google sign-in and keep profile metadata fresh.
    updates: dict[str, Any] = {}
    if user.get("status") == "invited":
        updates["status"] = "active"
    if identity.get("google_name") and not user.get("name"):
        updates["name"] = identity["google_name"]
    if identity.get("google_picture") and identity["google_picture"] != user.get("picture"):
        updates["picture"] = identity["google_picture"]
    if identity.get("google_sub") and identity["google_sub"] != user.get("google_sub"):
        updates["google_sub"] = identity["google_sub"]
    if updates:
        db.users.update_one({"user_id": user["user_id"]}, {"$set": updates})
        user.update(updates)

    if user.get("role") not in VALID_ROLES:
        raise HTTPException(status_code=403, detail="Invalid role assigned to account.")

    return user


def require_roles(*allowed_roles: str):
    def _checker(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Forbidden. This action requires one of the following roles: {', '.join(allowed_roles)}.",
            )
        return user

    return _checker


def user_can_access_team(user: dict[str, Any], team: dict[str, Any]) -> bool:
    if user["organization_id"] != team["organization_id"]:
        return False
    role = user["role"]
    if role == "admin":
        return True
    if role == "manager":
        return user["user_id"] in (team.get("manager_ids") or [])
    if role == "employee":
        return user["user_id"] in (team.get("employee_ids") or [])
    return False


def get_accessible_teams(db: Database, user: dict[str, Any]) -> list[dict[str, Any]]:
    org_id = user["organization_id"]
    role = user["role"]
    if role == "admin":
        return list(db.teams.find({"organization_id": org_id}).sort("created_at", 1))
    if role == "manager":
        return list(
            db.teams.find({"organization_id": org_id, "manager_ids": user["user_id"]}).sort("created_at", 1)
        )
    return list(
        db.teams.find({"organization_id": org_id, "employee_ids": user["user_id"]}).sort("created_at", 1)
    )


def assign_user_to_team(db: Database, team: dict[str, Any], target_user: dict[str, Any], field: str) -> None:
    if field not in ("manager_ids", "employee_ids"):
        raise ValueError("Invalid team membership field.")
    membership_role = "manager" if field == "manager_ids" else "employee"
    db.teams.update_one(
        {"team_id": team["team_id"]},
        {"$addToSet": {field: target_user["user_id"]}},
    )
    db.users.update_one(
        {"user_id": target_user["user_id"]},
        {"$addToSet": {"team_ids": team["team_id"]}},
    )
    db.team_memberships.update_one(
        {"team_id": team["team_id"], "user_id": target_user["user_id"]},
        {
            "$set": {
                "organization_id": team["organization_id"],
                "membership_role": membership_role,
                "status": "active",
            },
            "$setOnInsert": {"joined_at": utc_now_iso()},
        },
        upsert=True,
    )


def remove_user_from_team(db: Database, team: dict[str, Any], target_user_id: str, field: str) -> None:
    if field not in ("manager_ids", "employee_ids"):
        raise ValueError("Invalid team membership field.")
    db.teams.update_one(
        {"team_id": team["team_id"]},
        {"$pull": {field: target_user_id}},
    )
    db.users.update_one(
        {"user_id": target_user_id},
        {"$pull": {"team_ids": team["team_id"]}},
    )
    db.team_memberships.delete_one(
        {"team_id": team["team_id"], "user_id": target_user_id}
    )


def participant_matches_user(participant: dict[str, Any], user: dict[str, Any]) -> bool:
    """Conservatively match a Google Meet participant record to a Syntra user."""
    if participant.get("user_type") != "signedin":
        return False

    # 1. Exact Google subject ID match when Meet exposes `users/{id}` matching `google_sub`.
    google_sub = (user.get("google_sub") or "").strip()
    identifier = (participant.get("identifier") or "").strip()
    if google_sub and identifier and identifier.rsplit("/", 1)[-1] == google_sub:
        return True

    # 2. Exact case-insensitive normalized display name match when name has at least 2 tokens
    #    (avoids false positives on common single first names like "Alex").
    user_name = re.sub(r"\s+", " ", (user.get("name") or "").strip()).lower()
    part_name = re.sub(r"\s+", " ", (participant.get("name") or "").strip()).lower()
    if user_name and part_name and " " in user_name and user_name == part_name:
        return True

    return False
