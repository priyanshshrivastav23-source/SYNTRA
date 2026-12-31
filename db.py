import logging
import os
from functools import lru_cache
from urllib.parse import urlparse

from fastapi import HTTPException
from pymongo import ASCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import (
    ConfigurationError,
    OperationFailure,
    PyMongoError,
    ServerSelectionTimeoutError,
)

try:
    import certifi
except ImportError:  # pragma: no cover
    certifi = None  # type: ignore[assignment]

logger = logging.getLogger("syntra.db")


def get_mongo_uri() -> str:
    return (os.getenv("MONGODB_URI") or "").strip()


def get_db_name() -> str:
    # Support both MONGODB_DB_NAME and MONGODB_DATABASE for .env compatibility.
    return (
        os.getenv("MONGODB_DB_NAME")
        or os.getenv("MONGODB_DATABASE")
        or "syntra"
    ).strip() or "syntra"


def _has_placeholder_password(uri: str) -> bool:
    try:
        parsed = urlparse(uri)
        pw = (parsed.password or "").strip().lower()
        return (
            ("<" in pw and ">" in pw)
            or pw in {"password", "db_password", "your_password", "replace_me"}
        )
    except ValueError:
        return False


def _validate_uri(uri: str) -> None:
    if not uri:
        raise HTTPException(
            status_code=503,
            detail="MongoDB is not configured. Set MONGODB_URI in .env to enable organization and RBAC features.",
        )
    if _has_placeholder_password(uri):
        raise HTTPException(
            status_code=503,
            detail=(
                "MongoDB URI still contains a placeholder password (such as <db_password>). "
                "Replace it in .env with your real MongoDB Atlas database user password (URL-encode special characters)."
            ),
        )


def _friendly_mongo_error(exc: Exception) -> str:
    if isinstance(exc, OperationFailure):
        if exc.code == 8000 or "bad auth" in str(exc).lower() or "authentication failed" in str(exc).lower():
            return (
                "MongoDB authentication failed. Verify your Atlas database username, password "
                "(URL-encode special characters like @ : / ? #), and user permissions in .env."
            )
        return f"MongoDB operation failed (code {exc.code}). Check database permissions and configuration."
    if isinstance(exc, ConfigurationError):
        return (
            "MongoDB connection configuration or DNS/SRV lookup failed. "
            "Verify the cluster hostname in MONGODB_URI and your internet connectivity."
        )
    if isinstance(exc, ServerSelectionTimeoutError):
        return (
            "MongoDB server is unreachable or timed out. "
            "Check MongoDB Atlas Network Access (IP allowlist) or verify your local MongoDB service is running."
        )
    return f"MongoDB connection error ({exc.__class__.__name__}). Verify MONGODB_URI and database status."


@lru_cache(maxsize=1)
def _get_client_cached(uri: str) -> MongoClient:
    kwargs: dict = {
        "serverSelectionTimeoutMS": 5000,
        "connectTimeoutMS": 5000,
    }
    if uri.startswith("mongodb+srv://") and certifi is not None:
        kwargs["tlsCAFile"] = certifi.where()
    return MongoClient(uri, **kwargs)


def reset_db_cache() -> None:
    _get_client_cached.cache_clear()


def get_db() -> Database:
    uri = get_mongo_uri()
    _validate_uri(uri)
    db_name = get_db_name()
    try:
        client = _get_client_cached(uri)
        client.admin.command("ping")
        return client[db_name]
    except HTTPException:
        raise
    except PyMongoError as exc:
        logger.warning("MongoDB connection failed: %s (code=%s)", exc.__class__.__name__, getattr(exc, "code", None))
        raise HTTPException(
            status_code=503,
            detail=_friendly_mongo_error(exc),
        ) from exc


def is_db_configured() -> bool:
    return bool(get_mongo_uri())


def check_db_health() -> dict:
    uri = get_mongo_uri()
    db_name = get_db_name()
    if not uri:
        return {
            "configured": False,
            "connected": False,
            "database": db_name,
            "message": "MONGODB_URI is not set in .env.",
        }
    if _has_placeholder_password(uri):
        return {
            "configured": True,
            "connected": False,
            "database": db_name,
            "message": (
                "MONGODB_URI still contains a placeholder password (such as <db_password>). "
                "Update .env with your real MongoDB Atlas database user password."
            ),
        }
    try:
        client = _get_client_cached(uri)
        client.admin.command("ping")
        return {
            "configured": True,
            "connected": True,
            "database": db_name,
            "message": "MongoDB connected successfully.",
        }
    except PyMongoError as exc:
        return {
            "configured": True,
            "connected": False,
            "database": db_name,
            "message": _friendly_mongo_error(exc),
        }


def _ensure_index_with_options(
    collection,
    keys: list[tuple[str, int]],
    *,
    unique: bool = False,
    sparse: bool = False,
) -> None:
    """Create an index, safely replacing it if an existing index on the same key conflicts on unique/sparse."""
    existing_info = collection.index_information()
    expected_key = list(keys)
    for name, info in existing_info.items():
        if name == "_id_":
            continue
        if list(info.get("key") or []) == expected_key:
            same_unique = bool(info.get("unique", False)) == unique
            same_sparse = bool(info.get("sparse", False)) == sparse
            if same_unique and same_sparse:
                return
            logger.info(
                "Replacing conflicting index '%s' on %s (unique=%s->%s, sparse=%s->%s).",
                name,
                collection.name,
                bool(info.get("unique", False)),
                unique,
                bool(info.get("sparse", False)),
                sparse,
            )
            collection.drop_index(name)
            break

    kwargs: dict = {}
    if unique:
        kwargs["unique"] = True
    if sparse:
        kwargs["sparse"] = True
    collection.create_index(keys, **kwargs)


def ensure_indexes(db: Database) -> None:
    _ensure_index_with_options(db.organizations, [("organization_id", ASCENDING)], unique=True)
    _ensure_index_with_options(db.teams, [("team_id", ASCENDING)], unique=True)
    _ensure_index_with_options(db.teams, [("organization_id", ASCENDING)])
    _ensure_index_with_options(db.users, [("user_id", ASCENDING)], unique=True)
    _ensure_index_with_options(db.users, [("google_email", ASCENDING)], unique=True)
    _ensure_index_with_options(db.users, [("organization_id", ASCENDING), ("role", ASCENDING)])
    _ensure_index_with_options(
        db.meeting_assignments,
        [("organization_id", ASCENDING), ("meeting_key", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(db.meeting_assignments, [("team_id", ASCENDING)])
    _ensure_index_with_options(db.invitations, [("invitation_id", ASCENDING)], unique=True)
    _ensure_index_with_options(db.invitations, [("code", ASCENDING)], unique=True, sparse=True)
    _ensure_index_with_options(db.invitations, [("code_hash", ASCENDING)], unique=True, sparse=True)
    _ensure_index_with_options(db.invitations, [("token_hash", ASCENDING)], unique=True, sparse=True)
    _ensure_index_with_options(
        db.invitations,
        [("organization_id", ASCENDING), ("status", ASCENDING), ("expires_at", ASCENDING)],
    )
    _ensure_index_with_options(
        db.team_memberships,
        [("team_id", ASCENDING), ("user_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(db.team_memberships, [("user_id", ASCENDING), ("status", ASCENDING)])
    _ensure_index_with_options(db.notifications, [("notification_id", ASCENDING)], unique=True)
    _ensure_index_with_options(
        db.notifications,
        [("user_id", ASCENDING), ("read_status", ASCENDING), ("created_at", ASCENDING)],
    )
    _ensure_index_with_options(
        db.push_subscriptions,
        [("user_id", ASCENDING), ("endpoint", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(db.access_requests, [("request_id", ASCENDING)], unique=True)
    _ensure_index_with_options(db.access_requests, [("work_email", ASCENDING)])
    _ensure_index_with_options(db.access_requests, [("status", ASCENDING)])
    _ensure_index_with_options(db.access_requests, [("organization_id", ASCENDING), ("status", ASCENDING)])

    # Live transcription & AI meeting intelligence indexes
    _ensure_index_with_options(db.transcription_sessions, [("session_id", ASCENDING)], unique=True)
    _ensure_index_with_options(
        db.transcription_sessions,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("started_at", ASCENDING)],
    )
    _ensure_index_with_options(
        db.transcript_segments,
        [("meeting_id", ASCENDING), ("segment_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.transcript_segments,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("start_ms", ASCENDING)],
    )
    _ensure_index_with_options(
        db.meeting_summaries,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(db.action_items, [("action_item_id", ASCENDING)], unique=True)
    _ensure_index_with_options(
        db.action_items,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING)],
    )
    _ensure_index_with_options(
        db.meeting_speakers,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("speaker_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.participant_identity_mappings,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("provider_participant_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.participant_device_observations,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("participant_key", ASCENDING)],
        unique=True,
    )
    # Participant Activity & Device Analytics indexes
    _ensure_index_with_options(
        db.participant_activity_events,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("event_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.participant_activity_events,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("participant_id", ASCENDING), ("timestamp", ASCENDING)],
    )
    _ensure_index_with_options(
        db.participant_activity_summary,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("participant_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.participant_device_sessions,
        [
            ("organization_id", ASCENDING),
            ("meeting_id", ASCENDING),
            ("participant_id", ASCENDING),
            ("participant_session_id", ASCENDING),
        ],
        unique=True,
    )
    _ensure_index_with_options(
        db.meeting_participants,
        [("organization_id", ASCENDING), ("meeting_id", ASCENDING), ("participant_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.meet_native_transcript_entries,
        [("organization_id", ASCENDING), ("conference_record_id", ASCENDING), ("entry_id", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(
        db.workspace_subscriptions,
        [("subscription_name", ASCENDING)],
        unique=True,
    )
    _ensure_index_with_options(db.ingest_jobs, [("job_id", ASCENDING)], unique=True)
    _ensure_index_with_options(db.ingest_jobs, [("status", ASCENDING), ("next_retry_at", ASCENDING)])
