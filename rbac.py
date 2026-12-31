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


def _candidate_meeting_keys(meeting_id: str, session_doc: dict[str, Any] | None = None) -> list[str]:
    keys: list[str] = []
    for val in (
        meeting_id,
        (session_doc or {}).get("meeting_id"),
        (session_doc or {}).get("conference_record_id"),
    ):
        s = (val or "").strip() if isinstance(val, str) else ""
        if s and s not in keys:
            keys.append(s)
    return keys


def user_attended_meeting(
    db: Database,
    user: dict[str, Any],
    meeting_id: str,
    session_doc: dict[str, Any] | None = None,
) -> bool:
    """Return True if the user initiated, owns, or is a verified participant of the meeting."""
    org_id = user["organization_id"]
    uid = user["user_id"]

    if session_doc is not None:
        if session_doc.get("organization_id") and session_doc.get("organization_id") != org_id:
            return False
        if session_doc.get("initiated_by") == uid or session_doc.get("owner_user_id") == uid:
            return True

    keys = _candidate_meeting_keys(meeting_id, session_doc)
    if not keys:
        return False

    # Check if any session in this org for these keys was initiated/owned by this user
    if session_doc is None:
        for k in keys:
            for field in ("meeting_id", "conference_record_id"):
                for s in db.transcription_sessions.find({"organization_id": org_id, field: k}):
                    if s.get("initiated_by") == uid or s.get("owner_user_id") == uid:
                        return True

    # Check persisted meeting_participants records
    participants_col = getattr(db, "meeting_participants", None)
    if participants_col is None:
        return False

    for k in keys:
        direct_match = participants_col.find_one({
            "organization_id": org_id,
            "meeting_id": k,
            "matched_user_id": uid,
        })
        if direct_match:
            return True

        for part in participants_col.find(
            {"organization_id": org_id, "meeting_id": k},
            {"_id": 0, "user_type": 1, "identifier": 1, "name": 1, "display_name": 1},
        ):
            normalized_part = {
                "user_type": part.get("user_type"),
                "identifier": part.get("identifier"),
                "name": part.get("display_name") or part.get("name"),
            }
            if participant_matches_user(normalized_part, user):
                return True

    return False


def authorize_meeting_access(
    db: Database,
    user: dict[str, Any],
    meeting_id: str,
    *,
    team_id: str | None = None,
    session_doc: dict[str, Any] | None = None,
    allow_unassigned_own_calendar: bool = True,
) -> dict[str, Any] | None:
    """Enforce unified organization, team, and attendance RBAC for a meeting.

    Policy:
    - Cross-organization access is always denied (403).
    - Admin: sees every team, manager, and employee meeting in their organization.
    - Manager: sees meetings of their assigned teams and assigned team members only
      (plus their own unassigned calendar meetings when allow_unassigned_own_calendar=True).
    - Employee: sees meetings only if they personally attended, initiated, or own them.
    """
    org_id = user["organization_id"]
    uid = user["user_id"]
    role = user.get("role", "employee")
    mid = (meeting_id or "").strip()

    if session_doc is None and mid:
        session_doc = db.transcription_sessions.find_one(
            {"organization_id": org_id, "meeting_id": mid},
            {"_id": 0},
            sort=[("started_at", -1)],
        )
        if session_doc is None:
            session_doc = db.transcription_sessions.find_one(
                {"organization_id": org_id, "conference_record_id": mid},
                {"_id": 0},
                sort=[("started_at", -1)],
            )

    # Reject explicit cross-organization meeting IDs immediately
    if session_doc is not None and session_doc.get("organization_id") not in (None, org_id):
        raise HTTPException(status_code=403, detail="Forbidden. Cross-organization meeting access is denied.")

    keys = _candidate_meeting_keys(mid, session_doc)
    if session_doc is None and keys:
        for k in keys:
            for field in ("meeting_id", "conference_record_id"):
                for doc in db.transcription_sessions.find({field: k}, {"organization_id": 1}):
                    if doc.get("organization_id") and doc.get("organization_id") != org_id:
                        raise HTTPException(status_code=403, detail="Forbidden. This meeting belongs to another organization.")
        assignments_col = getattr(db, "meeting_assignments", None)
        if assignments_col is not None:
            for k in keys:
                for doc in assignments_col.find({"meeting_key": k}, {"organization_id": 1}):
                    if doc.get("organization_id") and doc.get("organization_id") != org_id:
                        raise HTTPException(status_code=403, detail="Forbidden. This meeting belongs to another organization.")

    assignment = None
    assignments_col = getattr(db, "meeting_assignments", None)
    if keys and assignments_col is not None:
        for k in keys:
            assignment = assignments_col.find_one(
                {"organization_id": org_id, "meeting_key": k},
                {"_id": 0},
            )
            if assignment is not None:
                break

    effective_team_id = team_id or (session_doc.get("team_id") if session_doc else None) or (assignment.get("team_id") if assignment else None)

    if role == "admin":
        return session_doc

    if role == "manager":
        accessible_teams = get_accessible_teams(db, user)
        accessible_team_ids = {t["team_id"] for t in accessible_teams}
        if effective_team_id:
            if effective_team_id not in accessible_team_ids:
                raise HTTPException(
                    status_code=403,
                    detail="Forbidden. You do not have access to this team's meeting.",
                )
            return session_doc

        if session_doc is not None:
            team_member_ids: set[str] = {uid}
            for t in accessible_teams:
                team_member_ids.update(t.get("manager_ids", []))
                team_member_ids.update(t.get("employee_ids", []))
            if (
                session_doc.get("initiated_by") in team_member_ids
                or session_doc.get("owner_user_id") in team_member_ids
                or user_attended_meeting(db, user, mid, session_doc)
            ):
                return session_doc
            raise HTTPException(
                status_code=403,
                detail="Forbidden. You can only access meetings of your assigned teams or team members.",
            )

        if not allow_unassigned_own_calendar:
            raise HTTPException(status_code=403, detail="Forbidden. Meeting access denied.")
        return None

    # Employee policy: must belong to the team (if assigned) AND must have attended/initiated/owned the meeting
    if effective_team_id:
        team = db.teams.find_one({"team_id": effective_team_id, "organization_id": org_id})
        if team and not user_can_access_team(user, team):
            raise HTTPException(
                status_code=403,
                detail="Forbidden. You do not have access to this team's meeting.",
            )

    participants_col = getattr(db, "meeting_participants", None)
    has_persisted_participants = bool(
        keys
        and participants_col is not None
        and any(
            participants_col.find_one({"organization_id": org_id, "meeting_id": k}, {"_id": 1})
            for k in keys
        )
    )
    if session_doc is not None or has_persisted_participants:
        if not user_attended_meeting(db, user, mid, session_doc):
            raise HTTPException(
                status_code=403,
                detail="Forbidden. Employees can only access meetings they attended.",
            )
        return session_doc

    if not allow_unassigned_own_calendar:
        raise HTTPException(
            status_code=403,
            detail="Forbidden. Employees can only access meetings they attended.",
        )
    return None


def filter_meetings_for_user(
    db: Database,
    user: dict[str, Any],
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Filter a list of MeetingItem dicts using the unified RBAC policy."""
    role = user.get("role", "employee")
    if role == "admin":
        return list(items)

    uid = user["user_id"]
    accessible_teams = get_accessible_teams(db, user)
    accessible_team_ids = {t["team_id"] for t in accessible_teams}

    if role == "manager":
        team_member_ids: set[str] = {uid}
        for t in accessible_teams:
            team_member_ids.update(t.get("manager_ids", []))
            team_member_ids.update(t.get("employee_ids", []))
        visible: list[dict[str, Any]] = []
        for item in items:
            tid = item.get("team_id")
            owner_uid = item.get("owner_user_id") or (item.get("owner") or {}).get("user_id")
            if tid in accessible_team_ids:
                visible.append(item)
            elif tid is None and (owner_uid is None or owner_uid in team_member_ids or item.get("attended_by_current_user")):
                visible.append(item)
        return visible

    # Employee: only meetings they personally attended (for completed) or own calendar/Meet events
    visible = []
    for item in items:
        tid = item.get("team_id")
        if tid is not None and tid not in accessible_team_ids:
            continue
        mid = (item.get("conference_record_id") or item.get("meeting_id") or "").strip()
        owner_uid = item.get("owner_user_id") or (item.get("owner") or {}).get("user_id")
        is_completed = item.get("status") == "completed"
        if is_completed:
            # Completed Meet conferences fetched from the employee's own `/conferenceRecords` belong to them
            if (
                item.get("attended_by_current_user") is True
                or (item.get("source") == "meet" and owner_uid == uid)
                or (mid and user_attended_meeting(db, user, mid))
            ):
                visible.append(item)
        else:
            if (
                item.get("attended_by_current_user") is True
                or owner_uid == uid
                or (mid and user_attended_meeting(db, user, mid))
            ):
                visible.append(item)
    return visible
