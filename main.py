import hmac
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession, Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from oauthlib.oauth2.rfc6749.errors import (
    InsecureTransportError,
    InvalidGrantError,
    MismatchingStateError,
    OAuth2Error,
)
from starlette.middleware.sessions import SessionMiddleware

from db import get_db
from rbac import authorize_meeting_access, get_current_user
from reliability import configure_structured_logging

configure_structured_logging()

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger("syntra")

SESSION_SECRET = (os.getenv("SESSION_SECRET") or "").strip()
if not SESSION_SECRET:
    raise RuntimeError(
        "SESSION_SECRET is missing or empty. Set SESSION_SECRET in .env before starting the server."
    )

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
MEET_SCOPE = "https://www.googleapis.com/auth/meetings.space.readonly"
GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
OPENID_SCOPE = "openid"
EMAIL_SCOPE = "https://www.googleapis.com/auth/userinfo.email"
PROFILE_SCOPE = "https://www.googleapis.com/auth/userinfo.profile"

SCOPES = [
    OPENID_SCOPE,
    EMAIL_SCOPE,
    PROFILE_SCOPE,
    CALENDAR_SCOPE,
    MEET_SCOPE,
]

ADMIN_GMAIL_SCOPES = [*SCOPES, GMAIL_SEND_SCOPE]

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000").strip().rstrip("/")
USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"

MEET_API_BASE = "https://meet.googleapis.com/v2"
IST_TIMEZONE_NAME = "Asia/Kolkata"
IST_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")
UNAVAILABLE_TITLE = "Meeting title unavailable"
_MEET_URL_CODE_RE = re.compile(r"meet\.google\.com/([a-z]{3}-[a-z]{4}-[a-z]{3})", re.IGNORECASE)

CLIENT_SECRETS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

REDIRECT_URI = os.getenv(
    "GOOGLE_REDIRECT_URI",
    "http://localhost:8000/auth/google/callback",
).strip()

_parsed_redirect = urlparse(REDIRECT_URI)
_is_local_http = (
    _parsed_redirect.scheme == "http"
    and _parsed_redirect.hostname in {"localhost", "127.0.0.1"}
)
if _is_local_http:
    # oauthlib requires HTTPS by default; allow plain HTTP only for localhost dev callbacks.
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

app = FastAPI(title="Syntra – Meeting Intelligence Platform")

_allowed_origins = list({
    FRONTEND_URL,
    "http://localhost:3000",
    "http://127.0.0.1:3000",
})

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="syntra_session",
    same_site="lax",
    https_only=_parsed_redirect.scheme == "https",
)


@app.get("/")
def root():
    return {
        "app": "Syntra",
        "status": "running",
        "message": "Syntra backend is operational",
    }


def _clear_oauth_session(request: Request) -> None:
    request.session.pop("oauth_state", None)
    request.session.pop("code_verifier", None)
    request.session.pop("redirect_frontend", None)
    request.session.pop("entry_context", None)
    request.session.pop("return_to", None)
    request.session.pop("include_gmail", None)


def _clear_identity_session(request: Request) -> None:
    request.session.pop("google_email", None)
    request.session.pop("google_name", None)
    request.session.pop("google_picture", None)
    request.session.pop("google_sub", None)


def _safe_return_to(raw_path: str | None) -> str | None:
    if not raw_path:
        return None
    candidate = raw_path.strip()
    # Allow only same-origin relative frontend paths (prevents open redirects).
    if candidate.startswith("/") and not candidate.startswith("//") and "\\" not in candidate:
        return candidate
    return None


def _fetch_google_userinfo(credentials: Credentials) -> dict:
    try:
        session = AuthorizedSession(credentials)
        resp = session.get(USERINFO_URL, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict):
                return data
    except Exception:
        logger.warning("Could not fetch Google userinfo profile.")
    return {}


def _load_client_config() -> dict:
    if not CLIENT_SECRETS_FILE.exists():
        raise HTTPException(
            status_code=500,
            detail=(
                "OAuth configuration file credentials.json was not found "
                f"in {BASE_DIR}."
            ),
        )

    try:
        with CLIENT_SECRETS_FILE.open("r", encoding="utf-8") as file:
            client_config = json.load(file)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=500,
            detail="credentials.json is not valid JSON.",
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail="Unable to read credentials.json.",
        ) from exc

    if not isinstance(client_config, dict) or "web" not in client_config:
        raise HTTPException(
            status_code=500,
            detail=(
                "credentials.json must use a Google OAuth 'Web application' client configuration "
                "(missing top-level 'web' key)."
            ),
        )

    web_config = client_config["web"]
    redirect_uris = web_config.get("redirect_uris")
    if not redirect_uris:
        logger.warning(
            "credentials.json does not include 'redirect_uris'. Ensure '%s' is registered under "
            "Authorized redirect URIs in Google Cloud Console.",
            REDIRECT_URI,
        )
    elif REDIRECT_URI not in redirect_uris:
        logger.warning(
            "Configured REDIRECT_URI '%s' is not listed in credentials.json redirect_uris: %s",
            REDIRECT_URI,
            redirect_uris,
        )

    return client_config


# 1. Create OAuth flow
def create_flow(
    state: str | None = None,
    code_verifier: str | None = None,
    scopes: list[str] | None = None,
) -> Flow:
    client_config = _load_client_config()

    flow = Flow.from_client_config(
        client_config,
        scopes=scopes or SCOPES,
        state=state,
        code_verifier=code_verifier,
        redirect_uri=REDIRECT_URI,
        autogenerate_code_verifier=code_verifier is None,
    )
    return flow


@app.get("/health/db")
def health_db():
    from db import check_db_health

    return check_db_health()


# 2. Start Google login
@app.get("/auth/admin/login")
def admin_google_login():
    return RedirectResponse("/auth/google/login?next=frontend&entry=admin&select_account=1", status_code=307)


@app.get("/auth/gmail/connect")
def connect_gmail_scope(return_to: str | None = Query(default="/dashboard/admin")):
    safe = _safe_return_to(return_to) or "/dashboard/admin"
    return RedirectResponse(
        f"/auth/google/login?next=frontend&include_gmail=1&select_account=1&return_to={quote(safe, safe='')}",
        status_code=307,
    )


@app.get("/auth/google/login")
def google_login(
    request: Request,
    next: str | None = Query(default=None),
    entry: str | None = Query(default=None),
    select_account: int = Query(default=0),
    include_gmail: int = Query(default=0),
    return_to: str | None = Query(default=None),
):
    # Ensure session cookie is set on the exact same host as REDIRECT_URI
    # (prevents state-missing errors when visiting 127.0.0.1 vs localhost).
    if (
        _parsed_redirect.hostname
        and request.url.hostname
        and request.url.hostname != _parsed_redirect.hostname
        and {request.url.hostname, _parsed_redirect.hostname} == {"localhost", "127.0.0.1"}
    ):
        canonical_login_url = str(
            request.url.replace(hostname=_parsed_redirect.hostname)
        )
        return RedirectResponse(canonical_login_url, status_code=307)

    # Clear stale identity before a fresh account-selection or invite sign-in
    # to prevent cross-account bleed and session fixation.
    if select_account or entry == "invite" or next == "frontend":
        _clear_identity_session(request)

    requested_scopes = ADMIN_GMAIL_SCOPES if include_gmail else SCOPES
    prompt_value = "select_account consent" if (select_account or entry == "invite" or next == "frontend") else "consent"

    try:
        flow = create_flow(scopes=requested_scopes)
        authorization_url, state = flow.authorization_url(
            access_type="offline",
            prompt=prompt_value,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to initialize Google OAuth login flow.")
        raise HTTPException(
            status_code=500,
            detail="Failed to start Google OAuth login flow. Check server logs and credentials.json.",
        ) from exc

    request.session["oauth_state"] = state
    request.session["code_verifier"] = flow.code_verifier
    request.session["include_gmail"] = bool(include_gmail)
    if next == "frontend":
        request.session["redirect_frontend"] = True
    else:
        request.session.pop("redirect_frontend", None)
    if entry:
        request.session["entry_context"] = entry
    else:
        request.session.pop("entry_context", None)

    safe_return = _safe_return_to(return_to)
    if safe_return:
        request.session["return_to"] = safe_return
    else:
        request.session.pop("return_to", None)

    return RedirectResponse(authorization_url)


# 3. Google OAuth callback
@app.get("/auth/google/callback")
def google_callback(request: Request):
    oauth_error = request.query_params.get("error")
    if oauth_error:
        _clear_oauth_session(request)
        error_description = request.query_params.get("error_description")
        message = f"Google OAuth authorization failed: {oauth_error}"
        if error_description:
            message += f" ({error_description})"
        raise HTTPException(status_code=400, detail=message)

    code = request.query_params.get("code")
    if not code:
        _clear_oauth_session(request)
        raise HTTPException(
            status_code=400,
            detail="Authorization code missing from Google callback URL.",
        )

    expected_state = request.session.get("oauth_state")
    if not expected_state:
        raise HTTPException(
            status_code=400,
            detail=(
                "OAuth state missing from session. Please start login at "
                f"{_parsed_redirect.scheme}://{_parsed_redirect.netloc}/auth/google/login "
                "and ensure cookies are enabled."
            ),
        )

    returned_state = request.query_params.get("state")
    if not returned_state or not hmac.compare_digest(returned_state, expected_state):
        _clear_oauth_session(request)
        raise HTTPException(
            status_code=400,
            detail="OAuth state mismatch. Please restart the Google login flow.",
        )

    code_verifier = request.session.get("code_verifier")
    include_gmail = bool(request.session.get("include_gmail"))
    callback_scopes = ADMIN_GMAIL_SCOPES if include_gmail else SCOPES

    try:
        flow = create_flow(state=expected_state, code_verifier=code_verifier, scopes=callback_scopes)
        flow.fetch_token(authorization_response=str(request.url))
    except HTTPException:
        _clear_oauth_session(request)
        raise
    except InsecureTransportError as exc:
        _clear_oauth_session(request)
        raise HTTPException(
            status_code=500,
            detail="OAuth callback requires HTTPS (or localhost with OAUTHLIB_INSECURE_TRANSPORT=1).",
        ) from exc
    except MismatchingStateError as exc:
        _clear_oauth_session(request)
        raise HTTPException(
            status_code=400,
            detail="OAuth state mismatch during token exchange. Please login again.",
        ) from exc
    except InvalidGrantError as exc:
        _clear_oauth_session(request)
        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid or expired authorization code (or PKCE/redirect_uri mismatch). "
                "Verify that the redirect URI matches Google Cloud Console and restart login."
            ),
        ) from exc
    except OAuth2Error as exc:
        _clear_oauth_session(request)
        logger.warning("OAuth2 error during token exchange: %s", exc.error)
        raise HTTPException(
            status_code=400,
            detail=f"Google OAuth token exchange failed: {exc.error}",
        ) from exc
    except Exception as exc:
        _clear_oauth_session(request)
        logger.exception("Unexpected error during Google OAuth token exchange.")
        raise HTTPException(
            status_code=500,
            detail="Unexpected error while exchanging the Google authorization code for tokens.",
        ) from exc

    credentials = flow.credentials
    token_data = json.loads(credentials.to_json())
    redirect_to_frontend = bool(request.session.get("redirect_frontend"))
    entry_context = request.session.get("entry_context")
    return_to = _safe_return_to(request.session.get("return_to"))

    # Preserve an existing refresh_token if Google omitted one on re-authorization.
    if not token_data.get("refresh_token") and TOKEN_FILE.exists():
        try:
            existing_token = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            if existing_token.get("refresh_token"):
                token_data["refresh_token"] = existing_token["refresh_token"]
        except (OSError, json.JSONDecodeError):
            pass

    try:
        TOKEN_FILE.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
    except OSError as exc:
        _clear_oauth_session(request)
        logger.exception("Failed to save OAuth token file.")
        raise HTTPException(
            status_code=500,
            detail="Google authentication succeeded, but saving token.json failed.",
        ) from exc

    userinfo = _fetch_google_userinfo(credentials)
    google_email = (userinfo.get("email") or "").strip().lower()
    if google_email:
        from rbac import save_user_google_token

        save_user_google_token(google_email, dict(token_data))
        request.session["google_email"] = google_email
        request.session["google_name"] = userinfo.get("name") or google_email.split("@")[0]
        request.session["google_picture"] = userinfo.get("picture")
        request.session["google_sub"] = userinfo.get("sub")

    _clear_oauth_session(request)

    if redirect_to_frontend:
        if return_to:
            return RedirectResponse(f"{FRONTEND_URL}{return_to}", status_code=302)
        suffix = "?entry=admin" if entry_context == "admin" else ""
        return RedirectResponse(f"{FRONTEND_URL}/auth/callback{suffix}", status_code=302)

    return {
        "message": "Google account connected successfully!",
        "status": "authenticated",
        "email": google_email or None,
        "has_refresh_token": bool(token_data.get("refresh_token")),
    }


# 4. Get valid Google credentials
def get_credentials(
    required_scopes: list[str] | None = None,
    google_email: str | None = None,
) -> Credentials:
    if google_email:
        from rbac import load_user_credentials

        return load_user_credentials(google_email, required_scopes=required_scopes)

    if not TOKEN_FILE.exists():
        raise HTTPException(
            status_code=401,
            detail="Please connect your Google account first via /auth/google/login.",
        )

    try:
        # Load without overriding scopes so missing permissions in token.json are detected accurately.
        credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE))
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        raise HTTPException(
            status_code=401,
            detail="Stored Google token is invalid or corrupted. Please login again via /auth/google/login.",
        ) from exc

    if credentials.expired:
        if not credentials.refresh_token:
            raise HTTPException(
                status_code=401,
                detail="Google authentication expired and no refresh token is available. Please login again via /auth/google/login.",
            )
        try:
            credentials.refresh(GoogleRequest())
            TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
        except RefreshError as exc:
            raise HTTPException(
                status_code=401,
                detail="Google authentication expired or was revoked. Please login again via /auth/google/login.",
            ) from exc
        except OSError as exc:
            logger.exception("Failed to persist refreshed Google token.")
            raise HTTPException(
                status_code=500,
                detail="Token refreshed, but failed to update token.json.",
            ) from exc

    if not credentials.valid:
        raise HTTPException(
            status_code=401,
            detail="Google authentication is invalid or expired. Please login again via /auth/google/login.",
        )

    if required_scopes and not credentials.has_scopes(required_scopes):
        missing = [scope for scope in required_scopes if not credentials.has_scopes([scope])]
        raise HTTPException(
            status_code=403,
            detail=(
                "Missing required Google OAuth permission(s): "
                f"{', '.join(missing)}. Please re-authorize via /auth/google/login."
            ),
        )

    return credentials


def _extract_meet_link(event: dict) -> str | None:
    meet_link = event.get("hangoutLink")
    if meet_link:
        return meet_link

    conference = event.get("conferenceData") or {}
    for entry in conference.get("entryPoints") or []:
        if entry.get("entryPointType") == "video":
            return entry.get("uri")
    return None


def _normalize_meet_code(code: str | None) -> str | None:
    if not code:
        return None
    normalized = re.sub(r"[^a-z0-9]", "", code.lower())
    return normalized or None


def _extract_meet_code(meet_link: str | None) -> str | None:
    if not meet_link:
        return None
    parsed = urlparse(meet_link)
    if not parsed.hostname or "meet.google.com" not in parsed.hostname.lower():
        return None
    code = parsed.path.strip("/").split("/")[0].lower()
    return code or None


def _extract_event_meet_codes(event: dict) -> set[str]:
    codes: set[str] = set()

    conference = event.get("conferenceData") or {}
    conf_id = _normalize_meet_code(conference.get("conferenceId"))
    if conf_id:
        codes.add(conf_id)

    for entry in conference.get("entryPoints") or []:
        code = _normalize_meet_code(_extract_meet_code(entry.get("uri")))
        if code:
            codes.add(code)

    hangout_code = _normalize_meet_code(_extract_meet_code(event.get("hangoutLink")))
    if hangout_code:
        codes.add(hangout_code)

    for field in ("location", "description"):
        text = event.get(field) or ""
        for match in _MEET_URL_CODE_RE.findall(text):
            code = _normalize_meet_code(match)
            if code:
                codes.add(code)

    return codes


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


def _format_ist(value: str | None) -> str | None:
    dt = _parse_timestamp(value)
    if not dt:
        return None
    ist_dt = dt.astimezone(IST_TZ)
    hour_12 = ist_dt.hour % 12 or 12
    am_pm = "AM" if ist_dt.hour < 12 else "PM"
    return (
        f"{ist_dt.day} {ist_dt.strftime('%b %Y')}, "
        f"{hour_12}:{ist_dt.minute:02d}:{ist_dt.second:02d} {am_pm} IST"
    )


def _format_duration(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    if seconds == 0:
        return "0 seconds"
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts = []
    if hours:
        parts.append(f"{hours} {'hour' if hours == 1 else 'hours'}")
    if minutes:
        parts.append(f"{minutes} {'minute' if minutes == 1 else 'minutes'}")
    if secs:
        parts.append(f"{secs} {'second' if secs == 1 else 'seconds'}")
    return " ".join(parts)


def _duration_seconds(start: str | None, end: str | None) -> int | None:
    start_dt = _parse_timestamp(start)
    end_dt = _parse_timestamp(end)
    if not start_dt or not end_dt or end_dt < start_dt:
        return None
    return round((end_dt - start_dt).total_seconds())


def _meeting_date_ist(actual_start: str | None, scheduled_start: dict | None = None) -> str | None:
    start_dt = _parse_timestamp(actual_start)
    if start_dt:
        return start_dt.astimezone(IST_TZ).date().isoformat()
    if scheduled_start:
        dt = _parse_timestamp(scheduled_start.get("dateTime"))
        if dt:
            return dt.astimezone(IST_TZ).date().isoformat()
        return scheduled_start.get("date") or None
    return None


def _format_scheduled_timing(event: dict | None) -> dict:
    if not event:
        return {}
    timing: dict = {}
    start = event.get("start") or {}
    end = event.get("end") or {}

    if start.get("dateTime"):
        timing["scheduled_start_time"] = start["dateTime"]
        timing["scheduled_start_time_formatted"] = _format_ist(start["dateTime"])
    elif start.get("date"):
        timing["scheduled_start_date"] = start["date"]

    if end.get("dateTime"):
        timing["scheduled_end_time"] = end["dateTime"]
        timing["scheduled_end_time_formatted"] = _format_ist(end["dateTime"])
    elif end.get("date"):
        timing["scheduled_end_date"] = end["date"]

    return timing


def _event_title(event: dict | None) -> str:
    if not event:
        return UNAVAILABLE_TITLE
    summary = (event.get("summary") or "").strip()
    return summary or UNAVAILABLE_TITLE


def _fetch_calendar_events_raw(
    credentials: Credentials,
    time_min: datetime | None = None,
    time_max: datetime | None = None,
    max_results: int = 50,
    query: str | None = None,
) -> list[dict]:
    service = build(
        "calendar",
        "v3",
        credentials=credentials,
        cache_discovery=False,
    )

    params: dict = {
        "calendarId": "primary",
        "maxResults": max_results,
        "singleEvents": True,
        "orderBy": "startTime",
    }
    if time_min is not None:
        params["timeMin"] = time_min.isoformat()
    if time_max is not None:
        params["timeMax"] = time_max.isoformat()
    if query:
        params["q"] = query

    events_result = service.events().list(**params).execute()

    return events_result.get("items", [])


def _meet_get(
    session: AuthorizedSession,
    path: str,
    params: dict | None = None,
) -> dict:
    try:
        response = session.get(f"{MEET_API_BASE}{path}", params=params, timeout=15)
    except RefreshError as exc:
        raise HTTPException(
            status_code=401,
            detail="Google authentication expired or was revoked. Please login again via /auth/google/login.",
        ) from exc
    except requests.RequestException as exc:
        logger.warning("Google Meet API request failed for %s.", path)
        raise HTTPException(
            status_code=502,
            detail="Failed to connect to the Google Meet API.",
        ) from exc

    if response.status_code == 200:
        try:
            return response.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=502,
                detail="Google Meet API returned an invalid JSON response.",
            ) from exc

    google_message = None
    try:
        google_message = response.json().get("error", {}).get("message")
    except ValueError:
        pass

    logger.warning("Google Meet API returned HTTP %s for %s.", response.status_code, path)

    if response.status_code == 401:
        raise HTTPException(
            status_code=401,
            detail="Google Meet rejected the credentials. Please login again via /auth/google/login.",
        )
    if response.status_code == 403:
        detail = (
            "Google Meet API access denied. Verify that the Google Meet REST API is enabled "
            "and re-authorize via /auth/google/login."
        )
        if google_message:
            detail += f" ({google_message})"
        raise HTTPException(status_code=403, detail=detail)
    if response.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail=google_message or "Requested Google Meet resource was not found.",
        )

    raise HTTPException(
        status_code=502,
        detail=google_message or f"Google Meet API request failed (HTTP {response.status_code}).",
    )


def _list_all_pages(
    session: AuthorizedSession,
    path: str,
    items_key: str,
    page_size: int = 100,
) -> list[dict]:
    items: list[dict] = []
    page_token: str | None = None

    while True:
        params: dict[str, str | int] = {"pageSize": page_size}
        if page_token:
            params["pageToken"] = page_token
        payload = _meet_get(session, path, params=params)
        items.extend(payload.get(items_key) or [])
        page_token = payload.get("nextPageToken")
        if not page_token:
            break

    return items


def _format_participant(participant: dict) -> dict:
    resource_name = participant.get("name", "")
    participant_id = resource_name.rsplit("/", 1)[-1] if resource_name else None

    if "signedinUser" in participant:
        user = participant.get("signedinUser") or {}
        user_type = "signedin"
        display_name = user.get("displayName")
        identifier = user.get("user")
    elif "anonymousUser" in participant:
        user = participant.get("anonymousUser") or {}
        user_type = "anonymous"
        display_name = user.get("displayName")
        identifier = None
    elif "phoneUser" in participant:
        user = participant.get("phoneUser") or {}
        user_type = "phone"
        display_name = user.get("displayName")
        identifier = None
    else:
        user_type = "unknown"
        display_name = None
        identifier = None

    first_join = participant.get("earliestStartTime")
    last_leave = participant.get("latestEndTime")

    return {
        "participant_id": participant_id,
        "name": display_name,
        "resource_name": resource_name or None,
        "user_type": user_type,
        "identifier": identifier,
        "first_join_time": first_join,
        "first_join_time_formatted": _format_ist(first_join),
        "last_leave_time": last_leave,
        "last_leave_time_formatted": _format_ist(last_leave),
    }


def _get_space_metadata(
    session: AuthorizedSession,
    space_name: str | None,
    cache: dict[str, tuple[str | None, str | None]] | None = None,
) -> tuple[str | None, str | None]:
    if not space_name:
        return None, None
    if cache is not None and space_name in cache:
        return cache[space_name]

    meeting_code = None
    meeting_uri = None
    try:
        space = _meet_get(session, f"/{space_name.lstrip('/')}")
        meeting_code = space.get("meetingCode")
        meeting_uri = space.get("meetingUri")
    except HTTPException as exc:
        if exc.status_code == 401:
            raise
        logger.warning("Could not fetch space metadata for %s (HTTP %s).", space_name, exc.status_code)

    result = (meeting_code, meeting_uri)
    if cache is not None:
        cache[space_name] = result
    return result


def _match_calendar_event(
    events: list[dict],
    meeting_code: str | None,
    actual_start: str | None = None,
) -> dict | None:
    target_code = _normalize_meet_code(meeting_code)
    if not target_code:
        return None

    matches = [event for event in events if target_code in _extract_event_meet_codes(event)]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]

    # For recurring meetings sharing one Meet code, pick the occurrence closest to actual_start.
    start_dt = _parse_timestamp(actual_start)
    if not start_dt:
        return matches[0]

    def _distance(event: dict) -> float:
        ev_start = event.get("start") or {}
        ev_dt = _parse_timestamp(ev_start.get("dateTime") or ev_start.get("date"))
        return abs((ev_dt - start_dt).total_seconds()) if ev_dt else float("inf")

    return min(matches, key=_distance)


def _find_calendar_event_for_conference(
    credentials: Credentials,
    meeting_code: str | None,
    actual_start: str | None,
    actual_end: str | None,
    cached_events: list[dict] | None = None,
) -> dict | None:
    if not meeting_code or not credentials.has_scopes([CALENDAR_SCOPE]):
        return None

    if cached_events is not None:
        matched = _match_calendar_event(cached_events, meeting_code, actual_start)
        if matched:
            return matched

    start_dt = _parse_timestamp(actual_start)
    end_dt = _parse_timestamp(actual_end)
    if start_dt:
        time_min = start_dt - timedelta(days=7)
        time_max = (end_dt or start_dt) + timedelta(days=7)
    else:
        now = datetime.now(timezone.utc)
        time_min = now - timedelta(days=30)
        time_max = now + timedelta(days=7)

    try:
        if cached_events is None:
            events = _fetch_calendar_events_raw(
                credentials,
                time_min=time_min,
                time_max=time_max,
                max_results=250,
            )
            matched = _match_calendar_event(events, meeting_code, actual_start)
            if matched:
                return matched

        # Fallback: search by meeting code across the calendar (handles reused or rescheduled links).
        searched_events = _fetch_calendar_events_raw(
            credentials,
            max_results=50,
            query=meeting_code,
        )
        return _match_calendar_event(searched_events, meeting_code, actual_start)
    except RefreshError as exc:
        raise HTTPException(
            status_code=401,
            detail="Google authentication expired or was revoked. Please login again via /auth/google/login.",
        ) from exc
    except HttpError as exc:
        if exc.resp is not None and exc.resp.status == 401:
            raise HTTPException(
                status_code=401,
                detail="Google Calendar rejected the credentials. Please login again via /auth/google/login.",
            ) from exc
        logger.warning("Calendar lookup skipped during Meet matching (HTTP %s).", exc.resp.status if exc.resp else "?")
        return None


# 5. Fetch calendar events
@app.get("/calendar/events")
def get_calendar_events(user: dict = Depends(get_current_user)):
    credentials = get_credentials(required_scopes=[CALENDAR_SCOPE], google_email=user["google_email"])

    try:
        now = datetime.now(timezone.utc)
        events = _fetch_calendar_events_raw(
            credentials,
            time_min=now - timedelta(days=7),
            time_max=now + timedelta(days=30),
        )
    except RefreshError as exc:
        raise HTTPException(
            status_code=401,
            detail="Google authentication expired or was revoked. Please login again via /auth/google/login.",
        ) from exc
    except HttpError as exc:
        status_code = exc.resp.status if exc.resp is not None else 502
        logger.warning("Google Calendar API returned HTTP %s.", status_code)
        if status_code == 401:
            raise HTTPException(
                status_code=401,
                detail="Google Calendar rejected the credentials. Please login again via /auth/google/login.",
            ) from exc
        if status_code == 403:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Google Calendar API access denied. Verify that the Google Calendar API is enabled "
                    "in Google Cloud Console and the account has granted calendar access."
                ),
            ) from exc
        raise HTTPException(
            status_code=502,
            detail=f"Failed to fetch events from Google Calendar API (HTTP {status_code}).",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error while fetching Google Calendar events.")
        raise HTTPException(
            status_code=500,
            detail="Unexpected error while fetching Google Calendar events.",
        ) from exc

    meetings = []

    for event in events:
        meet_link = _extract_meet_link(event)
        attendees = event.get("attendees") or []

        meetings.append({
            "meeting_id": event.get("id"),
            "title": event.get("summary", "Untitled"),
            "start": event.get("start"),
            "end": event.get("end"),
            "organizer": event.get("organizer", {}),
            "attendees": [
                {
                    "name": person.get("displayName"),
                    "email": person.get("email"),
                    "status": person.get("responseStatus"),
                }
                for person in attendees
            ],
            "meeting_link": meet_link,
            "is_google_meet": bool(meet_link and "meet.google.com" in meet_link),
        })

    return {
        "total_meetings": len(meetings),
        "meetings": meetings,
    }


# 6. List completed Google Meet conference records
@app.get("/meet/conferences")
def list_meet_conferences(
    page_size: int = Query(default=25, ge=1, le=100),
    page_token: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
):
    credentials = get_credentials(required_scopes=[MEET_SCOPE], google_email=user["google_email"])
    session = AuthorizedSession(credentials)

    params: dict[str, str | int] = {"pageSize": page_size}
    if page_token:
        params["pageToken"] = page_token

    payload = _meet_get(session, "/conferenceRecords", params=params)
    records = payload.get("conferenceRecords") or []

    # Meet API v2 does not support `end_time IS NOT NULL` in filter syntax; filter completed records here.
    completed_records = [record for record in records if record.get("endTime")]

    calendar_events: list[dict] = []
    if completed_records and credentials.has_scopes([CALENDAR_SCOPE]):
        parsed_starts = [_parse_timestamp(r.get("startTime")) for r in completed_records]
        valid_starts = [dt for dt in parsed_starts if dt is not None]
        if valid_starts:
            time_min = min(valid_starts) - timedelta(days=7)
            time_max = max(valid_starts) + timedelta(days=7)
            try:
                calendar_events = _fetch_calendar_events_raw(
                    credentials,
                    time_min=time_min,
                    time_max=time_max,
                    max_results=250,
                )
            except RefreshError as exc:
                raise HTTPException(
                    status_code=401,
                    detail="Google authentication expired or was revoked. Please login again via /auth/google/login.",
                ) from exc
            except HttpError as exc:
                if exc.resp is not None and exc.resp.status == 401:
                    raise HTTPException(
                        status_code=401,
                        detail="Google Calendar rejected the credentials. Please login again via /auth/google/login.",
                    ) from exc
                logger.warning("Calendar lookup skipped while listing Meet conferences.")

    space_cache: dict[str, tuple[str | None, str | None]] = {}
    conferences = []
    for record in completed_records:
        name = record.get("name", "")
        space_name = record.get("space")
        actual_start = record.get("startTime")
        actual_end = record.get("endTime")
        duration_sec = _duration_seconds(actual_start, actual_end)

        meeting_code, meeting_uri = _get_space_metadata(session, space_name, cache=space_cache)
        matched_event = _find_calendar_event_for_conference(
            credentials,
            meeting_code,
            actual_start,
            actual_end,
            cached_events=calendar_events,
        )

        conferences.append({
            "conference_record_id": name.rsplit("/", 1)[-1] if name else None,
            "name": name or None,
            "space": space_name,
            "meeting_code": meeting_code,
            "meeting_uri": meeting_uri,
            "meeting_title": _event_title(matched_event),
            "calendar_matched": matched_event is not None,
            "date": _meeting_date_ist(actual_start, matched_event.get("start") if matched_event else None),
            "timezone": IST_TIMEZONE_NAME,
            "actual_start_time": actual_start,
            "actual_start_time_formatted": _format_ist(actual_start),
            "actual_end_time": actual_end,
            "actual_end_time_formatted": _format_ist(actual_end),
            "duration_seconds": duration_sec,
            "duration_formatted": _format_duration(duration_sec),
        })

    return {
        "total_conferences": len(conferences),
        "conferences": conferences,
        "next_page_token": payload.get("nextPageToken"),
    }


# 7. List actual participants for a conference record
@app.get("/meet/conferences/{conference_record_id}/participants")
def list_meet_participants(
    conference_record_id: str,
    page_size: int = Query(default=100, ge=1, le=250),
    page_token: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
):
    authorize_meeting_access(get_db(), user, conference_record_id.strip())
    credentials = get_credentials(required_scopes=[MEET_SCOPE], google_email=user["google_email"])
    session = AuthorizedSession(credentials)

    safe_record_id = quote(conference_record_id.strip(), safe="")
    params: dict[str, str | int] = {"pageSize": page_size}
    if page_token:
        params["pageToken"] = page_token

    payload = _meet_get(
        session,
        f"/conferenceRecords/{safe_record_id}/participants",
        params=params,
    )
    participants = [_format_participant(p) for p in payload.get("participants") or []]

    return {
        "conference_record_id": conference_record_id.strip(),
        "timezone": IST_TIMEZONE_NAME,
        "total_participants": len(participants),
        "participants": participants,
        "next_page_token": payload.get("nextPageToken"),
    }


# 7b. List individual sessions for a specific participant
@app.get("/meet/conferences/{conference_record_id}/participants/{participant_id}/sessions")
def list_meet_participant_sessions(
    conference_record_id: str,
    participant_id: str,
    page_size: int = Query(default=100, ge=1, le=250),
    page_token: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
):
    authorize_meeting_access(get_db(), user, conference_record_id.strip())
    credentials = get_credentials(required_scopes=[MEET_SCOPE], google_email=user["google_email"])
    session = AuthorizedSession(credentials)

    safe_record_id = quote(conference_record_id.strip(), safe="")
    safe_participant_id = quote(participant_id.strip(), safe="")
    params: dict[str, str | int] = {"pageSize": page_size}
    if page_token:
        params["pageToken"] = page_token

    payload = _meet_get(
        session,
        f"/conferenceRecords/{safe_record_id}/participants/{safe_participant_id}/participantSessions",
        params=params,
    )
    sessions_out = []
    for raw_session in payload.get("participantSessions") or []:
        join_time = raw_session.get("startTime")
        leave_time = raw_session.get("endTime")
        duration = _duration_seconds(join_time, leave_time)
        session_name = raw_session.get("name", "")
        sessions_out.append({
            "session_id": session_name.rsplit("/", 1)[-1] if session_name else None,
            "join_time": join_time,
            "join_time_formatted": _format_ist(join_time),
            "leave_time": leave_time,
            "leave_time_formatted": _format_ist(leave_time),
            "duration_seconds": duration,
            "duration_formatted": _format_duration(duration),
        })

    from meet_sync_service import compute_session_interval_union_seconds
    total_seconds, _ = compute_session_interval_union_seconds(sessions_out)
    return {
        "conference_record_id": conference_record_id.strip(),
        "participant_id": participant_id.strip(),
        "timezone": IST_TIMEZONE_NAME,
        "total_sessions": len(sessions_out),
        "total_attendance_duration": {
            "duration_seconds": total_seconds,
            "duration_formatted": _format_duration(total_seconds),
        },
        "sessions": sessions_out,
        "next_page_token": payload.get("nextPageToken"),
    }


# 8. Generate combined Calendar + Meet conference report
@app.get("/meet/conferences/{conference_record_id}/report")
def get_meet_conference_report(
    conference_record_id: str,
    user: dict = Depends(get_current_user),
):
    authorize_meeting_access(get_db(), user, conference_record_id.strip())
    credentials = get_credentials(required_scopes=[MEET_SCOPE], google_email=user["google_email"])
    session = AuthorizedSession(credentials)

    record_id = conference_record_id.strip()
    safe_record_id = quote(record_id, safe="")

    record = _meet_get(session, f"/conferenceRecords/{safe_record_id}")
    actual_start = record.get("startTime")
    actual_end = record.get("endTime")
    space_name = record.get("space")
    actual_duration_sec = _duration_seconds(actual_start, actual_end)

    meeting_code, meeting_uri = _get_space_metadata(session, space_name)
    matched_event = _find_calendar_event_for_conference(
        credentials,
        meeting_code,
        actual_start,
        actual_end,
    )

    raw_participants = _list_all_pages(
        session,
        f"/conferenceRecords/{safe_record_id}/participants",
        items_key="participants",
        page_size=250,
    )

    actual_participants = []
    for raw_participant in raw_participants:
        participant = _format_participant(raw_participant)
        participant_id = participant["participant_id"]

        sessions_out = []
        total_seconds: int | None = None
        if participant_id:
            safe_participant_id = quote(participant_id, safe="")
            raw_sessions = _list_all_pages(
                session,
                f"/conferenceRecords/{safe_record_id}/participants/{safe_participant_id}/participantSessions",
                items_key="participantSessions",
                page_size=250,
            )
            for raw_session in raw_sessions:
                join_time = raw_session.get("startTime")
                leave_time = raw_session.get("endTime")
                duration = _duration_seconds(join_time, leave_time)
                session_name = raw_session.get("name", "")
                sessions_out.append({
                    "session_id": session_name.rsplit("/", 1)[-1] if session_name else None,
                    "join_time": join_time,
                    "join_time_formatted": _format_ist(join_time),
                    "leave_time": leave_time,
                    "leave_time_formatted": _format_ist(leave_time),
                    "duration_seconds": duration,
                    "duration_formatted": _format_duration(duration),
                })
            from meet_sync_service import compute_session_interval_union_seconds
            total_seconds, _ = compute_session_interval_union_seconds(
                sessions_out,
                conference_end_time=actual_end,
            )

        actual_participants.append({
            **participant,
            "total_attendance_duration": {
                "duration_seconds": total_seconds,
                "duration_formatted": _format_duration(total_seconds),
            },
            "total_sessions": len(sessions_out),
            "sessions": sessions_out,
        })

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
            "title": _event_title(matched_event),
            "date": _meeting_date_ist(actual_start, scheduled_start),
            "timezone": IST_TIMEZONE_NAME,
            "organizer": matched_event.get("organizer", {}) if matched_event else {},
            "scheduled_timing": _format_scheduled_timing(matched_event),
            "actual_timing": {
                "actual_start_time": actual_start,
                "actual_start_time_formatted": _format_ist(actual_start),
                "actual_end_time": actual_end,
                "actual_end_time_formatted": _format_ist(actual_end),
            },
            "duration": {
                "duration_seconds": actual_duration_sec,
                "duration_formatted": _format_duration(actual_duration_sec),
            },
        },
        "invited_attendees": invited_attendees,
        "participants_summary": {
            "total_participants": len(actual_participants),
        },
        "participants": actual_participants,
    }


from routes_enterprise import router as enterprise_router  # noqa: E402
from routes_participant_analytics import router as participant_analytics_router  # noqa: E402
from routes_team_onboarding import router as team_onboarding_router  # noqa: E402
from routes_transcription import router as transcription_router  # noqa: E402

app.include_router(team_onboarding_router)
app.include_router(transcription_router)
app.include_router(participant_analytics_router)
app.include_router(enterprise_router)
