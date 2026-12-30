import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from db import ensure_indexes, get_db
from gmail_service import (
    INVITATION_TEMPLATES,
    list_invitation_templates,
    send_team_invitation_email,
)
from rbac import (
    assign_user_to_team,
    get_accessible_teams,
    get_current_user,
    get_google_connection_status,
    hash_invitation_token,
    load_user_credentials,
    new_id,
    normalize_email,
    require_roles,
    serialize_invitation,
    serialize_org,
    serialize_team,
    serialize_user,
    user_can_access_team,
    utc_now_iso,
)

logger = logging.getLogger("syntra.team_onboarding")

router = APIRouter()

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000").strip().rstrip("/")
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
TemplateId = Literal["professional", "friendly", "short_direct", "formal_corporate"]
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def _generate_invitation_code() -> str:
    """Generate a cryptographically random, human-readable code (never a DB ID)."""
    part1 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    part2 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    return f"SYN-{part1}-{part2}"


def _lookup_employee_name(db: Any, email: str) -> str | None:
    """Return real known name from users or access_requests; never invent a name from an email."""
    user = db.users.find_one({"google_email": email})
    if user and (user.get("name") or "").strip():
        return user["name"].strip()
    req = db.access_requests.find_one({"work_email": email})
    if req and (req.get("full_name") or "").strip():
        return req["full_name"].strip()
    return None


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class CreateTeamWithInvitesRequest(BaseModel):
    team_name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)
    manager_id: str | None = Field(default=None, max_length=100)
    reporting_manager_id: str | None = Field(default=None, max_length=100)
    spoc_id: str | None = Field(default=None, max_length=100)
    spoc_designation: str = Field(default="", max_length=120)
    employee_emails: list[str] = Field(default_factory=list)
    template_id: TemplateId = "professional"
    expires_in_days: int = Field(default=7, ge=1, le=60)


class UpdateTeamRequest(BaseModel):
    team_name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=400)
    manager_id: str | None = Field(default=None, max_length=100)
    reporting_manager_id: str | None = Field(default=None, max_length=100)
    spoc_id: str | None = Field(default=None, max_length=100)
    spoc_designation: str | None = Field(default=None, max_length=120)


class AddTeamInvitesRequest(BaseModel):
    employee_emails: list[str] = Field(min_length=1)
    template_id: TemplateId = "professional"
    expires_in_days: int = Field(default=7, ge=1, le=60)


class ResendInvitationRequest(BaseModel):
    template_id: TemplateId | None = None


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=8, max_length=256)


class PushSubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1024)
    keys: dict[str, str] = Field(default_factory=dict)


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1024)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------
def _format_expiry_ist(iso_value: str) -> str:
    import main as app_main

    return app_main._format_ist(iso_value) or iso_value


def _create_and_send_team_invite(
    db: Any,
    admin_user: dict[str, Any],
    org: dict[str, Any],
    team: dict[str, Any],
    manager_doc: dict[str, Any] | None,
    recipient_email: str,
    template_id: str = "professional",
    expires_in_days: int = 7,
) -> dict[str, Any]:
    email = normalize_email(recipient_email)
    if not _EMAIL_RE.match(email):
        return {
            "email": recipient_email,
            "status": "skipped",
            "email_sent": False,
            "needs_gmail_consent": False,
            "reason": "Invalid email address format.",
        }

    # Skip if already an active member of this exact team.
    existing_user = db.users.find_one({"google_email": email})
    if existing_user and existing_user["user_id"] in (team.get("employee_ids") or []):
        return {
            "email": email,
            "status": "already_member",
            "email_sent": False,
            "needs_gmail_consent": False,
            "reason": "User is already a member of this team.",
        }

    # Safely revoke any prior pending invitation for the same team + email before issuing a fresh one.
    db.invitations.update_many(
        {
            "organization_id": org["organization_id"],
            "team_id": team["team_id"],
            "email": email,
            "status": {"$in": ["pending", "active"]},
        },
        {"$set": {"status": "revoked", "revoked_at": utc_now_iso()}},
    )

    # Guarantee unique invitation code hash (retry on astronomically rare collision).
    raw_code = _generate_invitation_code()
    code_hash = hash_invitation_token(raw_code)
    for _ in range(5):
        if not db.invitations.find_one({"code_hash": code_hash}):
            break
        raw_code = _generate_invitation_code()
        code_hash = hash_invitation_token(raw_code)

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_invitation_token(raw_token)
    expires_at = (
        (datetime.now(timezone.utc) + timedelta(days=expires_in_days))
        .isoformat()
        .replace("+00:00", "Z")
    )
    expires_formatted = _format_expiry_ist(expires_at)
    invite_url = f"{FRONTEND_URL}/invitations/accept?token={raw_token}"

    manager_name = manager_doc.get("name") if manager_doc else None
    employee_name = _lookup_employee_name(db, email)
    resolved_template = template_id if template_id in INVITATION_TEMPLATES else "professional"
    attempt_at = utc_now_iso()

    send_result = send_team_invitation_email(
        sender_google_email=admin_user["google_email"],
        sender_name=admin_user.get("name") or admin_user["google_email"],
        recipient_email=email,
        organization_name=org["organization_name"],
        team_name=team["team_name"],
        manager_name=manager_name,
        invitation_code=raw_code,
        expires_at_formatted=expires_formatted,
        template_id=resolved_template,
        employee_name=employee_name,
        invite_url=invite_url,
    )

    # Store ONLY SHA-256 hashes (code_hash, token_hash) — never raw invitation codes or tokens in MongoDB.
    # Omit the `code` key entirely so sparse unique index ignores team email invitations cleanly.
    inv_doc = {
        "invitation_id": new_id("inv"),
        "organization_id": org["organization_id"],
        "team_id": team["team_id"],
        "team_name": team["team_name"],
        "manager_name": manager_name,
        "code_hash": code_hash,
        "code_hint": f"SYN-••••-{raw_code[-4:]}",
        "email": email,
        "employee_name": employee_name,
        "role": "employee",
        "invited_by": admin_user["user_id"],
        "created_by": admin_user["user_id"],
        "template_id": resolved_template,
        "token_hash": token_hash,
        "status": "pending",
        "email_status": (
            "sent"
            if send_result["sent"]
            else ("gmail_not_connected" if send_result["needs_gmail_consent"] else "failed")
        ),
        "email_error": send_result.get("error"),
        "gmail_message_id": send_result.get("message_id"),
        "delivery_attempts": 1,
        "last_attempt_at": attempt_at,
        "max_uses": 1,
        "used_count": 0,
        "expires_at": expires_at,
        "accepted_at": None,
        "created_at": utc_now_iso(),
    }
    db.invitations.insert_one(inv_doc)

    result = {
        **serialize_invitation(inv_doc),
        "email_sent": send_result["sent"],
        "needs_gmail_consent": send_result["needs_gmail_consent"],
    }
    # Surface raw code/link ONCE in the immediate response ONLY when Gmail sending failed
    # so Admin can retry or share manually during testing; never persisted raw in MongoDB.
    if not send_result["sent"]:
        result["manual_invite_code"] = raw_code
        result["manual_invite_url"] = invite_url
    return result


def _mark_expired_if_needed(db: Any, inv: dict[str, Any]) -> dict[str, Any]:
    if inv.get("status") not in ("pending", "active"):
        return inv
    expires_at = inv.get("expires_at")
    if not expires_at:
        return inv
    try:
        exp_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        if exp_dt < datetime.now(timezone.utc):
            db.invitations.update_one(
                {"invitation_id": inv["invitation_id"]},
                {"$set": {"status": "expired"}},
            )
            inv["status"] = "expired"
    except ValueError:
        pass
    return inv


def _create_notification(
    db: Any,
    user_id: str,
    organization_id: str,
    notif_type: str,
    title: str,
    message: str,
    related_meeting_id: str | None = None,
    dedupe_key: str | None = None,
) -> bool:
    if dedupe_key and db.notifications.find_one({"user_id": user_id, "dedupe_key": dedupe_key}):
        return False
    db.notifications.insert_one({
        "notification_id": new_id("ntf"),
        "user_id": user_id,
        "organization_id": organization_id,
        "type": notif_type,
        "title": title,
        "message": message,
        "related_meeting_id": related_meeting_id,
        "dedupe_key": dedupe_key,
        "read_status": False,
        "created_at": utc_now_iso(),
    })
    return True


# ---------------------------------------------------------------------------
# Invitation Email Templates
# ---------------------------------------------------------------------------
@router.get("/invitations/templates")
def get_invitation_templates(user: dict[str, Any] = Depends(require_roles("admin"))):
    return {"templates": list_invitation_templates()}


# ---------------------------------------------------------------------------
# Admin: Create Team + Assign Existing Manager + Send Employee Invitations
# ---------------------------------------------------------------------------
@router.post("/admin/teams/create-with-invites", status_code=201)
def admin_create_team_with_invites(
    body: CreateTeamWithInvitesRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found.")

    clean_manager_id = (body.reporting_manager_id or body.manager_id or "").strip() or None
    manager_doc = None
    if clean_manager_id:
        manager_doc = db.users.find_one({
            "user_id": clean_manager_id,
            "organization_id": org_id,
            "role": "manager",
        })
        if not manager_doc:
            raise HTTPException(
                status_code=404,
                detail="Selected Reporting Manager was not found in your organization.",
            )

    clean_spoc_id = (body.spoc_id or "").strip() or None
    spoc_doc = None
    if clean_spoc_id:
        spoc_doc = db.users.find_one({
            "user_id": clean_spoc_id,
            "organization_id": org_id,
        })
        if not spoc_doc:
            raise HTTPException(
                status_code=404,
                detail="Selected SPOC was not found in your organization.",
            )

    now_iso = utc_now_iso()
    history = []
    if manager_doc:
        history.append({
            "role_label": "Reporting Manager",
            "user_id": manager_doc["user_id"],
            "user_name": manager_doc.get("name") or manager_doc["google_email"],
            "assigned_by": user["user_id"],
            "assigned_at": now_iso,
        })
    if spoc_doc:
        history.append({
            "role_label": "SPOC",
            "user_id": spoc_doc["user_id"],
            "user_name": spoc_doc.get("name") or spoc_doc["google_email"],
            "assigned_by": user["user_id"],
            "assigned_at": now_iso,
        })

    team_doc = {
        "team_id": new_id("team"),
        "organization_id": org_id,
        "team_name": body.team_name.strip(),
        "description": body.description.strip(),
        "reporting_manager_id": manager_doc["user_id"] if manager_doc else None,
        "manager_id": manager_doc["user_id"] if manager_doc else None,
        "spoc_id": spoc_doc["user_id"] if spoc_doc else None,
        "spoc_designation": body.spoc_designation.strip(),
        "manager_ids": [],
        "employee_ids": [],
        "assignment_history": history,
        "created_by": user["user_id"],
        "created_at": now_iso,
    }
    db.teams.insert_one(team_doc)

    if manager_doc:
        assign_user_to_team(db, team_doc, manager_doc, "manager_ids")
        _create_notification(
            db,
            user_id=manager_doc["user_id"],
            organization_id=org_id,
            notif_type="team_assigned",
            title=f"Assigned to {team_doc['team_name']}",
            message=f"You have been assigned as Manager of {team_doc['team_name']}.",
            dedupe_key=f"team_mgr_{team_doc['team_id']}_{manager_doc['user_id']}",
        )

    deduped_emails = list(dict.fromkeys(e.strip().lower() for e in body.employee_emails if e.strip()))
    invite_results = [
        _create_and_send_team_invite(
            db=db,
            admin_user=user,
            org=org,
            team=team_doc,
            manager_doc=manager_doc,
            recipient_email=email,
            template_id=body.template_id,
            expires_in_days=body.expires_in_days,
        )
        for email in deduped_emails
    ]

    refreshed_team = db.teams.find_one({"team_id": team_doc["team_id"]})
    gmail_status = get_google_connection_status(user["google_email"])
    return {
        "team": serialize_team(refreshed_team),
        "manager": serialize_user(manager_doc) if manager_doc else None,
        "template_id": body.template_id,
        "invitations": invite_results,
        "gmail_send_connected": gmail_status["has_gmail_send_scope"],
        "emails_sent_count": sum(1 for r in invite_results if r.get("email_sent")),
        "emails_failed_count": sum(
            1
            for r in invite_results
            if not r.get("email_sent")
            and r.get("status") not in ("skipped", "already_member")
            and not r.get("needs_gmail_consent")
        ),
        "emails_skipped_count": sum(
            1 for r in invite_results if r.get("status") in ("skipped", "already_member")
        ),
        "emails_pending_gmail_count": sum(1 for r in invite_results if r.get("needs_gmail_consent")),
    }


@router.patch("/admin/teams/{team_id}")
def admin_update_team(
    team_id: str,
    body: UpdateTeamRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    org_id = user["organization_id"]
    team = db.teams.find_one({"team_id": team_id, "organization_id": org_id})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")

    updates: dict[str, Any] = {}
    if body.team_name is not None:
        updates["team_name"] = body.team_name.strip()
    if body.description is not None:
        updates["description"] = body.description.strip()

    requested_rm_id = body.reporting_manager_id if body.reporting_manager_id is not None else body.manager_id
    history_entries = list(team.get("assignment_history") or [])
    now_iso = utc_now_iso()

    if requested_rm_id is not None:
        if requested_rm_id == "":
            for old_mid in (team.get("manager_ids") or []):
                db.users.update_one({"user_id": old_mid}, {"$pull": {"team_ids": team_id}})
                db.team_memberships.delete_one({"team_id": team_id, "user_id": old_mid})
            updates["reporting_manager_id"] = None
            updates["manager_id"] = None
            updates["manager_ids"] = []
        else:
            new_mgr = db.users.find_one({
                "user_id": requested_rm_id,
                "organization_id": org_id,
                "role": "manager",
            })
            if not new_mgr:
                raise HTTPException(status_code=404, detail="Reporting Manager not found in your organization.")
            for old_mid in (team.get("manager_ids") or []):
                if old_mid != new_mgr["user_id"]:
                    db.users.update_one({"user_id": old_mid}, {"$pull": {"team_ids": team_id}})
                    db.team_memberships.delete_one({"team_id": team_id, "user_id": old_mid})
            updates["reporting_manager_id"] = new_mgr["user_id"]
            updates["manager_id"] = new_mgr["user_id"]
            updates["manager_ids"] = [new_mgr["user_id"]]
            db.users.update_one({"user_id": new_mgr["user_id"]}, {"$addToSet": {"team_ids": team_id}})
            db.team_memberships.update_one(
                {"team_id": team_id, "user_id": new_mgr["user_id"]},
                {
                    "$set": {"organization_id": org_id, "membership_role": "manager", "status": "active"},
                    "$setOnInsert": {"joined_at": now_iso},
                },
                upsert=True,
            )
            history_entries.append({
                "role_label": "Reporting Manager",
                "user_id": new_mgr["user_id"],
                "user_name": new_mgr.get("name") or new_mgr["google_email"],
                "assigned_by": user["user_id"],
                "assigned_at": now_iso,
            })
            _create_notification(
                db,
                user_id=new_mgr["user_id"],
                organization_id=org_id,
                notif_type="team_assigned",
                title=f"Assigned to {team['team_name']}",
                message=f"You are now the Reporting Manager of {team['team_name']}.",
                dedupe_key=f"team_rm_{team_id}_{new_mgr['user_id']}_{now_iso}",
            )

    if body.spoc_id is not None:
        if body.spoc_id == "":
            updates["spoc_id"] = None
        else:
            spoc_doc = db.users.find_one({"user_id": body.spoc_id, "organization_id": org_id})
            if not spoc_doc:
                raise HTTPException(status_code=404, detail="SPOC user not found in your organization.")
            # SPOC is strictly an organizational designation — never modifies RBAC role or grants Manager access.
            updates["spoc_id"] = spoc_doc["user_id"]
            history_entries.append({
                "role_label": "SPOC",
                "user_id": spoc_doc["user_id"],
                "user_name": spoc_doc.get("name") or spoc_doc["google_email"],
                "assigned_by": user["user_id"],
                "assigned_at": now_iso,
            })

    if body.spoc_designation is not None:
        updates["spoc_designation"] = body.spoc_designation.strip()

    if history_entries != list(team.get("assignment_history") or []):
        updates["assignment_history"] = history_entries[-25:]

    if updates:
        db.teams.update_one({"team_id": team_id}, {"$set": updates})

    updated = db.teams.find_one({"team_id": team_id})
    return {"team": serialize_team(updated)}


@router.post("/admin/teams/{team_id}/invitations", status_code=201)
def admin_add_team_invitations(
    team_id: str,
    body: AddTeamInvitesRequest,
    user: dict[str, Any] = Depends(require_roles("admin", "manager")),
):
    """Add new employees to a team — permitted for Admin and that team's assigned Reporting Manager ONLY."""
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    team = db.teams.find_one({"team_id": team_id, "organization_id": org_id})
    if not team or not org:
        raise HTTPException(status_code=404, detail="Team not found.")

    if not user_can_access_team(user, team):
        raise HTTPException(
            status_code=403,
            detail="Forbidden. You can only invite employees to teams assigned to you.",
        )

    manager_id = team.get("reporting_manager_id") or team.get("manager_id") or ((team.get("manager_ids") or [None])[0])
    manager_doc = db.users.find_one({"user_id": manager_id}) if manager_id else None

    # Use Admin's connected Gmail sender when available if the caller is a Reporting Manager without Gmail consent.
    sender_user = user
    if user["role"] == "manager" and not get_google_connection_status(user["google_email"])["has_gmail_send_scope"]:
        org_admin = db.users.find_one({"organization_id": org_id, "role": "admin", "status": "active"})
        if org_admin and get_google_connection_status(org_admin["google_email"])["has_gmail_send_scope"]:
            sender_user = org_admin

    deduped = list(dict.fromkeys(e.strip().lower() for e in body.employee_emails if e.strip()))
    results = [
        _create_and_send_team_invite(
            db=db,
            admin_user=sender_user,
            org=org,
            team=team,
            manager_doc=manager_doc,
            recipient_email=email,
            template_id=body.template_id,
            expires_in_days=body.expires_in_days,
        )
        for email in deduped
    ]
    return {
        "invitations": results,
        "emails_sent_count": sum(1 for r in results if r.get("email_sent")),
        "emails_failed_count": sum(
            1
            for r in results
            if not r.get("email_sent")
            and r.get("status") not in ("skipped", "already_member")
            and not r.get("needs_gmail_consent")
        ),
        "emails_skipped_count": sum(
            1 for r in results if r.get("status") in ("skipped", "already_member")
        ),
        "emails_pending_gmail_count": sum(1 for r in results if r.get("needs_gmail_consent")),
    }


@router.get("/admin/invitations/team")
def admin_list_team_invitations(
    status: str | None = Query(default=None),
    team_id: str | None = Query(default=None),
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    query: dict[str, Any] = {"organization_id": user["organization_id"]}
    if team_id:
        query["team_id"] = team_id

    docs = list(db.invitations.find(query).sort("created_at", -1))
    hydrated = []
    for doc in docs:
        doc = _mark_expired_if_needed(db, doc)
        if status and doc.get("status") != status:
            continue
        hydrated.append(serialize_invitation(doc))

    return {
        "total_invitations": len(hydrated),
        "invitations": hydrated,
    }


@router.post("/admin/invitations/{invitation_id}/resend")
def admin_resend_invitation(
    invitation_id: str,
    body: ResendInvitationRequest | None = None,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    old_inv = db.invitations.find_one({"invitation_id": invitation_id, "organization_id": org_id})
    if not old_inv or not org:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    if old_inv.get("status") == "accepted":
        raise HTTPException(status_code=400, detail="Cannot resend an already accepted invitation.")

    team = db.teams.find_one({"team_id": old_inv.get("team_id"), "organization_id": org_id})
    if not team:
        raise HTTPException(status_code=404, detail="Associated team no longer exists.")

    manager_id = team.get("manager_id") or ((team.get("manager_ids") or [None])[0])
    manager_doc = db.users.find_one({"user_id": manager_id}) if manager_id else None
    template_id = (body.template_id if body and body.template_id else old_inv.get("template_id")) or "professional"

    result = _create_and_send_team_invite(
        db=db,
        admin_user=user,
        org=org,
        team=team,
        manager_doc=manager_doc,
        recipient_email=old_inv["email"],
        template_id=template_id,
    )
    return {"invitation": result}


@router.post("/admin/invitations/{invitation_id}/revoke")
def admin_revoke_team_invitation(
    invitation_id: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    inv = db.invitations.find_one({
        "invitation_id": invitation_id,
        "organization_id": user["organization_id"],
    })
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    if inv.get("status") == "accepted":
        raise HTTPException(status_code=400, detail="Cannot revoke an already accepted invitation.")
    db.invitations.update_one(
        {"invitation_id": invitation_id},
        {"$set": {"status": "revoked", "revoked_at": utc_now_iso()}},
    )
    return {"invitation_id": invitation_id, "status": "revoked"}


# ---------------------------------------------------------------------------
# Employee Invitation Preview & Protected Email-Verified Acceptance
# ---------------------------------------------------------------------------
@router.get("/invitations/preview")
def preview_invitation(token: str = Query(min_length=16, max_length=256), request: Request = None):
    db = get_db()
    token_hash = hash_invitation_token(token.strip())
    inv = db.invitations.find_one({"token_hash": token_hash})
    if not inv:
        return {"valid": False, "status": "not_found", "message": "This invitation link is invalid."}

    inv = _mark_expired_if_needed(db, inv)
    status = inv.get("status", "pending")
    org = db.organizations.find_one({"organization_id": inv["organization_id"]})
    team = db.teams.find_one({"team_id": inv.get("team_id")}) if inv.get("team_id") else None
    manager_name = inv.get("manager_name")
    if not manager_name and team:
        mid = team.get("manager_id") or ((team.get("manager_ids") or [None])[0])
        if mid:
            mgr = db.users.find_one({"user_id": mid})
            manager_name = mgr.get("name") if mgr else None

    session_email = normalize_email(request.session.get("google_email")) if request is not None else ""
    invited_email = normalize_email(inv.get("email"))
    account_mismatch = bool(session_email and invited_email and session_email != invited_email)

    valid = status in ("pending", "active")
    message = None
    if status == "accepted":
        message = "This invitation has already been accepted."
    elif status == "expired":
        message = "This invitation has expired. Please contact your organization Admin for a new link."
    elif status == "revoked":
        message = "This invitation has been revoked. Please contact your organization Admin."

    return {
        "valid": valid,
        "status": status,
        "message": message,
        "organization_name": org["organization_name"] if org else None,
        "team_name": team["team_name"] if team else inv.get("team_name"),
        "manager_name": manager_name,
        "role": inv.get("role", "employee"),
        "invited_email": invited_email,
        "expires_at": inv.get("expires_at"),
        "expires_at_formatted": _format_expiry_ist(inv["expires_at"]) if inv.get("expires_at") else None,
        "signed_in_email": session_email or None,
        "account_mismatch": account_mismatch,
    }


@router.post("/invitations/accept")
def accept_invitation(body: AcceptInvitationRequest, request: Request):
    session_email = normalize_email(request.session.get("google_email"))
    if not session_email:
        raise HTTPException(
            status_code=401,
            detail="Please sign in with Google to accept this invitation.",
        )

    db = get_db()
    ensure_indexes(db)
    token_hash = hash_invitation_token(body.token.strip())
    inv = db.invitations.find_one({"token_hash": token_hash})
    if not inv:
        raise HTTPException(status_code=404, detail="Invalid invitation token.")

    inv = _mark_expired_if_needed(db, inv)
    if inv.get("status") == "accepted":
        raise HTTPException(status_code=400, detail="This invitation has already been used.")
    if inv.get("status") == "expired":
        raise HTTPException(status_code=400, detail="This invitation has expired. Request a new invitation from your Admin.")
    if inv.get("status") == "revoked":
        raise HTTPException(status_code=400, detail="This invitation was revoked by your Admin.")

    invited_email = normalize_email(inv.get("email"))
    if invited_email and session_email != invited_email:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Account mismatch: this invitation was sent to {invited_email}, "
                f"but you are signed in as {session_email}. Please switch Google accounts."
            ),
        )

    org_id = inv["organization_id"]
    team = db.teams.find_one({"team_id": inv.get("team_id"), "organization_id": org_id})
    if not team:
        raise HTTPException(status_code=404, detail="The invited team no longer exists.")

    existing_user = db.users.find_one({"google_email": session_email})
    if existing_user:
        if existing_user["organization_id"] != org_id:
            raise HTTPException(
                status_code=409,
                detail="Your account already belongs to a different Syntra organization.",
            )
        user_doc = existing_user
        updates: dict[str, Any] = {}
        if user_doc.get("status") == "invited":
            updates["status"] = "active"
        if request.session.get("google_name") and not user_doc.get("name"):
            updates["name"] = request.session["google_name"]
        if request.session.get("google_picture"):
            updates["picture"] = request.session["google_picture"]
        if request.session.get("google_sub"):
            updates["google_sub"] = request.session["google_sub"]
        if updates:
            db.users.update_one({"user_id": user_doc["user_id"]}, {"$set": updates})
            user_doc.update(updates)
    else:
        role = inv["role"] if inv.get("role") in ("employee", "manager") else "employee"
        user_doc = {
            "user_id": new_id("usr"),
            "google_email": session_email,
            "name": request.session.get("google_name") or session_email.split("@")[0],
            "picture": request.session.get("google_picture"),
            "google_sub": request.session.get("google_sub"),
            "organization_id": org_id,
            "role": role,
            "team_ids": [],
            "status": "active",
            "created_at": utc_now_iso(),
        }
        db.users.insert_one(user_doc)

    # Prevent duplicate membership and attach cleanly using existing source-of-truth helpers.
    field = "manager_ids" if user_doc["role"] == "manager" else "employee_ids"
    assign_user_to_team(db, team, user_doc, field)

    # Single-use mark accepted.
    db.invitations.update_one(
        {"invitation_id": inv["invitation_id"]},
        {
            "$set": {
                "status": "accepted",
                "used_count": inv.get("used_count", 0) + 1,
                "accepted_at": utc_now_iso(),
                "accepted_by": user_doc["user_id"],
            }
        },
    )

    _create_notification(
        db,
        user_id=user_doc["user_id"],
        organization_id=org_id,
        notif_type="welcome_team",
        title=f"Welcome to {team['team_name']}",
        message=f"You have joined {team['team_name']} on Syntra.",
        dedupe_key=f"welcome_{team['team_id']}_{user_doc['user_id']}",
    )

    updated_user = db.users.find_one({"user_id": user_doc["user_id"]})
    org = db.organizations.find_one({"organization_id": org_id})
    return {
        "status": "accepted",
        "user": serialize_user(updated_user, include_connection=True),
        "organization": serialize_org(org) if org else None,
        "team": serialize_team(team),
    }


# ---------------------------------------------------------------------------
# Team Summaries & Detailed Overview (Reporting Manager + SPOC + Invites)
# ---------------------------------------------------------------------------
def _mini_user(doc: dict[str, Any] | None, extra: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if not doc:
        return None
    out = {
        "user_id": doc["user_id"],
        "name": doc.get("name") or doc["google_email"].split("@")[0],
        "google_email": doc["google_email"],
        "picture": doc.get("picture"),
        "role": doc["role"],
        "status": doc.get("status", "active"),
    }
    if extra:
        out.update(extra)
    return out


def _build_team_summary(
    db: Any,
    team: dict[str, Any],
    org: dict[str, Any] | None,
    user_map: dict[str, dict[str, Any]],
    *,
    include_invitations: bool,
) -> dict[str, Any]:
    rm_id = team.get("reporting_manager_id") or team.get("manager_id") or ((team.get("manager_ids") or [None])[0])
    spoc_id = team.get("spoc_id")
    rm_doc = user_map.get(rm_id) if rm_id else None
    spoc_doc = user_map.get(spoc_id) if spoc_id else None

    # Active team members ONLY (never pending invitations or unaccepted users).
    active_emp_ids = list(team.get("employee_ids") or [])
    for mem in db.team_memberships.find({
        "team_id": team["team_id"],
        "organization_id": team["organization_id"],
        "membership_role": "employee",
        "status": "active",
    }):
        uid = mem.get("user_id")
        if uid and uid not in active_emp_ids:
            active_emp_ids.append(uid)

    active_employees = []
    for eid in active_emp_ids:
        u = user_map.get(eid)
        if u and u.get("status") == "active":
            active_employees.append(_mini_user(u))

    active_managers = []
    for mid in team.get("manager_ids") or []:
        u = user_map.get(mid)
        if u and u.get("status") == "active":
            active_managers.append(_mini_user(u))

    out: dict[str, Any] = {
        "team_id": team["team_id"],
        "organization_id": team["organization_id"],
        "organization_name": org["organization_name"] if org else "",
        "team_name": team["team_name"],
        "description": team.get("description") or "",
        "created_at": team.get("created_at"),
        "reporting_manager": _mini_user(rm_doc),
        "spoc": _mini_user(spoc_doc, {"designation": team.get("spoc_designation") or ""}) if spoc_doc else None,
        "spoc_designation": team.get("spoc_designation") or "",
        "managers": active_managers,
        "employees": active_employees,
        "active_members_count": len(active_employees),
        "total_members": len(active_managers) + len(active_employees),
        "assignment_history": list(team.get("assignment_history") or []) if include_invitations else [],
    }

    if include_invitations:
        raw_invites = list(
            db.invitations.find({
                "organization_id": team["organization_id"],
                "team_id": team["team_id"],
            }).sort("created_at", -1)
        )
        invites_out = []
        accepted = pending = expired = revoked = failed = 0
        for inv in raw_invites:
            inv = _mark_expired_if_needed(db, inv)
            st = inv.get("status", "pending")
            em_st = inv.get("email_status")
            if st == "accepted":
                accepted += 1
            elif st in ("pending", "active"):
                pending += 1
                if em_st == "failed":
                    failed += 1
            elif st == "expired":
                expired += 1
            elif st == "revoked":
                revoked += 1
            emp_name = inv.get("employee_name") or _lookup_employee_name(db, normalize_email(inv.get("email")))
            invites_out.append({
                **serialize_invitation(inv),
                "employee_name": emp_name,
            })

        total_tracked = accepted + pending
        out["invitation_stats"] = {
            "invited_total": accepted + pending + expired + revoked,
            "accepted_count": accepted,
            "pending_count": pending,
            "expired_count": expired,
            "revoked_count": revoked,
            "failed_count": failed,
            "active_tracked_total": total_tracked,
            "is_fully_onboarded": bool(rm_doc) and total_tracked > 0 and pending == 0 and accepted == total_tracked,
        }
        out["invitations"] = invites_out

    return out


@router.get("/admin/teams/summaries")
def list_team_summaries(user: dict[str, Any] = Depends(require_roles("admin", "manager"))):
    """Return rich team summary cards scoped to the caller's authorized teams."""
    db = get_db()
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    teams = get_accessible_teams(db, user)
    users = list(db.users.find({"organization_id": org_id}))
    user_map = {u["user_id"]: u for u in users}

    summaries = [
        _build_team_summary(db, t, org, user_map, include_invitations=True)
        for t in teams
    ]
    return {"total_teams": len(summaries), "teams": summaries}


@router.get("/admin/teams/{team_id}/summary")
def get_team_summary_detail(
    team_id: str,
    user: dict[str, Any] = Depends(require_roles("admin", "manager")),
):
    db = get_db()
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    team = db.teams.find_one({"team_id": team_id, "organization_id": org_id})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    if not user_can_access_team(user, team):
        raise HTTPException(status_code=403, detail="Forbidden. You do not have access to this team.")

    users = list(db.users.find({"organization_id": org_id}))
    user_map = {u["user_id"]: u for u in users}
    return {
        "team": _build_team_summary(db, team, org, user_map, include_invitations=True),
    }


@router.get("/teams/my-overview")
def get_my_team_overview(user: dict[str, Any] = Depends(get_current_user)):
    """Employee & Manager safe Team Overview: shows ONLY active team members, Reporting Manager, and SPOC."""
    db = get_db()
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    teams = get_accessible_teams(db, user)

    all_member_ids = {
        uid
        for t in teams
        for uid in (
            list(t.get("manager_ids") or [])
            + list(t.get("employee_ids") or [])
            + ([t["reporting_manager_id"]] if t.get("reporting_manager_id") else [])
            + ([t["manager_id"]] if t.get("manager_id") else [])
            + ([t["spoc_id"]] if t.get("spoc_id") else [])
        )
    }
    team_ids = [t["team_id"] for t in teams]
    if team_ids:
        for mem in db.team_memberships.find({
            "team_id": {"$in": team_ids},
            "organization_id": org_id,
            "status": "active",
        }):
            if mem.get("user_id"):
                all_member_ids.add(mem["user_id"])
    member_docs = list(db.users.find({
        "user_id": {"$in": list(all_member_ids)},
        "organization_id": org_id,
    }))
    user_map = {m["user_id"]: m for m in member_docs}

    enriched = [
        _build_team_summary(db, t, org, user_map, include_invitations=False)
        for t in teams
    ]
    return {
        "organization": serialize_org(org) if org else None,
        "total_teams": len(enriched),
        "teams": enriched,
    }


# ---------------------------------------------------------------------------
# In-App Notifications, Calendar Webhook Sync & Web Push Subscriptions
# ---------------------------------------------------------------------------
@router.get("/notifications")
def list_my_notifications(user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    docs = list(
        db.notifications.find({"user_id": user["user_id"]})
        .sort("created_at", -1)
    )[:40]
    items = [
        {
            "notification_id": d["notification_id"],
            "type": d.get("type", "info"),
            "title": d.get("title", ""),
            "message": d.get("message", ""),
            "related_meeting_id": d.get("related_meeting_id"),
            "read_status": bool(d.get("read_status", False)),
            "created_at": d.get("created_at"),
        }
        for d in docs
    ]
    return {
        "unread_count": sum(1 for n in items if not n["read_status"]),
        "notifications": items,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str, user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    db.notifications.update_one(
        {"notification_id": notification_id, "user_id": user["user_id"]},
        {"$set": {"read_status": True}},
    )
    return {"notification_id": notification_id, "read_status": True}


@router.post("/notifications/read-all")
def mark_all_notifications_read(user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    db.notifications.update_many(
        {"user_id": user["user_id"], "read_status": False},
        {"$set": {"read_status": True}},
    )
    return {"status": "ok"}


@router.post("/notifications/sync-meetings")
def sync_meeting_notifications(user: dict[str, Any] = Depends(get_current_user)):
    """Inspect real authorized Google Calendar events and create in-app notifications for upcoming/new meetings."""
    import main as app_main

    db = get_db()
    ensure_indexes(db)
    status = get_google_connection_status(user["google_email"])
    if not status["connected"] or not status["has_calendar_scope"]:
        return {"synced": False, "created_count": 0, "reason": "Google Calendar is not connected."}

    creds = load_user_credentials(user["google_email"], required_scopes=[CALENDAR_SCOPE])
    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(app_main.IST_TZ)
    tomorrow_ist = (now_ist.date() + timedelta(days=1)).isoformat()

    events = app_main._fetch_calendar_events_raw(
        creds,
        time_min=now_utc,
        time_max=now_utc + timedelta(days=7),
        max_results=50,
    )

    created = 0
    for event in events:
        event_id = event.get("id")
        if not event_id:
            continue
        title = (event.get("summary") or "").strip() or "Untitled meeting"
        start_obj = event.get("start") or {}
        start_iso = start_obj.get("dateTime") or start_obj.get("date")
        start_fmt = app_main._format_ist(start_obj.get("dateTime")) or start_iso or ""
        event_date = app_main._meeting_date_ist(None, start_obj)
        ev_status = event.get("status")

        if ev_status == "cancelled":
            if _create_notification(
                db,
                user_id=user["user_id"],
                organization_id=user["organization_id"],
                notif_type="meeting_cancelled",
                title=f"Cancelled: {title}",
                message=f"This scheduled meeting ({start_fmt}) was cancelled.",
                related_meeting_id=event_id,
                dedupe_key=f"cancel_{event_id}",
            ):
                created += 1
            continue

        day_label = (
            "Today"
            if event_date == now_ist.date().isoformat()
            else ("Tomorrow" if event_date == tomorrow_ist else event_date)
        )
        dedupe_key = f"sched_{event_id}_{start_iso or ''}"
        if _create_notification(
            db,
            user_id=user["user_id"],
            organization_id=user["organization_id"],
            notif_type="meeting_upcoming",
            title=f"{day_label}: {title}",
            message=f"Scheduled at {start_fmt}." if start_fmt else "Upcoming Google Calendar meeting.",
            related_meeting_id=event_id,
            dedupe_key=dedupe_key,
        ):
            created += 1

    return {"synced": True, "checked_events": len(events), "created_count": created}


@router.get("/push/public-key")
def get_push_public_key():
    public_key = (os.getenv("VAPID_PUBLIC_KEY") or "").strip()
    return {
        "configured": bool(public_key),
        "public_key": public_key or None,
    }


@router.post("/push/subscribe")
def subscribe_push(body: PushSubscribeRequest, user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    ensure_indexes(db)
    db.push_subscriptions.update_one(
        {"user_id": user["user_id"], "endpoint": body.endpoint},
        {
            "$set": {
                "organization_id": user["organization_id"],
                "subscription_keys": body.keys,
                "updated_at": utc_now_iso(),
            },
            "$setOnInsert": {"created_at": utc_now_iso()},
        },
        upsert=True,
    )
    return {"status": "subscribed"}


@router.delete("/push/subscribe")
def unsubscribe_push(body: PushUnsubscribeRequest, user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    db.push_subscriptions.delete_one({"user_id": user["user_id"], "endpoint": body.endpoint})
    return {"status": "unsubscribed"}


@router.post("/webhooks/google-calendar")
async def google_calendar_webhook(request: Request):
    """Backend receiver for Google Calendar push notifications (events.watch channels).

    Google Calendar webhooks trigger backend sync rather than directly pushing to browsers.
    Requires a public HTTPS URL and configured `events.watch()` channel registration.
    """
    channel_id = request.headers.get("X-Goog-Channel-ID")
    resource_state = request.headers.get("X-Goog-Resource-State")
    if not channel_id or not resource_state:
        raise HTTPException(status_code=400, detail="Missing Google Calendar webhook headers.")
    logger.info("Received Google Calendar webhook: channel=%s state=%s", channel_id, resource_state)
    return {"status": "accepted", "channel_id": channel_id, "resource_state": resource_state}
