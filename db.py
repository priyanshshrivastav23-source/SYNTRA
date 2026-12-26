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


def ensure_indexes(db: Database) -> None:
    db.organizations.create_index([("organization_id", ASCENDING)], unique=True)
    db.teams.create_index([("team_id", ASCENDING)], unique=True)
    db.teams.create_index([("organization_id", ASCENDING)])
    db.users.create_index([("user_id", ASCENDING)], unique=True)
    db.users.create_index([("google_email", ASCENDING)], unique=True)
    db.users.create_index([("organization_id", ASCENDING), ("role", ASCENDING)])
    db.meeting_assignments.create_index(
        [("organization_id", ASCENDING), ("meeting_key", ASCENDING)],
        unique=True,
    )
    db.meeting_assignments.create_index([("team_id", ASCENDING)])
    db.invitations.create_index([("invitation_id", ASCENDING)], unique=True)
    db.invitations.create_index([("code", ASCENDING)], unique=True)
    db.invitations.create_index([("organization_id", ASCENDING), ("status", ASCENDING)])
    db.access_requests.create_index([("request_id", ASCENDING)], unique=True)
    db.access_requests.create_index([("work_email", ASCENDING)])
    db.access_requests.create_index([("status", ASCENDING)])
    db.access_requests.create_index([("organization_id", ASCENDING), ("status", ASCENDING)])
