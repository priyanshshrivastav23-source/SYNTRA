import logging
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError
from pydantic import BaseModel, Field

from db import ensure_indexes, get_db, is_db_configured
from meet_sync_service import compute_session_interval_union_seconds
from participant_activity_service import sync_meet_join_leave_events
from participant_analytics_service import build_meeting_participant_analytics
from participant_device_service import sync_participant_device_sessions
from transcript_repository import list_saved_transcription_reports
from rbac import (
    ROLE_PERMISSIONS,
    VALID_ROLES,
    assign_user_to_team,
    authorize_meeting_access,
    filter_meetings_for_user,
    get_accessible_teams,
    get_current_user,
    get_google_connection_status,
    get_session_identity,
    hash_invitation_token,
    load_user_credentials,
    new_id,
    normalize_email,
    participant_matches_user,
    remove_user_from_team,
    require_roles,
    serialize_access_request,
    serialize_invitation,
    serialize_org,
    serialize_team,
    serialize_user,
    user_can_access_team,
    utc_now_iso,
)

logger = logging.getLogger("syntra.enterprise")

_MEETINGS_CACHE_LOCK = threading.Lock()
_MEETINGS_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_MEETINGS_CACHE_TTL_SEC = 60.0

router = APIRouter()

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
MEET_SCOPE = "https://www.googleapis.com/auth/meetings.space.readonly"


def _merge_saved_transcription_reports(
    db: Any,
    user: dict[str, Any],
    completed: list[dict[str, Any]],
    team_name_map: dict[str, str],
    accessible_team_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    saved = list_saved_transcription_reports(
        db,
        user=user,
        team_name_map=team_name_map,
        accessible_team_ids=accessible_team_ids,
    )
    if not saved:
        return completed
    existing_keys = {
        k
        for item in completed
        for k in (item.get("conference_record_id"), item.get("meeting_id"))
        if k
    }
    merged = list(completed)
    for rep in saved:
        if rep["meeting_id"] not in existing_keys:
            merged.insert(0, rep)
            existing_keys.add(rep["meeting_id"])
    return merged


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class OrganizationCreate(BaseModel):
    organization_name: str = Field(min_length=2, max_length=120)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)


class InviteUserRequest(BaseModel):
    google_email: str = Field(min_length=5, max_length=254)
    name: str = Field(min_length=1, max_length=120)
    role: Literal["admin", "manager", "employee"]
    team_ids: list[str] = Field(default_factory=list)


class UpdateRoleRequest(BaseModel):
    role: Literal["admin", "manager", "employee"]


class TeamCreateRequest(BaseModel):
    team_name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)


class TeamMemberRequest(BaseModel):
    user_id: str = Field(min_length=3, max_length=100)


class TeamMeetingAssignmentRequest(BaseModel):
    meeting_key: str = Field(min_length=2, max_length=256)
    owner_user_id: str | None = None


class OnboardingRegisterRequest(BaseModel):
    # Role selection is ONLY a request preference — NEVER grants privileges.
    requested_role: Literal["manager", "employee"]
    full_name: str = Field(min_length=1, max_length=120)
    work_email: str | None = Field(default=None, max_length=254)
    organization_id: str | None = Field(default=None, max_length=100)
    organization_name: str = Field(default="", max_length=120)
    job_title: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=120)
    team_name: str = Field(default="", max_length=120)
    team_size: int | None = Field(default=None, ge=0, le=10000)
    invite_code: str | None = Field(default=None, max_length=64)


class CreateInvitationRequest(BaseModel):
    role: Literal["manager", "employee"]
    email: str | None = Field(default=None, max_length=254)
    team_id: str | None = Field(default=None, max_length=100)
    max_uses: int = Field(default=1, ge=1, le=100)
    expires_in_days: int = Field(default=14, ge=1, le=90)


class ApproveAccessRequestBody(BaseModel):
    role: Literal["manager", "employee"]
    team_ids: list[str] = Field(default_factory=list)


class RejectAccessRequestBody(BaseModel):
    reason: str = Field(default="", max_length=400)


# ---------------------------------------------------------------------------
# Helpers reusing main.py Google integrations
# ---------------------------------------------------------------------------
def _fetch_account_meetings(
    google_email: str,
    owner_meta: dict[str, Any] | None = None,
    assignment_map: dict[str, dict[str, Any]] | None = None,
    team_name_map: dict[str, str] | None = None,
    include_participants_for_user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fetch real Calendar events and completed Meet conferences for one authorized Google account."""
    import main as app_main

    viewer_key = include_participants_for_user["user_id"] if include_participants_for_user else ""
    cache_key = (google_email.lower(), viewer_key)
    now_mono = time.monotonic()
    with _MEETINGS_CACHE_LOCK:
        cached_entry = _MEETINGS_CACHE.get(cache_key)
        if cached_entry and (now_mono - cached_entry[0]) < _MEETINGS_CACHE_TTL_SEC:
            return cached_entry[1]

    conn = get_google_connection_status(google_email)
    if not conn["connected"] or conn["needs_reconnect"]:
        return {
            "connection": conn,
            "upcoming_meetings": [],
            "tomorrow_meetings": [],
            "completed_meetings": [],
            "last_attended_meeting": None,
            "last_attended_note": None,
            "error": (
                "Google account not connected."
                if not conn["connected"]
                else "Google account needs to be reconnected with Calendar and Meet permissions."
            ),
        }

    try:
        creds: Credentials = load_user_credentials(
            google_email,
            required_scopes=[CALENDAR_SCOPE, MEET_SCOPE],
        )
    except HTTPException as exc:
        return {
            "connection": {**conn, "needs_reconnect": True, "status": "reconnect_required"},
            "upcoming_meetings": [],
            "tomorrow_meetings": [],
            "completed_meetings": [],
            "last_attended_meeting": None,
            "last_attended_note": None,
            "error": exc.detail,
        }

    now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(app_main.IST_TZ)
    tomorrow_ist_date = (now_ist.date() + timedelta(days=1)).isoformat()

    upcoming: list[dict[str, Any]] = []
    tomorrow: list[dict[str, Any]] = []
    calendar_events: list[dict[str, Any]] = []
    errors: list[str] = []

    def _enrich_assignment(keys: list[str | None]) -> dict[str, Any]:
        if not assignment_map:
            return {"team_id": None, "team_name": None, "assignment_status": "unassigned"}
        for key in keys:
            if key and key in assignment_map:
                tid = assignment_map[key]["team_id"]
                return {
                    "team_id": tid,
                    "team_name": (team_name_map or {}).get(tid),
                    "assignment_status": "assigned",
                }
        return {"team_id": None, "team_name": None, "assignment_status": "unassigned"}

    try:
        calendar_events = app_main._fetch_calendar_events_raw(
            creds,
            time_min=now_utc - timedelta(days=90),
            time_max=now_utc + timedelta(days=30),
            max_results=250,
        )
    except (RefreshError, HttpError) as exc:
        logger.warning("Calendar fetch failed for %s: %s", google_email, exc.__class__.__name__)
        errors.append("Unable to fetch Calendar events for this Google account.")

    for event in calendar_events:
        start_obj = event.get("start") or {}
        end_obj = event.get("end") or {}
        raw_start = start_obj.get("dateTime") or start_obj.get("date")
        raw_end = end_obj.get("dateTime") or end_obj.get("date")
        start_dt = app_main._parse_timestamp(start_obj.get("dateTime"))
        event_date_ist = app_main._meeting_date_ist(None, start_obj)
        meet_link = app_main._extract_meet_link(event)
        meet_code = app_main._extract_meet_code(meet_link)

        # Upcoming = strictly in the future (or date >= today for all-day future events)
        is_future = False
        if start_dt:
            is_future = start_dt >= now_utc - timedelta(minutes=5)
        elif start_obj.get("date"):
            is_future = start_obj["date"] >= now_ist.date().isoformat()

        if not is_future:
            continue

        assignment = _enrich_assignment([event.get("id"), meet_code])
        item = {
            "source": "calendar",
            "status": "upcoming",
            "meeting_id": event.get("id"),
            "meeting_code": meet_code,
            "title": (event.get("summary") or "").strip() or app_main.UNAVAILABLE_TITLE,
            "date": event_date_ist,
            "timezone": app_main.IST_TIMEZONE_NAME,
            "scheduled_start_time": raw_start,
            "scheduled_start_time_formatted": app_main._format_ist(start_obj.get("dateTime")),
            "scheduled_end_time": raw_end,
            "scheduled_end_time_formatted": app_main._format_ist(end_obj.get("dateTime")),
            "is_all_day": bool(start_obj.get("date") and not start_obj.get("dateTime")),
            "meeting_link": meet_link,
            "is_google_meet": bool(meet_link and "meet.google.com" in meet_link),
            "organizer": event.get("organizer") or {},
            "invited_attendees_count": len(event.get("attendees") or []),
            "owner": owner_meta,
            "owner_user_id": owner_meta.get("user_id") if owner_meta else None,
            **assignment,
        }
        upcoming.append(item)
        if event_date_ist == tomorrow_ist_date:
            tomorrow.append(item)

    upcoming.sort(key=lambda x: x.get("scheduled_start_time") or "")
    tomorrow.sort(key=lambda x: x.get("scheduled_start_time") or "")

    completed: list[dict[str, Any]] = []
    last_attended: dict[str, Any] | None = None
    last_attended_note: str | None = None

    session = AuthorizedSession(creds)
    try:
        payload = app_main._meet_get(session, "/conferenceRecords", params={"pageSize": 25})
        raw_records = payload.get("conferenceRecords") or []
        completed_records = [r for r in raw_records if r.get("endTime")]
        completed_records.sort(key=lambda r: r.get("endTime") or "", reverse=True)

        space_cache: dict[str, tuple[str | None, str | None]] = {}
        space_lock = threading.Lock()
        thread_local = threading.local()

        def _get_thread_session() -> AuthorizedSession:
            sess = getattr(thread_local, "session", None)
            if sess is None:
                sess = AuthorizedSession(creds)
                thread_local.session = sess
            return sess

        def _process_completed_record(record: dict[str, Any]) -> tuple[dict[str, Any], bool]:
            local_sess = _get_thread_session()
            name = record.get("name", "")
            record_id = name.rsplit("/", 1)[-1] if name else None
            space_name = record.get("space")
            actual_start = record.get("startTime")
            actual_end = record.get("endTime")
            duration_sec = app_main._duration_seconds(actual_start, actual_end)

            meeting_code, meeting_uri = None, None
            if space_name:
                with space_lock:
                    cached_sp = space_cache.get(space_name)
                if cached_sp is not None:
                    meeting_code, meeting_uri = cached_sp
                else:
                    meeting_code, meeting_uri = app_main._get_space_metadata(local_sess, space_name)
                    with space_lock:
                        space_cache[space_name] = (meeting_code, meeting_uri)

            matched_event = (
                app_main._match_calendar_event(calendar_events, meeting_code, actual_start)
                if meeting_code and creds.has_scopes([CALENDAR_SCOPE])
                else None
            )

            participant_count: int | None = None
            user_attended = False
            try:
                safe_rid = quote(record_id, safe="") if record_id else ""
                part_payload = app_main._meet_get(
                    local_sess,
                    f"/conferenceRecords/{safe_rid}/participants",
                    params={"pageSize": 100},
                )
                raw_parts = part_payload.get("participants") or []
                participant_count = len(raw_parts)
                if include_participants_for_user is not None:
                    formatted_parts = [app_main._format_participant(p) for p in raw_parts]
                    user_attended = any(
                        participant_matches_user(p, include_participants_for_user)
                        for p in formatted_parts
                    )
            except HTTPException:
                participant_count = None

            assignment = _enrich_assignment([record_id, meeting_code])
            entry = {
                "source": "meet",
                "status": "completed",
                "conference_record_id": record_id,
                "meeting_code": meeting_code,
                "meeting_uri": meeting_uri,
                "title": app_main._event_title(matched_event),
                "calendar_matched": matched_event is not None,
                "date": app_main._meeting_date_ist(
                    actual_start,
                    matched_event.get("start") if matched_event else None,
                ),
                "timezone": app_main.IST_TIMEZONE_NAME,
                "actual_start_time": actual_start,
                "actual_start_time_formatted": app_main._format_ist(actual_start),
                "actual_end_time": actual_end,
                "actual_end_time_formatted": app_main._format_ist(actual_end),
                "duration_seconds": duration_sec,
                "duration_formatted": app_main._format_duration(duration_sec),
                "participant_count": participant_count,
                "report_available": bool(record_id),
                "owner": owner_meta,
                "owner_user_id": owner_meta.get("user_id") if owner_meta else None,
                "attended_by_current_user": user_attended if include_participants_for_user else None,
                **assignment,
            }
            return entry, user_attended

        if completed_records:
            with ThreadPoolExecutor(max_workers=min(8, len(completed_records))) as pool:
                processed = list(pool.map(_process_completed_record, completed_records))
            for entry, user_attended in processed:
                completed.append(entry)
                if include_participants_for_user is not None and last_attended is None and user_attended:
                    last_attended = entry

        if include_participants_for_user is not None and last_attended is None:
            if not completed:
                last_attended_note = "No completed meetings available."
            else:
                last_attended_note = (
                    "Completed meetings were found, but none could be reliably matched to your participant record."
                )
    except HTTPException as exc:
        logger.warning("Meet fetch failed for %s (HTTP %s).", google_email, exc.status_code)
        errors.append(exc.detail)

    result_payload = {
        "connection": conn,
        "upcoming_meetings": upcoming,
        "tomorrow_meetings": tomorrow,
        "completed_meetings": completed,
        "last_attended_meeting": last_attended,
        "last_attended_note": last_attended_note,
        "error": "; ".join(errors) if errors else None,
    }
    if not errors:
        with _MEETINGS_CACHE_LOCK:
            _MEETINGS_CACHE[cache_key] = (time.monotonic(), result_payload)
    return result_payload


def _load_assignment_maps(db: Any, organization_id: str) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    teams = list(db.teams.find({"organization_id": organization_id}))
    team_name_map = {t["team_id"]: t["team_name"] for t in teams}
    assignments = list(db.meeting_assignments.find({"organization_id": organization_id}))
    assignment_map = {a["meeting_key"]: a for a in assignments}
    return assignment_map, team_name_map


# ---------------------------------------------------------------------------
# Auth & Profile endpoints
# ---------------------------------------------------------------------------
@router.get("/auth/me")
def auth_me(request: Request):
    email = normalize_email(request.session.get("google_email"))
    if not email:
        raise HTTPException(status_code=401, detail="Not authenticated. Please sign in with Google.")

    google_profile = {
        "google_email": email,
        "name": request.session.get("google_name") or email.split("@")[0],
        "picture": request.session.get("google_picture"),
        "google_sub": request.session.get("google_sub"),
    }
    connection = get_google_connection_status(email)

    if not is_db_configured():
        return {
            "authenticated": True,
            "registered": False,
            "database_available": False,
            "status": "database_not_configured",
            "google_profile": google_profile,
            "google_connection": connection,
            "user": None,
            "organization": None,
            "teams": [],
            "permissions": [],
            "message": "MongoDB is not configured. Set MONGODB_URI in backend .env to enable role assignment.",
        }

    try:
        db = get_db()
    except HTTPException as exc:
        return {
            "authenticated": True,
            "registered": False,
            "database_available": False,
            "status": "database_unavailable",
            "google_profile": google_profile,
            "google_connection": connection,
            "user": None,
            "organization": None,
            "teams": [],
            "permissions": [],
            "message": exc.detail,
        }

    user_doc = db.users.find_one({"google_email": email})
    if not user_doc:
        latest_req = None
        reqs = list(db.access_requests.find({"work_email": email}).sort("created_at", -1))
        if reqs:
            latest_req = reqs[0]

        if latest_req and latest_req.get("status") == "pending":
            return {
                "authenticated": True,
                "registered": False,
                "database_available": True,
                "status": "pending_approval",
                "google_profile": google_profile,
                "google_connection": connection,
                "user": None,
                "organization": None,
                "teams": [],
                "permissions": [],
                "access_request": serialize_access_request(latest_req),
                "message": "Your access request is awaiting approval from your organization Admin.",
            }
        if latest_req and latest_req.get("status") == "rejected":
            return {
                "authenticated": True,
                "registered": False,
                "database_available": True,
                "status": "rejected",
                "google_profile": google_profile,
                "google_connection": connection,
                "user": None,
                "organization": None,
                "teams": [],
                "permissions": [],
                "access_request": serialize_access_request(latest_req),
                "message": latest_req.get("rejection_reason")
                or "Your previous access request was declined. Contact your organization Admin.",
            }

        return {
            "authenticated": True,
            "registered": False,
            "database_available": True,
            "status": "pending_role_assignment",
            "google_profile": google_profile,
            "google_connection": connection,
            "user": None,
            "organization": None,
            "teams": [],
            "permissions": [],
            "access_request": None,
            "message": "Your Google account is verified, but not yet registered in a Syntra organization. Complete onboarding or enter an invitation code.",
        }

    if user_doc.get("status") == "disabled":
        return {
            "authenticated": True,
            "registered": True,
            "database_available": True,
            "status": "disabled",
            "google_profile": google_profile,
            "google_connection": connection,
            "user": serialize_user(user_doc),
            "organization": None,
            "teams": [],
            "permissions": [],
            "message": "Your Syntra account has been disabled.",
        }

    # Activate invited user & refresh profile metadata on verified sign-in.
    updates: dict[str, Any] = {}
    if user_doc.get("status") == "invited":
        updates["status"] = "active"
    if google_profile.get("name") and not user_doc.get("name"):
        updates["name"] = google_profile["name"]
    if google_profile.get("picture") and google_profile["picture"] != user_doc.get("picture"):
        updates["picture"] = google_profile["picture"]
    if google_profile.get("google_sub") and google_profile["google_sub"] != user_doc.get("google_sub"):
        updates["google_sub"] = google_profile["google_sub"]
    if updates:
        db.users.update_one({"user_id": user_doc["user_id"]}, {"$set": updates})
        user_doc.update(updates)

    org_doc = db.organizations.find_one({"organization_id": user_doc["organization_id"]})
    teams = get_accessible_teams(db, user_doc)

    return {
        "authenticated": True,
        "registered": True,
        "database_available": True,
        "status": "active",
        "google_profile": google_profile,
        "google_connection": connection,
        "user": serialize_user(user_doc, include_connection=True),
        "organization": serialize_org(org_doc) if org_doc else None,
        "teams": [serialize_team(t) for t in teams],
        "permissions": ROLE_PERMISSIONS.get(user_doc["role"], []),
    }


@router.post("/auth/logout")
def auth_logout(request: Request):
    request.session.clear()
    return {"status": "signed_out"}


@router.get("/users/me")
def get_me(user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    org_doc = db.organizations.find_one({"organization_id": user["organization_id"]})
    teams = get_accessible_teams(db, user)
    return {
        "user": serialize_user(user, include_connection=True),
        "organization": serialize_org(org_doc) if org_doc else None,
        "teams": [serialize_team(t) for t in teams],
        "permissions": ROLE_PERMISSIONS.get(user["role"], []),
    }


@router.get("/users/me/permissions")
def get_my_permissions(user: dict[str, Any] = Depends(get_current_user)):
    return {
        "user_id": user["user_id"],
        "role": user["role"],
        "permissions": ROLE_PERMISSIONS.get(user["role"], []),
    }


# ---------------------------------------------------------------------------
# Organization endpoints
# ---------------------------------------------------------------------------
@router.get("/organizations/me")
def get_my_organization(user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    org = db.organizations.find_one({"organization_id": user["organization_id"]})
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return {"organization": serialize_org(org)}


@router.post("/organizations")
def create_or_update_organization(
    body: OrganizationCreate,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    ensure_indexes(db)
    existing = db.organizations.find_one({"organization_id": user["organization_id"]})
    if existing:
        db.organizations.update_one(
            {"organization_id": user["organization_id"]},
            {
                "$set": {
                    "organization_name": body.organization_name.strip(),
                    "timezone": body.timezone.strip() or "Asia/Kolkata",
                }
            },
        )
        updated = db.organizations.find_one({"organization_id": user["organization_id"]})
        return {"organization": serialize_org(updated)}

    org_doc = {
        "organization_id": new_id("org"),
        "organization_name": body.organization_name.strip(),
        "timezone": body.timezone.strip() or "Asia/Kolkata",
        "created_at": utc_now_iso(),
    }
    db.organizations.insert_one(org_doc)
    db.users.update_one(
        {"user_id": user["user_id"]},
        {"$set": {"organization_id": org_doc["organization_id"]}},
    )
    return {"organization": serialize_org(org_doc)}


# ---------------------------------------------------------------------------
# User management endpoints
# ---------------------------------------------------------------------------
@router.get("/users")
def list_users(
    role: str | None = Query(default=None),
    user: dict[str, Any] = Depends(require_roles("admin", "manager")),
):
    db = get_db()
    query: dict[str, Any] = {"organization_id": user["organization_id"]}

    if user["role"] == "manager":
        assigned_teams = get_accessible_teams(db, user)
        member_ids = {user["user_id"]}
        for team in assigned_teams:
            member_ids.update(team.get("employee_ids") or [])
        query["user_id"] = {"$in": list(member_ids)}

    if role:
        if role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role filter '{role}'.")
        query["role"] = role

    docs = list(db.users.find(query).sort("created_at", 1))
    return {
        "total_users": len(docs),
        "users": [serialize_user(d, include_connection=True) for d in docs],
    }


@router.get("/users/{target_user_id}")
def get_user_by_id(
    target_user_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    target = db.users.find_one({"user_id": target_user_id, "organization_id": user["organization_id"]})
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")

    if user["role"] == "employee" and target["user_id"] != user["user_id"]:
        raise HTTPException(status_code=403, detail="Forbidden. Employees can only view their own profile.")

    if user["role"] == "manager" and target["user_id"] != user["user_id"]:
        assigned_teams = get_accessible_teams(db, user)
        allowed_ids = {eid for t in assigned_teams for eid in (t.get("employee_ids") or [])}
        if target["user_id"] not in allowed_ids:
            raise HTTPException(status_code=403, detail="Forbidden. User does not belong to your assigned teams.")

    return {"user": serialize_user(target, include_connection=True)}


@router.post("/users/invite", status_code=201)
def invite_user(
    body: InviteUserRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    ensure_indexes(db)
    email = normalize_email(body.google_email)
    if "@" not in email:
        raise HTTPException(status_code=400, detail="A valid Google email address is required.")

    if db.users.find_one({"google_email": email}):
        raise HTTPException(status_code=409, detail=f"User with email '{email}' already exists.")

    valid_teams: list[dict[str, Any]] = []
    for tid in dict.fromkeys(body.team_ids):
        team = db.teams.find_one({"team_id": tid, "organization_id": user["organization_id"]})
        if not team:
            raise HTTPException(status_code=404, detail=f"Team '{tid}' not found in your organization.")
        valid_teams.append(team)

    new_user = {
        "user_id": new_id("usr"),
        "google_email": email,
        "name": body.name.strip(),
        "picture": None,
        "google_sub": None,
        "organization_id": user["organization_id"],
        "role": body.role,
        "team_ids": [],
        "status": "invited",
        "created_at": utc_now_iso(),
    }
    db.users.insert_one(new_user)

    if body.role in ("manager", "employee"):
        field = "manager_ids" if body.role == "manager" else "employee_ids"
        for team in valid_teams:
            assign_user_to_team(db, team, new_user, field)

    created = db.users.find_one({"user_id": new_user["user_id"]})
    return {"user": serialize_user(created, include_connection=True)}


@router.patch("/users/{target_user_id}/role")
def update_user_role(
    target_user_id: str,
    body: UpdateRoleRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    target = db.users.find_one({"user_id": target_user_id, "organization_id": user["organization_id"]})
    if not target:
        raise HTTPException(status_code=404, detail="User not found in your organization.")

    old_role = target["role"]
    new_role = body.role
    if old_role == new_role:
        return {"user": serialize_user(target, include_connection=True)}

    if old_role == "admin" and new_role != "admin":
        active_admins = db.users.count_documents({
            "organization_id": user["organization_id"],
            "role": "admin",
            "status": {"$ne": "disabled"},
        })
        if active_admins <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot demote the last active Admin in the organization.",
            )

    # Clean up incompatible team membership arrays when role changes.
    if old_role == "manager" and new_role != "manager":
        db.teams.update_many(
            {"organization_id": user["organization_id"]},
            {"$pull": {"manager_ids": target_user_id}},
        )
        db.users.update_one({"user_id": target_user_id}, {"$set": {"team_ids": []}})
    elif old_role == "employee" and new_role != "employee":
        db.teams.update_many(
            {"organization_id": user["organization_id"]},
            {"$pull": {"employee_ids": target_user_id}},
        )
        db.users.update_one({"user_id": target_user_id}, {"$set": {"team_ids": []}})

    db.users.update_one({"user_id": target_user_id}, {"$set": {"role": new_role}})
    updated = db.users.find_one({"user_id": target_user_id})
    return {"user": serialize_user(updated, include_connection=True)}


# ---------------------------------------------------------------------------
# Team management endpoints
# ---------------------------------------------------------------------------
@router.post("/teams", status_code=201)
def create_team(
    body: TeamCreateRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    ensure_indexes(db)
    team_doc = {
        "team_id": new_id("team"),
        "organization_id": user["organization_id"],
        "team_name": body.team_name.strip(),
        "description": body.description.strip(),
        "manager_ids": [],
        "employee_ids": [],
        "created_at": utc_now_iso(),
    }
    db.teams.insert_one(team_doc)
    return {"team": serialize_team(team_doc)}


@router.get("/teams")
def list_teams(user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    teams = get_accessible_teams(db, user)
    users_in_org = list(db.users.find({"organization_id": user["organization_id"]}))
    user_map = {u["user_id"]: serialize_user(u, include_connection=True) for u in users_in_org}

    enriched = []
    for t in teams:
        st = serialize_team(t)
        st["managers"] = [user_map[mid] for mid in st["manager_ids"] if mid in user_map]
        st["employees"] = [user_map[eid] for eid in st["employee_ids"] if eid in user_map]
        enriched.append(st)

    return {"total_teams": len(enriched), "teams": enriched}


@router.get("/teams/{team_id}")
def get_team_detail(team_id: str, user: dict[str, Any] = Depends(get_current_user)):
    db = get_db()
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    if not user_can_access_team(user, team):
        raise HTTPException(status_code=403, detail="Forbidden. You do not have access to this team.")

    member_ids = list(set((team.get("manager_ids") or []) + (team.get("employee_ids") or [])))
    member_docs = list(db.users.find({"user_id": {"$in": member_ids}, "organization_id": user["organization_id"]}))
    member_map = {u["user_id"]: serialize_user(u, include_connection=True) for u in member_docs}

    out = serialize_team(team)
    out["managers"] = [member_map[mid] for mid in out["manager_ids"] if mid in member_map]
    out["employees"] = [member_map[eid] for eid in out["employee_ids"] if eid in member_map]
    assignments = list(db.meeting_assignments.find({"organization_id": user["organization_id"], "team_id": team_id}))
    out["assigned_meeting_keys"] = [a["meeting_key"] for a in assignments]
    return {"team": out}


@router.post("/teams/{team_id}/managers")
def add_team_manager(
    team_id: str,
    body: TeamMemberRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    target = db.users.find_one({"user_id": body.user_id, "organization_id": user["organization_id"]})
    if not target:
        raise HTTPException(status_code=404, detail="Manager user not found in your organization.")
    if target["role"] != "manager":
        raise HTTPException(status_code=400, detail="Only users with role 'manager' can be assigned as team managers.")

    assign_user_to_team(db, team, target, "manager_ids")
    updated = db.teams.find_one({"team_id": team_id})
    return {"team": serialize_team(updated)}


@router.delete("/teams/{team_id}/managers/{target_user_id}")
def remove_team_manager(
    team_id: str,
    target_user_id: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    remove_user_from_team(db, team, target_user_id, "manager_ids")
    updated = db.teams.find_one({"team_id": team_id})
    return {"team": serialize_team(updated)}


@router.post("/teams/{team_id}/employees")
def add_team_employee(
    team_id: str,
    body: TeamMemberRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    target = db.users.find_one({"user_id": body.user_id, "organization_id": user["organization_id"]})
    if not target:
        raise HTTPException(status_code=404, detail="Employee user not found in your organization.")
    if target["role"] != "employee":
        raise HTTPException(status_code=400, detail="Only users with role 'employee' can be assigned as team employees.")

    assign_user_to_team(db, team, target, "employee_ids")
    updated = db.teams.find_one({"team_id": team_id})
    return {"team": serialize_team(updated)}


@router.delete("/teams/{team_id}/employees/{target_user_id}")
def remove_team_employee(
    team_id: str,
    target_user_id: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    remove_user_from_team(db, team, target_user_id, "employee_ids")
    updated = db.teams.find_one({"team_id": team_id})
    return {"team": serialize_team(updated)}


@router.post("/teams/{team_id}/meetings")
def assign_meeting_to_team(
    team_id: str,
    body: TeamMeetingAssignmentRequest,
    user: dict[str, Any] = Depends(require_roles("admin", "manager")),
):
    db = get_db()
    ensure_indexes(db)
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    if not user_can_access_team(user, team):
        raise HTTPException(status_code=403, detail="Forbidden. You cannot assign meetings to this team.")

    key = body.meeting_key.strip()
    db.meeting_assignments.update_one(
        {"organization_id": user["organization_id"], "meeting_key": key},
        {
            "$set": {
                "team_id": team_id,
                "owner_user_id": body.owner_user_id or user["user_id"],
                "assigned_by": user["user_id"],
                "updated_at": utc_now_iso(),
            },
            "$setOnInsert": {"created_at": utc_now_iso()},
        },
        upsert=True,
    )
    return {"team_id": team_id, "meeting_key": key, "status": "assigned"}


@router.delete("/teams/{team_id}/meetings/{meeting_key}")
def unassign_meeting_from_team(
    team_id: str,
    meeting_key: str,
    user: dict[str, Any] = Depends(require_roles("admin", "manager")),
):
    db = get_db()
    team = db.teams.find_one({"team_id": team_id, "organization_id": user["organization_id"]})
    if not team:
        raise HTTPException(status_code=404, detail="Team not found.")
    if not user_can_access_team(user, team):
        raise HTTPException(status_code=403, detail="Forbidden. You cannot modify meetings for this team.")

    db.meeting_assignments.delete_one({
        "organization_id": user["organization_id"],
        "team_id": team_id,
        "meeting_key": meeting_key.strip(),
    })
    return {"team_id": team_id, "meeting_key": meeting_key.strip(), "status": "unassigned"}


# ---------------------------------------------------------------------------
# Role-specific dashboard endpoints (real data only)
# ---------------------------------------------------------------------------
@router.get("/dashboard/employee")
def employee_dashboard(user: dict[str, Any] = Depends(require_roles("employee", "admin", "manager"))):
    db = get_db()
    org = db.organizations.find_one({"organization_id": user["organization_id"]})
    teams = get_accessible_teams(db, user)
    assignment_map, team_name_map = _load_assignment_maps(db, user["organization_id"])

    owner_meta = {
        "user_id": user["user_id"],
        "name": user.get("name"),
        "google_email": user["google_email"],
    }
    meeting_data = _fetch_account_meetings(
        user["google_email"],
        owner_meta=owner_meta,
        assignment_map=assignment_map,
        team_name_map=team_name_map,
        include_participants_for_user=user,
    )

    upcoming = filter_meetings_for_user(db, user, meeting_data["upcoming_meetings"])
    tomorrow = filter_meetings_for_user(db, user, meeting_data["tomorrow_meetings"])
    assigned_team_ids = {t["team_id"] for t in teams}
    completed = filter_meetings_for_user(
        db,
        user,
        _merge_saved_transcription_reports(
            db,
            user,
            meeting_data["completed_meetings"],
            team_name_map,
            accessible_team_ids=assigned_team_ids,
        ),
    )

    return {
        "role": user["role"],
        "user": serialize_user(user, include_connection=True),
        "organization": serialize_org(org) if org else None,
        "teams": [serialize_team(t) for t in teams],
        "google_connection": meeting_data["connection"],
        "google_error": meeting_data["error"],
        "summary": {
            "upcoming_count": len(upcoming),
            "tomorrow_count": len(tomorrow),
            "completed_count": len(completed),
            "assigned_teams_count": len(teams),
        },
        "next_upcoming_meeting": upcoming[0] if upcoming else None,
        "upcoming_meetings": upcoming,
        "tomorrow_meetings": tomorrow,
        "last_attended_meeting": meeting_data["last_attended_meeting"],
        "last_attended_note": meeting_data["last_attended_note"],
        "completed_meetings": completed,
    }


@router.get("/dashboard/manager")
def manager_dashboard(user: dict[str, Any] = Depends(require_roles("manager"))):
    db = get_db()
    org = db.organizations.find_one({"organization_id": user["organization_id"]})
    teams = get_accessible_teams(db, user)
    assignment_map, team_name_map = _load_assignment_maps(db, user["organization_id"])
    assigned_team_ids = {t["team_id"] for t in teams}

    employee_ids = list({eid for t in teams for eid in (t.get("employee_ids") or [])})
    member_docs = list(db.users.find({"user_id": {"$in": employee_ids}, "organization_id": user["organization_id"]}))
    members = [serialize_user(m, include_connection=True) for m in member_docs]

    owner_meta = {
        "user_id": user["user_id"],
        "name": user.get("name"),
        "google_email": user["google_email"],
    }
    meeting_data = _fetch_account_meetings(
        user["google_email"],
        owner_meta=owner_meta,
        assignment_map=assignment_map,
        team_name_map=team_name_map,
    )

    upcoming = filter_meetings_for_user(db, user, meeting_data["upcoming_meetings"])
    completed = filter_meetings_for_user(
        db,
        user,
        _merge_saved_transcription_reports(
            db,
            user,
            meeting_data["completed_meetings"],
            team_name_map,
            accessible_team_ids=assigned_team_ids,
        ),
    )

    return {
        "role": "manager",
        "user": serialize_user(user, include_connection=True),
        "organization": serialize_org(org) if org else None,
        "teams": [serialize_team(t) for t in teams],
        "team_members": members,
        "google_connection": meeting_data["connection"],
        "google_error": meeting_data["error"],
        "summary": {
            "assigned_teams_count": len(teams),
            "team_members_count": len(members),
            "upcoming_count": len(upcoming),
            "completed_count": len(completed),
            "reports_available_count": sum(1 for m in completed if m.get("report_available")),
        },
        "upcoming_meetings": upcoming,
        "completed_meetings": completed,
    }


@router.get("/dashboard/admin")
def admin_dashboard(
    manager_id: str | None = Query(default=None),
    team_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    date: str | None = Query(default=None),
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})

    all_users = list(db.users.find({"organization_id": org_id}).sort("created_at", 1))
    all_teams = list(db.teams.find({"organization_id": org_id}).sort("created_at", 1))
    assignment_map, team_name_map = _load_assignment_maps(db, org_id)

    managers = [serialize_user(u, include_connection=True) for u in all_users if u["role"] == "manager"]
    employees = [serialize_user(u, include_connection=True) for u in all_users if u["role"] == "employee"]
    admins = [serialize_user(u, include_connection=True) for u in all_users if u["role"] == "admin"]

    # Collect meetings strictly from authorized Google accounts connected inside this org
    # (Admin's own account + connected managers and employees in the org).
    target_accounts = [
        u for u in all_users
        if u.get("status") == "active" and (u["role"] in ("manager", "employee") or u["user_id"] == user["user_id"])
    ]
    if manager_id:
        target_accounts = [u for u in target_accounts if u["user_id"] == manager_id]

    all_upcoming: list[dict[str, Any]] = []
    all_completed: list[dict[str, Any]] = []
    account_statuses: list[dict[str, Any]] = []

    def _fetch_for_account(acct: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        owner_meta = {
            "user_id": acct["user_id"],
            "name": acct.get("name"),
            "google_email": acct["google_email"],
            "role": acct["role"],
        }
        data = _fetch_account_meetings(
            acct["google_email"],
            owner_meta=owner_meta,
            assignment_map=assignment_map,
            team_name_map=team_name_map,
        )
        status_row = {
            "user_id": acct["user_id"],
            "name": acct.get("name"),
            "google_email": acct["google_email"],
            "role": acct["role"],
            "google_connection": data["connection"],
            "error": data["error"],
        }
        return status_row, data

    if target_accounts:
        with ThreadPoolExecutor(max_workers=min(4, len(target_accounts))) as pool:
            for status_row, data in pool.map(_fetch_for_account, target_accounts):
                account_statuses.append(status_row)
                all_upcoming.extend(data["upcoming_meetings"])
                all_completed.extend(data["completed_meetings"])

    def _apply_filters(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered = items
        if team_id:
            filtered = [m for m in filtered if m.get("team_id") == team_id]
        if date:
            filtered = [m for m in filtered if m.get("date") == date]
        return filtered

    upcoming = _apply_filters(all_upcoming)
    completed = _apply_filters(
        _merge_saved_transcription_reports(
            db,
            user,
            all_completed,
            team_name_map,
        )
    )
    if status == "upcoming":
        completed = []
    elif status == "completed":
        upcoming = []

    upcoming.sort(key=lambda x: x.get("scheduled_start_time") or "")
    completed.sort(key=lambda x: x.get("actual_end_time") or "", reverse=True)

    pending_requests_count = len(_list_org_access_requests(db, org_id, org, status_filter="pending"))
    active_invites_count = db.invitations.count_documents({"organization_id": org_id, "status": "active"})

    return {
        "role": "admin",
        "user": serialize_user(user, include_connection=True),
        "organization": serialize_org(org) if org else None,
        "summary": {
            "total_admins": len(admins),
            "total_managers": len(managers),
            "total_teams": len(all_teams),
            "total_employees": len(employees),
            "pending_access_requests_count": pending_requests_count,
            "active_invitations_count": active_invites_count,
            "upcoming_count": len(upcoming),
            "completed_count": len(completed),
            "connected_accounts_count": sum(1 for a in account_statuses if a["google_connection"]["connected"]),
        },
        "managers": managers,
        "employees": employees,
        "teams": [serialize_team(t) for t in all_teams],
        "account_statuses": account_statuses,
        "upcoming_meetings": upcoming,
        "completed_meetings": completed,
    }


# ---------------------------------------------------------------------------
# Onboarding, Invitations & Access Request endpoints (server-enforced RBAC)
# ---------------------------------------------------------------------------
def _is_invite_valid(inv: dict[str, Any] | None, email: str | None = None) -> tuple[bool, str]:
    if not inv:
        return False, "Invitation code not found."
    if inv.get("status") not in ("active", "pending"):
        if inv.get("status") == "accepted":
            return False, "This invitation code has already been used."
        if inv.get("status") == "expired":
            return False, "This invitation code has expired."
        return False, "Invitation code is no longer active."
    expires_at = inv.get("expires_at")
    if expires_at:
        try:
            exp_dt = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp_dt < datetime.now(timezone.utc):
                return False, "Invitation code has expired."
        except ValueError:
            return False, "Invitation code expiration is invalid."
    if inv.get("used_count", 0) >= inv.get("max_uses", 1):
        return False, "Invitation code has reached its usage limit."
    inv_email = normalize_email(inv.get("email"))
    if inv_email and email and inv_email != normalize_email(email):
        return (
            False,
            f"Account mismatch: this invitation code was sent to {inv_email}, "
            f"but you are signed in as {normalize_email(email)}. Please switch Google accounts.",
        )
    return True, "valid"


def _find_invitation_by_code(db: Any, raw_code: str) -> dict[str, Any] | None:
    norm_code = raw_code.strip().upper()
    code_hash = hash_invitation_token(norm_code)
    return (
        db.invitations.find_one({"code_hash": code_hash})
        or db.invitations.find_one({"code": norm_code})
    )


def _request_belongs_to_org(
    db: Any,
    req: dict[str, Any],
    org_id: str,
    org: dict[str, Any] | None,
    single_org_mode: bool,
) -> bool:
    req_org_id = req.get("organization_id")
    if req_org_id:
        return req_org_id == org_id
    # Legacy unmatched request (organization_id is None):
    # match exact org name case-insensitively, OR surface to the sole org in single-org deployments.
    org_name_lower = (org.get("organization_name") or "").strip().lower() if org else ""
    req_org_lower = (req.get("organization_name") or "").strip().lower()
    if org_name_lower and req_org_lower == org_name_lower:
        return True
    return single_org_mode


def _list_org_access_requests(
    db: Any,
    org_id: str,
    org: dict[str, Any] | None,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if status_filter:
        query["status"] = status_filter
    all_reqs = list(db.access_requests.find(query).sort("created_at", -1))
    single_org_mode = db.organizations.count_documents({}) == 1
    return [
        req for req in all_reqs
        if _request_belongs_to_org(db, req, org_id, org, single_org_mode)
    ]


@router.get("/organizations/public")
def list_public_organizations():
    """Return non-sensitive organization names/IDs so onboarding users select a real organization."""
    db = get_db()
    orgs = list(db.organizations.find().sort("created_at", 1))
    return {
        "organizations": [
            {
                "organization_id": o["organization_id"],
                "organization_name": o["organization_name"],
            }
            for o in orgs
        ]
    }


@router.get("/invitations/validate")
def validate_invitation(code: str = Query(min_length=4, max_length=64), request: Request = None):
    db = get_db()
    inv = _find_invitation_by_code(db, code)
    session_email = normalize_email(request.session.get("google_email")) if request is not None else ""
    ok, reason = _is_invite_valid(inv, session_email or None)
    if not ok:
        if inv and inv.get("status") in ("active", "pending") and "expired" in reason.lower():
            db.invitations.update_one({"invitation_id": inv["invitation_id"]}, {"$set": {"status": "expired"}})
        return {
            "valid": False,
            "reason": reason,
            "account_mismatch": "mismatch" in reason.lower(),
            "invited_email": normalize_email(inv.get("email")) if inv and inv.get("email") else None,
            "signed_in_email": session_email or None,
        }

    org = db.organizations.find_one({"organization_id": inv["organization_id"]})
    team = db.teams.find_one({"team_id": inv["team_id"]}) if inv.get("team_id") else None
    return {
        "valid": True,
        "role": inv["role"],
        "organization_name": org["organization_name"] if org else None,
        "team_name": team["team_name"] if team else inv.get("team_name"),
        "manager_name": inv.get("manager_name"),
        "email_restricted": bool(inv.get("email")),
        "account_mismatch": False,
    }


@router.post("/onboarding/register", status_code=201)
def onboarding_register(body: OnboardingRegisterRequest, request: Request):
    """Register via valid invitation code OR submit a pending Manager/Employee access request.

    Security: requested_role is ONLY a preference for approval. Public requests NEVER grant privileges.
    When an invite code is redeemed, the role is ALWAYS taken from the server-stored invitation record.
    """
    db = get_db()
    ensure_indexes(db)

    session_email = normalize_email(request.session.get("google_email"))
    work_email = normalize_email(body.work_email) or session_email
    if not work_email or "@" not in work_email:
        raise HTTPException(
            status_code=400,
            detail="A valid work email address is required.",
        )
    if session_email and work_email != session_email:
        raise HTTPException(
            status_code=400,
            detail="Work email must match your verified Google account email.",
        )

    invite_code = (body.invite_code or "").strip().upper()
    if invite_code:
        # Invitation redemption requires verified Google identity so nobody can claim another email's invite.
        if not session_email:
            raise HTTPException(
                status_code=401,
                detail="Please sign in with Google first to redeem an invitation code.",
            )
        inv = _find_invitation_by_code(db, invite_code)
        ok, reason = _is_invite_valid(inv, session_email)
        if not ok:
            status_code = 403 if "mismatch" in reason.lower() else 400
            raise HTTPException(status_code=status_code, detail=reason)

        assigned_role = inv["role"]
        if assigned_role not in ("manager", "employee"):
            raise HTTPException(status_code=400, detail="Invalid invitation role.")

        existing_user = db.users.find_one({"google_email": session_email})
        if existing_user:
            if existing_user["organization_id"] != inv["organization_id"]:
                raise HTTPException(
                    status_code=409,
                    detail="Your account already belongs to a different Syntra organization.",
                )
            user_doc = existing_user
        else:
            user_doc = {
                "user_id": new_id("usr"),
                "google_email": session_email,
                "name": body.full_name.strip() or request.session.get("google_name") or session_email.split("@")[0],
                "picture": request.session.get("google_picture"),
                "google_sub": request.session.get("google_sub"),
                "organization_id": inv["organization_id"],
                "role": assigned_role,
                "team_ids": [],
                "status": "active",
                "created_at": utc_now_iso(),
            }
            db.users.insert_one(user_doc)

        if inv.get("team_id"):
            team = db.teams.find_one({"team_id": inv["team_id"], "organization_id": inv["organization_id"]})
            if team:
                field = "manager_ids" if user_doc["role"] == "manager" else "employee_ids"
                assign_user_to_team(db, team, user_doc, field)

        new_used = inv.get("used_count", 0) + 1
        inv_updates: dict[str, Any] = {"used_count": new_used}
        if new_used >= inv.get("max_uses", 1):
            inv_updates["status"] = "accepted"
            inv_updates["accepted_at"] = utc_now_iso()
            inv_updates["accepted_by"] = user_doc["user_id"]
        db.invitations.update_one({"invitation_id": inv["invitation_id"]}, {"$set": inv_updates})

        created = db.users.find_one({"user_id": user_doc["user_id"]})
        org_doc = db.organizations.find_one({"organization_id": inv["organization_id"]})
        return {
            "status": "active",
            "joined_via_invitation": True,
            "user": serialize_user(created, include_connection=True),
            "organization": serialize_org(org_doc) if org_doc else None,
            "message": f"Welcome! You joined as {created['role']}.",
        }

    # No invitation code -> create a pending access request (never grants privileges directly).
    if db.users.find_one({"google_email": work_email}):
        raise HTTPException(
            status_code=409,
            detail="This email is already registered in Syntra. Please sign in with Google.",
        )
    existing_pending = db.access_requests.find_one({"work_email": work_email, "status": "pending"})
    if existing_pending:
        raise HTTPException(
            status_code=409,
            detail="A pending access request already exists for this email. Please wait for Admin approval.",
        )

    # Resolve exact organization cleanly so requests always reach the right Admin portal.
    matched_org = None
    requested_org_id = (body.organization_id or "").strip()
    org_name = body.organization_name.strip()

    if requested_org_id:
        matched_org = db.organizations.find_one({"organization_id": requested_org_id})
        if not matched_org:
            raise HTTPException(
                status_code=404,
                detail="Selected organization was not found. Please pick an organization from the list.",
            )
        org_name = matched_org["organization_name"]
    elif org_name:
        matched_org = db.organizations.find_one({
            "organization_name": {"$regex": f"^{re.escape(org_name)}$", "$options": "i"}
        })
        if matched_org:
            org_name = matched_org["organization_name"]
        else:
            existing_orgs = list(db.organizations.find().limit(2))
            if existing_orgs:
                names = ", ".join(o["organization_name"] for o in existing_orgs)
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Organization '{org_name}' was not found. "
                        f"Please select an existing organization ({names}) or use an invitation code."
                    ),
                )
    else:
        raise HTTPException(
            status_code=400,
            detail="Please select an organization or enter an invitation code.",
        )

    req_doc = {
        "request_id": new_id("req"),
        "organization_id": matched_org["organization_id"] if matched_org else None,
        "organization_name": org_name,
        "work_email": work_email,
        "full_name": body.full_name.strip(),
        "requested_role": body.requested_role,
        "job_title": body.job_title.strip(),
        "department": body.department.strip(),
        "team_name": body.team_name.strip(),
        "team_size": body.team_size,
        "invite_code_used": None,
        "approved_role": None,
        "status": "pending",
        "rejection_reason": None,
        "reviewed_by": None,
        "reviewed_at": None,
        "created_at": utc_now_iso(),
    }
    db.access_requests.insert_one(req_doc)
    return {
        "status": "pending_approval",
        "joined_via_invitation": False,
        "access_request": serialize_access_request(req_doc),
        "message": (
            f"Your {body.requested_role} access request has been submitted and is awaiting Admin approval."
        ),
    }


@router.get("/admin/access-requests")
def admin_list_access_requests(
    status: str | None = Query(default=None),
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    org = db.organizations.find_one({"organization_id": user["organization_id"]})
    reqs = _list_org_access_requests(db, user["organization_id"], org, status_filter=status)
    return {
        "total_requests": len(reqs),
        "access_requests": [serialize_access_request(r) for r in reqs],
    }


@router.post("/admin/access-requests/{request_id}/approve")
def admin_approve_access_request(
    request_id: str,
    body: ApproveAccessRequestBody,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    req_doc = db.access_requests.find_one({"request_id": request_id})
    if not req_doc:
        raise HTTPException(status_code=404, detail="Access request not found.")

    single_org_mode = db.organizations.count_documents({}) == 1
    if not _request_belongs_to_org(db, req_doc, org_id, org, single_org_mode):
        raise HTTPException(status_code=403, detail="Forbidden. Access request does not belong to your organization.")

    if req_doc.get("status") != "pending":
        raise HTTPException(status_code=400, detail=f"Request is already {req_doc.get('status')}.")

    email = normalize_email(req_doc["work_email"])
    if db.users.find_one({"google_email": email}):
        raise HTTPException(status_code=409, detail=f"User '{email}' already exists in Syntra.")

    valid_teams: list[dict[str, Any]] = []
    for tid in dict.fromkeys(body.team_ids):
        team = db.teams.find_one({"team_id": tid, "organization_id": org_id})
        if not team:
            raise HTTPException(status_code=404, detail=f"Team '{tid}' not found in your organization.")
        valid_teams.append(team)

    new_user = {
        "user_id": new_id("usr"),
        "google_email": email,
        "name": req_doc.get("full_name") or email.split("@")[0],
        "picture": None,
        "google_sub": None,
        "organization_id": org_id,
        "role": body.role,
        "team_ids": [],
        "status": "invited",
        "created_at": utc_now_iso(),
    }
    db.users.insert_one(new_user)

    field = "manager_ids" if body.role == "manager" else "employee_ids"
    for team in valid_teams:
        assign_user_to_team(db, team, new_user, field)

    db.access_requests.update_one(
        {"request_id": request_id},
        {
            "$set": {
                "organization_id": org_id,
                "organization_name": org["organization_name"] if org else req_doc.get("organization_name"),
                "approved_role": body.role,
                "status": "approved",
                "reviewed_by": user["user_id"],
                "reviewed_at": utc_now_iso(),
            }
        },
    )
    created = db.users.find_one({"user_id": new_user["user_id"]})
    updated_req = db.access_requests.find_one({"request_id": request_id})
    return {
        "access_request": serialize_access_request(updated_req),
        "user": serialize_user(created, include_connection=True),
    }


@router.post("/admin/access-requests/{request_id}/reject")
def admin_reject_access_request(
    request_id: str,
    body: RejectAccessRequestBody,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    org_id = user["organization_id"]
    org = db.organizations.find_one({"organization_id": org_id})
    req_doc = db.access_requests.find_one({"request_id": request_id})
    if not req_doc:
        raise HTTPException(status_code=404, detail="Access request not found.")

    single_org_mode = db.organizations.count_documents({}) == 1
    if not _request_belongs_to_org(db, req_doc, org_id, org, single_org_mode):
        raise HTTPException(status_code=403, detail="Forbidden. Access request does not belong to your organization.")

    if req_doc.get("status") != "pending":
        raise HTTPException(status_code=400, detail=f"Request is already {req_doc.get('status')}.")

    db.access_requests.update_one(
        {"request_id": request_id},
        {
            "$set": {
                "organization_id": org_id,
                "status": "rejected",
                "rejection_reason": body.reason.strip() or None,
                "reviewed_by": user["user_id"],
                "reviewed_at": utc_now_iso(),
            }
        },
    )
    updated_req = db.access_requests.find_one({"request_id": request_id})
    return {"access_request": serialize_access_request(updated_req)}


@router.get("/admin/invitations")
def admin_list_invitations(user: dict[str, Any] = Depends(require_roles("admin"))):
    db = get_db()
    docs = list(db.invitations.find({"organization_id": user["organization_id"]}).sort("created_at", -1))
    return {
        "total_invitations": len(docs),
        "invitations": [serialize_invitation(d) for d in docs],
    }


@router.post("/admin/invitations", status_code=201)
def admin_create_invitation(
    body: CreateInvitationRequest,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]

    if body.team_id:
        team = db.teams.find_one({"team_id": body.team_id, "organization_id": org_id})
        if not team:
            raise HTTPException(status_code=404, detail="Team not found in your organization.")

    code = f"SYN-{secrets.token_hex(3).upper()}"
    expires_at = (datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)).isoformat().replace("+00:00", "Z")
    inv_doc = {
        "invitation_id": new_id("inv"),
        "organization_id": org_id,
        "code": code,
        "role": body.role,
        "email": normalize_email(body.email) or None,
        "team_id": body.team_id or None,
        "max_uses": body.max_uses,
        "used_count": 0,
        "status": "active",
        "expires_at": expires_at,
        "created_by": user["user_id"],
        "created_at": utc_now_iso(),
    }
    db.invitations.insert_one(inv_doc)
    return {"invitation": serialize_invitation(inv_doc)}


@router.delete("/admin/invitations/{invitation_id}")
def admin_revoke_invitation(
    invitation_id: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    inv = db.invitations.find_one({"invitation_id": invitation_id, "organization_id": user["organization_id"]})
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    db.invitations.update_one({"invitation_id": invitation_id}, {"$set": {"status": "revoked"}})
    return {"invitation_id": invitation_id, "status": "revoked"}


# ---------------------------------------------------------------------------
# Authorized Meeting Report endpoint (resolves owner Google account securely)
# ---------------------------------------------------------------------------
@router.get("/meetings/{conference_record_id}/report")
def get_authorized_meeting_report(
    conference_record_id: str,
    owner_user_id: str | None = Query(default=None),
    user: dict[str, Any] = Depends(get_current_user),
):
    import main as app_main

    db = get_db()
    record_id = conference_record_id.strip()

    # If the caller passed a Syntra meeting_id (Calendar event ID) rather than a Google Meet
    # conference_record_id, resolve its linked conference_record_id from transcription_sessions.
    linked_session = db.transcription_sessions.find_one(
        {"organization_id": user["organization_id"], "meeting_id": record_id},
        {"_id": 0},
        sort=[("started_at", -1)],
    )
    if linked_session and linked_session.get("conference_record_id"):
        record_id = linked_session["conference_record_id"]

    # Enforce unified RBAC (org isolation, team ownership, and employee attendance)
    authorize_meeting_access(db, user, conference_record_id, session_doc=linked_session)

    target_email = user["google_email"]
    if owner_user_id and owner_user_id != user["user_id"]:
        if user["role"] != "admin":
            raise HTTPException(
                status_code=403,
                detail="Forbidden. Only Admins can request reports via another authorized organization member's Google account.",
            )
        owner_doc = db.users.find_one({"user_id": owner_user_id, "organization_id": user["organization_id"]})
        if not owner_doc:
            raise HTTPException(status_code=404, detail="Meeting owner not found in your organization.")
        target_email = owner_doc["google_email"]

    credentials = load_user_credentials(target_email, required_scopes=[MEET_SCOPE])
    session = AuthorizedSession(credentials)
    safe_record_id = quote(record_id, safe="")

    record = app_main._meet_get(session, f"/conferenceRecords/{safe_record_id}")
    actual_start = record.get("startTime")
    actual_end = record.get("endTime")
    space_name = record.get("space")
    actual_duration_sec = app_main._duration_seconds(actual_start, actual_end)

    meeting_code, meeting_uri = app_main._get_space_metadata(session, space_name)
    matched_event = app_main._find_calendar_event_for_conference(
        credentials,
        meeting_code,
        actual_start,
        actual_end,
    )

    raw_participants = app_main._list_all_pages(
        session,
        f"/conferenceRecords/{safe_record_id}/participants",
        items_key="participants",
        page_size=250,
    )

    actual_participants = []
    for raw_participant in raw_participants:
        participant = app_main._format_participant(raw_participant)
        participant_id = participant["participant_id"]

        sessions_out = []
        total_seconds: int | None = None
        if participant_id:
            safe_pid = quote(participant_id, safe="")
            raw_sessions = app_main._list_all_pages(
                session,
                f"/conferenceRecords/{safe_record_id}/participants/{safe_pid}/participantSessions",
                items_key="participantSessions",
                page_size=250,
            )
            for raw_session in raw_sessions:
                join_time = raw_session.get("startTime")
                leave_time = raw_session.get("endTime")
                duration = app_main._duration_seconds(join_time, leave_time)
                session_name = raw_session.get("name", "")
                sessions_out.append({
                    "session_id": session_name.rsplit("/", 1)[-1] if session_name else None,
                    "join_time": join_time,
                    "join_time_formatted": app_main._format_ist(join_time),
                    "leave_time": leave_time,
                    "leave_time_formatted": app_main._format_ist(leave_time),
                    "duration_seconds": duration,
                    "duration_formatted": app_main._format_duration(duration),
                })
            total_seconds, _ = compute_session_interval_union_seconds(
                sessions_out,
                conference_end_time=actual_end,
            )

        is_current = participant_matches_user(participant, user)
        actual_participants.append({
            **participant,
            "is_current_user": is_current,
            "matched_user_id": user["user_id"] if is_current else None,
            "total_attendance_duration": {
                "duration_seconds": total_seconds,
                "duration_formatted": app_main._format_duration(total_seconds),
            },
            "total_sessions": len(sessions_out),
            "sessions": sessions_out,
        })

    ensure_indexes(db)
    sync_participant_device_sessions(
        db,
        meeting_id=record_id,
        organization_id=user["organization_id"],
        participants=actual_participants,
    )
    sync_meet_join_leave_events(
        db,
        meeting_id=record_id,
        organization_id=user["organization_id"],
        participants=actual_participants,
    )
    participant_analytics = build_meeting_participant_analytics(
        db,
        meeting_id=record_id,
        organization_id=user["organization_id"],
        participants=actual_participants,
        meeting_start=actual_start,
        meeting_end=actual_end,
    )

    scheduled_start = matched_event.get("start") if matched_event else None
    invited_attendees = [
        {
            "name": person.get("displayName"),
            "email": person.get("email"),
            "status": person.get("responseStatus"),
        }
        for person in (matched_event.get("attendees") or [])
    ] if matched_event else []

    return {
        "meeting": {
            "conference_record_id": record_id,
            "space": space_name,
            "meeting_code": meeting_code,
            "meeting_uri": meeting_uri,
            "calendar_matched": matched_event is not None,
            "title": app_main._event_title(matched_event),
            "date": app_main._meeting_date_ist(actual_start, scheduled_start),
            "timezone": app_main.IST_TIMEZONE_NAME,
            "team_id": assignment["team_id"] if assignment else None,
            "organizer": matched_event.get("organizer", {}) if matched_event else {},
            "scheduled_timing": app_main._format_scheduled_timing(matched_event),
            "actual_timing": {
                "actual_start_time": actual_start,
                "actual_start_time_formatted": app_main._format_ist(actual_start),
                "actual_end_time": actual_end,
                "actual_end_time_formatted": app_main._format_ist(actual_end),
            },
            "duration": {
                "duration_seconds": actual_duration_sec,
                "duration_formatted": app_main._format_duration(actual_duration_sec),
            },
        },
        "invited_attendees": invited_attendees,
        "participants_summary": {
            "total_participants": len(actual_participants),
        },
        "participants": actual_participants,
        "participant_analytics": participant_analytics,
    }
