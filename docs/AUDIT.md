# Syntra — Phase 0 Security, Accuracy & Completeness Audit

**Date:** 2026-12-30  
**Base Commit:** `a5185f0`  
**Audit Scope:** Full codebase inspection (`D:\SYNTRA\syntra-poc`), `.gitignore` & git history check, existing test runs (`verify_*.py`), TypeScript check, and Next.js production build.

---

## 1. Security, Secrets & Git Status

- **`.gitignore` ([.gitignore](file:///D:/SYNTRA/syntra-poc/.gitignore#L1-L14)):**
  - Covered: `venv/`, `.env`, `credentials.json`, `token.json`, `tokens/`, `models/`, `frontend/.env.local`, `frontend/node_modules/`, `frontend/.next/`.
  - **Gap:** Does not yet ignore raw audio extensions (`*.pcm`, `*.wav`, `*.mp3`, `*.webm`, `*.ogg`, `*.m4a`) or standalone `*.onnx` files outside `models/`.
- **Git History Secret Scan:**
  - Scanned all commits for `.env`, `credentials.json`, `token.json`, `tokens/`, `GOCSPX-`, `AQ.Ab8RN`, and `mongodb+srv://`.
  - Result: **No leaked secrets found** in git history (`mongodb+srv://` matched only format validation in `db.py`).
- **Uncommitted Work Since `a5185f0`:**
  - `19` modified tracked files (`3,203` insertions, `616` deletions) and `25` untracked files/directories (`action_item_service.py`, `chrome-extension/`, `docs/`, `gmail_service.py`, `meet_sync_service.py`, `meeting_summary_service.py`, `participant_*.py`, `routes_*.py`, `speaker_service.py`, `transcript_repository.py`, `transcription_service.py`, and frontend components).

---

## 2. Baseline Verification Results (Run in Phase 0)

| Check | Mode | Result | Notes |
|---|---|---|---|
| `verify_team_management.py` | Mocked DB (`FakeDB`) | **Passed** | `OPENAPI_OK count=71`, `ALL_BACKEND_TESTS_PASSED` |
| `verify_transcription_rbac.py` | Mocked DB (`FakeDB`) | **Passed** | `TRANSCRIPTION_REPO_AND_RBAC_OK` |
| `verify_participant_analytics.py` | Mocked DB (`FakeDB`) | **Passed** | `ALL_PARTICIPANT_ANALYTICS_TESTS_PASSED` |
| `verify_meet_sync.py` | Mocked Google Meet API (`FakeAuthSession`) | **Passed** | `MEET_SYNC_RETRY_PAGINATION_MULTI_SESSION_OK`, `MEET_SYNC_403_HANDLING_OK` |
| `npx tsc --noEmit` | Static TypeScript | **Passed** | Exit code `0` |
| `npm run build` | Next.js 15 Production Build | **Passed** | Exit code `0` (all 15 routes compiled) |
| Live Google Meet + Chrome + MongoDB Atlas E2E | Live | **Not Verified** | No live 3-person Chrome + Meet run executed in Phase 0 |

---

## 3. Product & Technical Audit Matrix

| Requirement | Status | File & Line Evidence | Gap / Defect |
|---|---|---|---|
| **Admin:** sees every team, manager, and employee meeting in org | **Partial** | `routes_enterprise.py:1070-1071` | `admin_dashboard` only fetches Calendar/Meet data from `role == "manager"` and Admin's own account; employee-only accounts' meetings are excluded unless saved via transcription. |
| **Manager:** sees meetings of assigned teams & members only | **Partial** | `routes_enterprise.py:999-1010` | `_filter_visible` includes `team_id is None` (manager's personal unassigned calendar) and does not aggregate assigned team members' authorized meetings. |
| **Employee:** sees reports only for their own attended meetings | **Broken** | `routes_enterprise.py:943-950`, `transcript_repository.py:278-281` | `employee_dashboard` merges all completed transcription reports for `team_id in accessible_team_ids`, exposing team meetings the employee did not attend. |
| **Shared Server-Side RBAC** across all routes & WebSockets | **Broken** | `main.py:933, 1007, 1099, 1132, 1190`, `routes_enterprise.py:1646-1657` | Legacy PoC routes in `main.py` (`/calendar/events`, `/meet/conferences*`) lack `get_current_user` / RBAC and fall back to `token.json`. `routes_participant_analytics.py` & `routes_transcription.py` duplicate/rely on `_authorize_meeting_access` instead of one unified policy. |
| **Scheduled vs Actual Timing** shown separately | **Done** | `routes_enterprise.py:1741-1755`, `frontend/src/app/meetings/[id]/page.tsx:266-314` | Calendar scheduled timing and Meet `conferenceRecord` actual timing are stored and rendered separately in UTC + IST. |
| **Attendance Calculation** (union of `participantSession` intervals) | **Broken** | `meet_sync_service.py:265-275`, `routes_enterprise.py:1703-1715`, `main.py:1244-1253` | Uses `sum(known_durations)` instead of interval union — joining on two devices simultaneously double-counts attendance time. |
| **Recurring / Reused Meet Code Mapping** by time window | **Partial** | `meet_sync_service.py:143-163`, `routes_enterprise.py:1633-1643` | Picks closest `startTime` without a bounded time-window guard; if `reference_started_at` is absent it picks the latest conference regardless of date. |
| **Event-Driven Ingest** (Workspace Events API + Pub/Sub pull + reconciliation) | **Missing** | `routes_transcription.py:194-212`, `meet_sync_service.py` | Ingest runs only synchronously on `stop` or manual `Retry Participant Data`; no Workspace Events API subscription, Pub/Sub pull worker, or reconciliation polling. |
| **Meet Native Transcript Copy** (< 30-day retention) | **Missing** | — | No ingestion of Google Meet native `transcripts` / `entries` before Google's 30-day deletion window. |
| **Domain-Wide Delegation** proposal for Google Workspace | **Missing** | `rbac.py` | Currently relies solely on per-user OAuth tokens. |
| **Live Transcription 10-Min Limit** (`gemini-3.5-transcribe-live` rotation) | **Broken** | `transcription_service.py:85-169` | Single WebSocket session with no pre-10-minute session rotation, audio overlap, or overlap deduplication for long meetings (e.g., 60-min). |
| **Dual-Channel Audio** (Mic vs Tab separated) | **Broken** | `frontend/src/lib/audioCapture.ts:95-115` | Uses deprecated `ScriptProcessorNode` and mixes mic + tab into one mono channel, forcing diarization on the local user's voice instead of labeling the mic channel directly. |
| **Diarization Accuracy & Evaluation (`eval/`)** | **Partial / Missing** | `speaker_service.py:28-30` | `SIMILARITY_THRESHOLD = 0.45` and amplitude gate (`0.008`) are uncalibrated on a real multi-speaker `eval/` set; no Silero VAD, no Saaras/Nova-3 benchmark, no `gemini-3.5-transcribe` post-meeting pass. |
| **Device & Mic/Camera Analytics** | **Partial** | `participant_device_service.py`, `chrome-extension/content.js` | Correctly marks remote Meet devices `Unknown` and remote mic/camera `Not Captured`, but Chrome extension lacks heartbeat, stale/capture-lost state, and per-meeting coverage %. |
| **AI Summary & Action Items Citations** | **Partial** | `meeting_summary_service.py`, `action_item_service.py` | Action items request `transcript_segment_id` but do not validate/reject invalid citations; summaries do not cite segment IDs. |
| **Reliability, Retries, Health Page & Retention** | **Partial** | `meeting_summary_service.py:13-37` | Gemini model fallback exists, but no unified 429/5xx backoff, no failed-jobs health page, no data retention/deletion jobs, and no Playwright E2E suite. |

---

## 4. Ranked Bugs by Impact on Accuracy

1. **P0 — Single-session 10-min Gemini Live drop (`transcription_service.py:85-169`):** Any meeting > 10 minutes silently fails or stops transcribing without session rotation.
2. **P0 — Mixed mono audio (`audioCapture.ts:95-115`):** Mixing mic and tab audio degrades both transcription and speaker diarization; local user's mic should be a dedicated labeled channel via `AudioWorklet`.
3. **P0 — Double-counted multi-device attendance (`meet_sync_service.py:265-275`, `routes_enterprise.py:1703-1715`):** Summing raw `participantSessions` durations instead of interval union inflates attendance when a user connects from two devices.
4. **P0 — Employee dashboard leaks non-attended team reports & unguarded legacy routes (`routes_enterprise.py:943-950`, `main.py:933-1190`):** Violates least-privilege RBAC.
5. **P1 — Ingest tied to user pressing OFF (`routes_transcription.py:194-212`):** Without Workspace Events + Pub/Sub pull + background reconciliation, meetings without an explicit OFF click miss conference/participant sync.
6. **P1 — Unbounded Meet code matching (`meet_sync_service.py:143-163`):** Reused Meet codes can bind to a wrong `conferenceRecord` if time windows are not enforced.
7. **P2 — Unvalidated AI citations & uncalibrated diarization (`action_item_service.py`, `speaker_service.py`):** Summaries/action items lack strict segment-ID verification; `0.45` threshold and amplitude gate need `eval/` benchmarking.
8. **P2 — `.gitignore` audio coverage & Chrome extension heartbeat (`chrome-extension/content.js`, `.gitignore`):** Missing audio file exclusions and `capture lost` / coverage % telemetry.
