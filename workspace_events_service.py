"""Google Workspace Events API, Pub/Sub Pull Subscriber & Idempotent Ingest Jobs.

Provides:
- Workspace Events API v1 subscription creation & renewal (`subscriptions.patch` ttl)
  for `//meet.googleapis.com/spaces/{space}`.
- Cloud Pub/Sub REST v1 `:pull` and `:acknowledge` processing for Meet lifecycle
  events (`conference.v2.ended`, `participant.v2.joined/left`,
  `transcript.v2.fileGenerated`, `subscription.v1.expirationReminder`).
- Idempotent, retryable `ingest_jobs` queue + reconciliation polling so ingest
  never depends solely on a user pressing OFF.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from google.auth.transport.requests import AuthorizedSession
from pymongo.database import Database

from db import ensure_indexes
from meet_sync_service import sync_meet_participants_for_meeting
from rbac import load_user_credentials, utc_now_iso

logger = logging.getLogger("syntra.workspace_events")

WORKSPACE_EVENTS_BASE = "https://workspaceevents.googleapis.com/v1"
PUBSUB_BASE = "https://pubsub.googleapis.com/v1"
MEET_SCOPE = "https://www.googleapis.com/auth/meetings.space.readonly"

MEET_EVENT_TYPES = [
    "google.workspace.meet.conference.v2.ended",
    "google.workspace.meet.participant.v2.joined",
    "google.workspace.meet.participant.v2.left",
    "google.workspace.meet.transcript.v2.fileGenerated",
]


def _job_id_for_meeting(organization_id: str, meeting_id: str) -> str:
    raw = f"{organization_id}|{meeting_id}"
    return f"job_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:20]}"


def enqueue_ingest_job(
    db: Database,
    *,
    organization_id: str,
    meeting_id: str,
    initiated_by: str,
    meeting_link: str | None = None,
    conference_record_id: str | None = None,
    reference_started_at: str | None = None,
    trigger: str = "reconcile",
) -> dict[str, Any]:
    """Idempotently enqueue a meeting ingest job without duplicating active work."""
    ensure_indexes(db)
    job_id = _job_id_for_meeting(organization_id, meeting_id)
    now = utc_now_iso()

    existing = db.ingest_jobs.find_one({"job_id": job_id}, {"_id": 0})
    if existing and existing.get("status") in ("running", "completed"):
        return existing

    doc = {
        "job_id": job_id,
        "organization_id": organization_id,
        "meeting_id": meeting_id,
        "initiated_by": initiated_by,
        "meeting_link": meeting_link,
        "conference_record_id": conference_record_id,
        "reference_started_at": reference_started_at,
        "trigger": trigger,
        "status": "queued",
        "attempts": existing.get("attempts", 0) if existing else 0,
        "next_retry_at": now,
        "last_error": None,
        "updated_at": now,
    }
    db.ingest_jobs.update_one(
        {"job_id": job_id},
        {"$set": doc, "$setOnInsert": {"created_at": now}},
        upsert=True,
    )
    return doc


def run_ingest_job(db: Database, job: dict[str, Any], max_attempts: int = 5) -> dict[str, Any]:
    """Execute an ingest job with bounded exponential-backoff retry tracking."""
    job_id = job["job_id"]
    org_id = job["organization_id"]
    meeting_id = job["meeting_id"]
    attempts = int(job.get("attempts") or 0) + 1
    now = utc_now_iso()

    db.ingest_jobs.update_one(
        {"job_id": job_id},
        {"$set": {"status": "running", "attempts": attempts, "updated_at": now}},
    )

    user_doc = db.users.find_one({"user_id": job.get("initiated_by"), "organization_id": org_id})
    if not user_doc:
        user_doc = db.users.find_one({"organization_id": org_id, "role": "admin", "status": "active"})
    if not user_doc:
        err = "No active organization user found to authorize Google Meet sync."
        db.ingest_jobs.update_one(
            {"job_id": job_id},
            {"$set": {"status": "failed", "last_error": err, "updated_at": utc_now_iso()}},
        )
        return {"job_id": job_id, "status": "failed", "error": err}

    try:
        res = sync_meet_participants_for_meeting(
            db,
            meeting_id=meeting_id,
            organization_id=org_id,
            user=user_doc,
            meeting_link=job.get("meeting_link"),
            conference_record_id=job.get("conference_record_id"),
            reference_started_at=job.get("reference_started_at"),
            max_attempts=2,
        )
        sync_status = res.get("participant_sync_status")
        if sync_status in ("SUCCESS", "ZERO_PARTICIPANTS"):
            db.ingest_jobs.update_one(
                {"job_id": job_id},
                {
                    "$set": {
                        "status": "completed",
                        "conference_record_id": res.get("conference_record_id"),
                        "last_error": None,
                        "updated_at": utc_now_iso(),
                    }
                },
            )
            return {"job_id": job_id, "status": "completed", "sync": res}

        # Retryable or terminal error
        err = res.get("participant_sync_error") or f"Sync returned {sync_status}"
        if attempts >= max_attempts or sync_status in ("NO_MEET_LINK", "PERMISSION_DENIED"):
            next_status = "failed"
            next_retry = None
        else:
            next_status = "queued"
            backoff_sec = min(300, 15 * (2 ** (attempts - 1)))
            next_retry = (
                (datetime.now(timezone.utc) + timedelta(seconds=backoff_sec))
                .isoformat()
                .replace("+00:00", "Z")
            )
        db.ingest_jobs.update_one(
            {"job_id": job_id},
            {
                "$set": {
                    "status": next_status,
                    "last_error": err,
                    "next_retry_at": next_retry,
                    "updated_at": utc_now_iso(),
                }
            },
        )
        return {"job_id": job_id, "status": next_status, "error": err}
    except Exception as exc:
        db.ingest_jobs.update_one(
            {"job_id": job_id},
            {"$set": {"status": "failed", "last_error": str(exc), "updated_at": utc_now_iso()}},
        )
        return {"job_id": job_id, "status": "failed", "error": str(exc)}


def reconcile_pending_meetings(db: Database, *, organization_id: str | None = None, limit: int = 20) -> dict[str, Any]:
    """Find sessions missing Meet sync (e.g., user closed tab without pressing OFF) and run ingest."""
    ensure_indexes(db)
    query: dict[str, Any] = {
        "participant_sync_status": {"$nin": ["SUCCESS", "ZERO_PARTICIPANTS", "NO_MEET_LINK"]},
    }
    if organization_id:
        query["organization_id"] = organization_id

    sessions = list(db.transcription_sessions.find(query, {"_id": 0}).sort("started_at", -1))[:limit]
    processed: list[dict[str, Any]] = []
    for sess in sessions:
        if not (sess.get("meeting_link") or sess.get("conference_record_id")):
            continue
        job = enqueue_ingest_job(
            db,
            organization_id=sess["organization_id"],
            meeting_id=sess["meeting_id"],
            initiated_by=sess["initiated_by"],
            meeting_link=sess.get("meeting_link"),
            conference_record_id=sess.get("conference_record_id"),
            reference_started_at=sess.get("started_at"),
            trigger="reconciliation_poll",
        )
        if job.get("status") == "queued":
            processed.append(run_ingest_job(db, job))
    return {"checked_sessions": len(sessions), "processed_jobs": len(processed), "results": processed}


def create_or_renew_space_subscription(
    db: Database,
    *,
    user_email: str,
    space_name: str,
    pubsub_topic: str,
    ttl_seconds: int = 86400,
) -> dict[str, Any]:
    """Create or renew a Google Workspace Events API v1 subscription for a Meet space."""
    ensure_indexes(db)
    creds = load_user_credentials(user_email, required_scopes=[MEET_SCOPE])
    session = AuthorizedSession(creds)

    target = f"//meet.googleapis.com/{space_name.lstrip('/')}"
    existing = db.workspace_subscriptions.find_one({"target_resource": target}, {"_id": 0})
    if existing and existing.get("subscription_name"):
        sub_name = existing["subscription_name"]
        resp = session.patch(
            f"{WORKSPACE_EVENTS_BASE}/{sub_name}",
            params={"updateMask": "ttl"},
            json={"ttl": f"{ttl_seconds}s"},
            timeout=20,
        )
        if resp.ok:
            data = resp.json()
            db.workspace_subscriptions.update_one(
                {"subscription_name": sub_name},
                {"$set": {"expire_time": data.get("expireTime"), "updated_at": utc_now_iso()}},
            )
            return {"action": "renewed", "subscription": data}

    resp = session.post(
        f"{WORKSPACE_EVENTS_BASE}/subscriptions",
        json={
            "targetResource": target,
            "eventTypes": MEET_EVENT_TYPES,
            "notificationEndpoint": {"pubsubTopic": pubsub_topic},
            "ttl": f"{ttl_seconds}s",
        },
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    sub_name = data.get("name") or (data.get("response") or {}).get("name")
    if sub_name:
        db.workspace_subscriptions.update_one(
            {"subscription_name": sub_name},
            {
                "$set": {
                    "subscription_name": sub_name,
                    "target_resource": target,
                    "pubsub_topic": pubsub_topic,
                    "user_email": user_email,
                    "expire_time": data.get("expireTime"),
                    "updated_at": utc_now_iso(),
                }
            },
            upsert=True,
        )
    return {"action": "created", "subscription": data}


def pull_pubsub_meet_events(
    db: Database,
    *,
    subscription_path: str,
    user_email: str,
    max_messages: int = 20,
) -> dict[str, Any]:
    """Pull Meet Workspace Events from a Cloud Pub/Sub subscription and process idempotently."""
    creds = load_user_credentials(user_email, required_scopes=[MEET_SCOPE])
    session = AuthorizedSession(creds)

    pull_resp = session.post(
        f"{PUBSUB_BASE}/{subscription_path.lstrip('/')}:pull",
        json={"maxMessages": max_messages},
        timeout=20,
    )
    if not pull_resp.ok:
        return {"pulled": 0, "error": f"Pub/Sub pull failed (HTTP {pull_resp.status_code})"}

    received = pull_resp.json().get("receivedMessages") or []
    ack_ids: list[str] = []
    handled = 0

    for item in received:
        ack_id = item.get("ackId")
        msg = item.get("message") or {}
        attrs = msg.get("attributes") or {}
        event_type = attrs.get("ce-type") or ""
        raw_b64 = msg.get("data") or ""
        payload = {}
        if raw_b64:
            try:
                payload = json.loads(base64.b64decode(raw_b64).decode("utf-8"))
            except Exception:
                payload = {}

        if event_type == "google.workspace.events.subscription.v1.expirationReminder":
            sub_name = payload.get("subscription") or attrs.get("ce-subject")
            if sub_name:
                session.patch(
                    f"{WORKSPACE_EVENTS_BASE}/{sub_name}",
                    params={"updateMask": "ttl"},
                    json={"ttl": "86400s"},
                    timeout=20,
                )
        elif event_type.startswith("google.workspace.meet."):
            conf_name = (payload.get("conferenceRecord") or {}).get("name") or ""
            conf_id = conf_name.rsplit("/", 1)[-1] if conf_name else None
            if conf_id:
                for sess in db.transcription_sessions.find(
                    {"conference_record_id": conf_id}, {"_id": 0}
                ):
                    job = enqueue_ingest_job(
                        db,
                        organization_id=sess["organization_id"],
                        meeting_id=sess["meeting_id"],
                        initiated_by=sess["initiated_by"],
                        conference_record_id=conf_id,
                        trigger=event_type,
                    )
                    run_ingest_job(db, job)
                    handled += 1

        if ack_id:
            ack_ids.append(ack_id)

    if ack_ids:
        session.post(
            f"{PUBSUB_BASE}/{subscription_path.lstrip('/')}:acknowledge",
            json={"ackIds": ack_ids},
            timeout=20,
        )

    return {"pulled": len(received), "acked": len(ack_ids), "handled": handled}
