# Syntra – Meeting Intelligence Platform

Enterprise **Meeting Intelligence Platform** combining:
- **FastAPI Backend** with Google OAuth 2.0 (PKCE + CSRF state), Google Calendar API v3, Google Meet REST API v2, and backend-enforced RBAC.
- **MongoDB** for organizational metadata only (organizations, users, roles, teams, manager/employee assignments, and explicit meeting-to-team mappings). Meeting events and attendance stay live in Google APIs.
- **Next.js Frontend** with an animated landing page, Google OAuth login & onboarding flow, three distinct role-specific dashboards (**Admin**, **Manager**, **Employee**), and session-level meeting detail reports.

## Project Structure

```text
syntra-poc/
├── main.py                # FastAPI app, OAuth 2.0 + PKCE, Calendar v3, Meet REST v2
├── db.py                  # MongoDB connection manager & indexes
├── rbac.py                # Roles, permissions, isolated per-user Google token store & guards
├── routes_enterprise.py   # Auth profile, org, user, team, RBAC dashboards & report APIs
├── bootstrap_admin.py     # Secure one-time CLI bootstrap for org + initial Admin
├── requirements.txt       # Python backend dependencies
├── .env.example           # Example backend environment variables
├── .gitignore             # Excludes secrets, tokens, venv, and build artifacts
├── credentials.json       # Google OAuth Web Client config (git-ignored)
├── .env                   # Local backend secrets (git-ignored)
├── token.json             # Legacy local OAuth token (git-ignored)
├── tokens/                # Per-user isolated Google OAuth tokens (git-ignored)
└── frontend/              # Next.js 15 + React 19 + TypeScript + Tailwind + GSAP + Motion
    └── src/app/
        ├── page.tsx                 # Animated landing page
        ├── login/page.tsx           # Google OAuth login page
        ├── auth/callback/page.tsx   # OAuth callback & role-aware redirect
        ├── onboarding/page.tsx      # Pending role assignment / DB status page
        ├── dashboard/admin/         # Admin organization-wide workspace
        ├── dashboard/manager/       # Manager assigned-team workspace
        ├── dashboard/employee/      # Employee personal & team workspace
        └── meetings/[id]/           # Detailed meeting & session attendance report
```

## Security Model

- **Authentication vs. Authorization:** Google OAuth verifies identity (`openid`, `email`, `profile`) and read-only API access (`calendar.readonly`, `meetings.space.readonly`). Roles (`admin`, `manager`, `employee`) are managed independently in MongoDB.
- **No self-assigned roles or auto-Admin:** New Google users land on `/onboarding` (`pending_role_assignment`) until an Admin invites/assigns them.
- **Backend-enforced RBAC:** All `/users`, `/organizations`, `/teams`, `/dashboard/*`, and `/meetings/*` endpoints enforce session identity, role permissions, organization isolation, and team access on the backend.
- **Per-user Google tokens:** Tokens are stored separately under `tokens/` (git-ignored) and never exposed to the browser. An Admin only sees meetings from managers who have connected their own Google accounts.
- **No dummy data:** Empty schedules, unconnected Google accounts, and unmatched conferences always display honest empty/status states.

## Setup & Running Locally

### 1. Google Cloud Console

Enable both APIs in your Google Cloud project:
- **Google Calendar API**
- **Google Meet REST API**

Download your OAuth 2.0 **Web application** credentials to `d:\SYNTRA\syntra-poc\credentials.json` with redirect URI:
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
```

### 3. Bootstrap Organization & First Admin (One-Time)

```powershell
.\venv\Scripts\python.exe bootstrap_admin.py --org "Your Company" --email "admin@company.com" --name "Admin Name"
```

### 4. Start the FastAPI Backend

```powershell
uvicorn main:app --reload --port 8000
```

Swagger UI: `http://localhost:8000/docs`

### 5. Start the Next.js Frontend

```powershell
cd d:\SYNTRA\syntra-poc\frontend
npm install
npm run dev
```

Open `http://localhost:3000`.
*(Optionally copy `frontend/.env.example` to `frontend/.env.local` if your backend runs on a different URL.)*

## Key API Routes

- **Core & OAuth:** `GET /`, `GET /auth/google/login`, `GET /auth/google/callback`, `GET /auth/me`, `POST /auth/logout`
- **Google Integrations:** `GET /calendar/events`, `GET /meet/conferences`, `GET /meet/conferences/{id}/participants`, `GET /meet/conferences/{id}/participants/{pid}/sessions`, `GET /meet/conferences/{id}/report`
- **Organization & RBAC:** `GET /organizations/me`, `POST /organizations`, `GET /users`, `GET /users/me`, `GET /users/me/permissions`, `GET /users/{id}`, `POST /users/invite`, `PATCH /users/{id}/role`
- **Teams & Assignments:** `GET/POST /teams`, `GET /teams/{id}`, `POST/DELETE /teams/{id}/managers`, `POST/DELETE /teams/{id}/employees`, `POST/DELETE /teams/{id}/meetings`
- **Dashboards & Reports:** `GET /dashboard/admin`, `GET /dashboard/manager`, `GET /dashboard/employee`, `GET /meetings/{id}/report`

> **Production Note:** Legacy single-user `token.json` fallback remains only when `/calendar/events` or `/meet/*` is called without a session cookie for local Swagger compatibility. Remove or disable it in multi-user production deployments.
