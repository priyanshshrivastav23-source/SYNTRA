# Syntra – Meeting Intelligence Platform

Enterprise **Meeting Intelligence Platform** combining:
- **FastAPI Backend** with Google OAuth 2.0 (PKCE + CSRF state), Google Calendar API v3, Google Meet REST API v2, Workspace Events v1 / Pub/Sub pull ingest, and unified server-side RBAC.
- **MongoDB** for organizational metadata, RBAC, transcription sessions/segments, speaker identities, participant activity/device analytics, and ingest job tracking.
- **Live Multilingual Transcription & AI Intelligence** via Gemini Live (`gemini-3.5-transcribe-live` with 9-minute session rotation & 3s overlap deduplication), dual-channel `AudioWorklet` (`mic` vs `tab`), `WeSpeaker` ResNet34 (`sherpa-onnx`) diarization, Vexa-adapted `GmeetChannelBinder` energy↔glow attribution, and grounded Gemini summaries & action items with segment citation validation.
- **Optional Bot & Extension Telemetry** supporting **Recall.ai** (Svix-verified webhooks + separate-stream/speaker-timeline diarization + artifact sync), **Meeting BaaS v2.9.5** webhooks, self-hosted **Vexa** (Apache-2.0), and a **Chrome Extension** (`chrome-extension/`) for local mic/camera controls, active-speaker glow, and experimental video-tile aspect-ratio sampling.
- **Next.js 15 Frontend** with an animated landing page, Google OAuth onboarding & invitation flows, role-specific dashboards (**Admin**, **Manager**, **Employee**), live floating transcription UI, and structured meeting reports.

## Screenshots

### Landing & Interactive Experience
| Hero & Live Schedule | Interactive Multilingual Transcript & AI Preview |
|---|---|
| ![Syntra Hero](docs/screenshots/landing-hero.jpg) | ![Syntra Interactive Pipeline](docs/screenshots/landing-interactive.jpg) |

### Platform Capabilities & Role Workspaces
| Full-Stack Meeting Intelligence | Role-Based Workspaces (Admin / Manager / Employee) |
|---|---|
| ![Syntra Features](docs/screenshots/landing-features.jpg) | ![Syntra Roles](docs/screenshots/landing-roles.jpg) |

### Authentication & Employee Dashboard *(sensitive details redacted)*
| Google OAuth Sign In | Employee Overview (Calendar & Meet Sync) |
|---|---|
| ![Syntra Sign In](docs/screenshots/auth-signin.jpg) | ![Employee Overview](docs/screenshots/dashboard-overview.png) |

| Attendance & Completed Meeting Reports |
|---|
| ![Employee Attendance](docs/screenshots/dashboard-attendance.png) |

## Project Structure

```text
syntra-poc/
├── main.py                           # FastAPI app, OAuth 2.0 + PKCE, Calendar v3, Meet REST v2
├── db.py                             # MongoDB connection manager & indexes
├── rbac.py                           # Unified RBAC policy, roles, per-user Google token store
├── routes_enterprise.py              # Auth profile, org, team, RBAC dashboards & parallelized report APIs
├── routes_transcription.py           # Live transcription REST + WebSocket, summaries, action items, speaker rename
├── routes_participant_analytics.py   # Activity events, Recall/Meeting BaaS webhooks, bot control, Admin health & retention
├── meet_sync_service.py              # Time-windowed conferenceRecord resolution, interval-union attendance, <30d native transcript copy
├── workspace_events_service.py       # Google Workspace Events v1 subscriptions & Pub/Sub pull reconciliation
├── transcription_service.py          # Gemini Live rotation/dedup + optional <30m consented batch pass
├── speaker_service.py                # WeSpeaker ResNet34 (sherpa-onnx) online speaker diarizer
├── speaker_identity_service.py       # Vexa-adapted GmeetChannelBinder & active-speaker timeline mapping
├── participant_activity_service.py   # Canonical meeting ID resolution & deduplicated UTC event store
├── participant_device_service.py     # Confidence-scored device classifier & experimental video-tile aspect-ratio estimator
├── participant_analytics_service.py  # Attendance, mic/cam/screenshare durations, speaking stats & coverage %
├── meeting_bot_service.py            # MeetingBotProvider boundary (Recall.ai & self-hosted Vexa)
├── recall_integration_service.py     # Svix HMAC-SHA256 verification, Recall transcript/event ingestion & artifact sync
├── meeting_summary_service.py        # Map-reduce Gemini meeting summary with citation validation
├── action_item_service.py            # Gemini action item extraction with segment citation verification
├── reliability.py                    # Structured JSON logging, 429/5xx exponential backoff, citation validators
├── chrome-extension/                 # Unpacked MV3 extension (inpage.js MAIN-world + content.js)
├── docs/                             # AUDIT.md & DECISIONS.md
├── eval/                             # WER & speaker attribution benchmark harness
├── tests/                            # Automated unittest/CI test suite
└── frontend/                         # Next.js 15 + React 19 + TypeScript + Tailwind + GSAP + Motion
```

## Security & Privacy Model

- **Authentication vs. Authorization:** Google OAuth verifies identity (`openid`, `email`, `profile`) and read-only Calendar/Meet scopes. Roles (`admin`, `manager`, `employee`) are enforced independently in MongoDB via `rbac.authorize_meeting_access()`.
- **Strict Role Isolation:**
  - **Admin:** Organization-wide visibility, team/user management, ingest reconciliation, `/admin/health`, and meeting data deletion.
  - **Manager:** Assigned teams and team members' meetings only.
  - **Employee:** Only meetings they personally attended, initiated, or owned (non-attendee teammates are blocked with HTTP `403`).
- **No Fabricated Data:** Uncaptured remote mic/camera states remain `Not Available`, unverified remote devices remain `Unknown` (experimental visual aspect-ratio guesses are labeled `(Estimated)` separately), and no mock data is returned.
- **Secret Protection:** `.env`, `credentials.json`, `token.json`, `tokens/`, `models/`, and audio files are excluded via `.gitignore`.

## Setup & Running Locally

### 1. Google Cloud Console

Enable **Google Calendar API** and **Google Meet REST API** in your Google Cloud project, and download your OAuth 2.0 **Web application** credentials to `d:\SYNTRA\syntra-poc\credentials.json` with redirect URI:
```text
http://localhost:8000/auth/google/callback
```

### 2. Backend Environment & Dependencies

```powershell
cd d:\SYNTRA\syntra-poc
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure `.env` (see `.env.example`):
```env
SESSION_SECRET=<strong-random-secret>
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback
FRONTEND_URL=http://localhost:3000
MONGODB_URI=<your-mongodb-local-or-atlas-uri>
MONGODB_DB_NAME=syntra
GEMINI_API_KEY=<your-gemini-api-key>

# Optional: Recall.ai / Meeting BaaS / Self-hosted Vexa
# MEETING_BOT_PROVIDER=recall
# RECALL_API_KEY=
# RECALL_REGION=us-west-2
# RECALL_WEBHOOK_URL=https://<public-host>/webhooks/recall
# RECALL_WEBHOOK_SECRET=whsec_...
# MEETING_BAAS_WEBHOOK_SECRET=
```

### 3. Bootstrap Organization & First Admin (One-Time)

```powershell
.\venv\Scripts\python.exe bootstrap_admin.py --org "Your Company" --email "admin@company.com" --name "Admin Name"
```

### 4. Start Backend & Frontend

```powershell
# Terminal 1 — FastAPI Backend
uvicorn main:app --reload --port 8000

# Terminal 2 — Next.js Frontend
cd d:\SYNTRA\syntra-poc\frontend
npm install
npm run dev
```

- Frontend: `http://localhost:3000`
- Swagger UI: `http://localhost:8000/docs`
- Chrome Extension: Load `d:\SYNTRA\syntra-poc\chrome-extension` as an unpacked extension in `chrome://extensions`.

## Verification

```powershell
# Backend CI & intelligence test suite (mocked DB/APIs)
cd d:\SYNTRA\syntra-poc
.\venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend typecheck & production build
cd d:\SYNTRA\syntra-poc\frontend
npx tsc --noEmit
npm run build
```

## Key API Routes

- **Core & OAuth:** `GET /`, `GET /auth/google/login`, `GET /auth/google/callback`, `GET /auth/me`, `POST /auth/logout`
- **Google Integrations (Authenticated):** `GET /calendar/events`, `GET /meet/conferences`, `GET /meet/conferences/{id}/participants`, `GET /meet/conferences/{id}/participants/{pid}/sessions`, `GET /meet/conferences/{id}/report`
- **Dashboards & Enterprise RBAC:** `GET /dashboard/admin`, `GET /dashboard/manager`, `GET /dashboard/employee`, `GET /meetings/{id}/report`, `/organizations/*`, `/users/*`, `/teams/*`
- **Transcription & AI Intelligence:** `POST /meetings/{id}/transcription/start`, `POST /meetings/{id}/transcription/stop`, `WS /ws/meetings/{id}/transcription`, `GET /meetings/{id}/transcript`, `PATCH /meetings/{id}/speakers/{speaker_id}`, `POST /meetings/{id}/speakers/auto-map`, `GET /meetings/{id}/summary`, `GET/PATCH /meetings/{id}/action-items`
- **Analytics, Webhooks & Admin Ops:** `POST /meetings/{id}/analytics/events`, `POST /meetings/{id}/analytics/video-device-observation`, `GET /meetings/{id}/analytics/participants`, `POST /webhooks/recall`, `POST /webhooks/meeting-baas`, `GET /admin/health`, `POST /admin/ingest/reconcile`, `DELETE /admin/meetings/{id}/data`
