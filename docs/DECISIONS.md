# Syntra — Architecture & API Decisions

## 1. Official Documentation & Limits
- **Google Meet REST API v2** (`conferenceRecords`, `participants`, `participantSessions`, `transcripts`, `entries`):
  - Docs: `https://developers.google.com/meet/api/guides/overview`
  - Transcripts & Entries (`conferenceRecords.transcripts.entries.list`): `https://developers.google.com/meet/api/reference/rest/v2/conferenceRecords.transcripts.entries/list`
  - **Key Constraints:**
    - Meet conference `transcripts` / `entries` are deleted by Google after **30 days** — Syntra must ingest and persist them into MongoDB before expiry.
    - Meet native transcripts do **not** support Hindi; they are used only as an optional supplementary source for supported languages.
    - Meet `participants` (`signedinUser`, `anonymousUser`, `phoneUser`) and `participantSessions` do **not** expose remote hardware/OS or mic/camera mute events.
    - **Meet Media API** is scheduled for shutdown on **January 15, 2027** — explicitly excluded from Syntra.
- **Google Workspace Events API v1 & Cloud Pub/Sub Pull:**
  - Docs: `https://developers.google.com/workspace/events/guides/overview`
  - Meet event types (`//meet.googleapis.com/spaces/{space}`): `google.workspace.meet.conference.v2.ended`, `google.workspace.meet.participant.v2.joined`, `google.workspace.meet.participant.v2.left`, `google.workspace.meet.transcript.v2.fileGenerated`, plus `google.workspace.events.subscription.v1.expirationReminder` (renew via `subscriptions.patch` with `updateMask=ttl`).
  - Pub/Sub topic IAM requires `meet-api-event-push@system.gserviceaccount.com` with Publisher role.

## 2. Phase 1 Accuracy Decisions
1. **Interval Union for Attendance:** Total attendance per participant is computed as the **union** of valid `[startTime, endTime]` `participantSession` intervals so concurrent multi-device sessions never double-count. Active sessions (`endTime == null`) are tracked explicitly (`has_active_session: True`), bounded by `conferenceRecord.endTime` if the conference already ended, or excluded from closed-interval duration sums while the call is still live.
2. **Time-Windowed `conferenceRecord` Resolution:** Reused or recurring Meet codes (`abc-defg-hij`) are matched to a `conferenceRecord` only within a bounded `±6h` window around `reference_started_at` (when provided). Matches outside the window are rejected rather than attaching an unrelated meeting.
3. **Event-Driven + Reconciliation Ingest:** `workspace_events_service.py` supports Workspace Events API subscriptions + renewal, Pub/Sub REST `:pull` + `:acknowledge`, idempotent `ingest_jobs` in MongoDB, and scheduled reconciliation polling so ingest never depends solely on the user pressing **OFF**.
4. **Google Workspace Domain-Wide Delegation Proposal (for Workspace Orgs):**
   - For Google Workspace organizations that want org-wide Calendar/Meet visibility without requiring every organizer to sign in individually:
     - Create a dedicated GCP Service Account with **Domain-Wide Delegation** enabled in Google Workspace Admin Console (`Security > API controls > Domain-wide Delegation`).
     - Grant **least-privilege read-only scopes only**:
       - `https://www.googleapis.com/auth/calendar.readonly`
       - `https://www.googleapis.com/auth/meetings.space.readonly`
     - Impersonate only authorized organization organizers/participants on the backend when per-user OAuth tokens are absent, never exposing service account keys to the frontend.

## 3. Phase 3: Transcription & Speaker Accuracy Decisions
- **Gemini Live (`gemini-3.5-transcribe-live`):**
  - Docs: `https://ai.google.dev/gemini-api/docs/live`
  - **Limit:** 10 minutes per Live WebSocket session; no built-in speaker diarization.
  - **Mitigation:** Rotate sessions at **9 minutes (540,000 ms)** with a **3,000 ms** rolling audio overlap replayed into the new session, deduplicate overlapping transcript prefixes/suffixes, and buffer incoming PCM chunks during rotation/reconnects so 60+ minute meetings run without dropping audio.
- **Dual-Channel Audio Capture (`AudioWorklet`):**
  - Replaced deprecated `ScriptProcessorNode` + single mixed stream with an `AudioWorklet` processor (`public/pcm-worklet.js`) sending separate `mic` (with `echoCancellation: true`) and `tab` 16kHz PCM16 streams.
  - Backend attributes the `mic` channel directly to the signed-in user (`{user.name} (You)`) and runs WeSpeaker ResNet34 diarization **only** on the `tab` (remote participants) channel, eliminating self-echo speaker confusion.
- **Optional Post-Meeting Pass (`gemini-3.5-transcribe`):**
  - Docs: `https://ai.google.dev/gemini-api/docs/audio`
  - Processes consented audio in chunks under **30 minutes** (25-minute chunks) and reconciles speaker labels across chunk boundaries. Supports up to 8 speakers (3+ experimental). Audio is stored temporarily **only** with explicit consent and deleted immediately after processing.
- **Google Meet Native Transcript Fallback:**
  - `GET /meetings/{id}/transcript` falls back to persisted `meet_native_transcript_entries` (ingested within Google's 30-day retention window) when live `transcript_segments` are unavailable.
- **STT Benchmark Alternatives (Cost Reference — Not Enabled Without Approval):**
  - **Deepgram Nova-3** (`https://deepgram.com/pricing`): ~$0.0043/min (~$0.26/hr) batch, ~$0.0048–$0.0077/min streaming (+$0.0020/min diarization).
  - **Sarvam Saaras** (`https://www.sarvam.ai/api-pricing`): ₹30/hr (~₹0.50/min) standard, ₹45/hr (~₹0.75/min) with diarization.

## 4. Phase 5: Optional Meeting Bot Spike (Self-Hosted Vexa)
- **Candidate:** **Vexa** (`https://github.com/Vexa-ai/vexa`), **Apache-2.0** open-source license.
- **Capabilities:** Self-hosted Docker/Kubernetes meeting bot for Google Meet, Microsoft Teams, Zoom, and Jitsi (`POST /bots`, WebSocket/REST speaker-attributed transcription).
- **Cost & Hosting:** \$0 software license fee; requires self-hosted compute (minimum 2–4 vCPU / 4–8 GB RAM container host for headless Chromium + Whisper/STT) and explicit user/org approval before deploying in production.
- **Integration Boundary:** Implemented behind `MeetingBotProvider` (`meeting_bot_service.py`) so Syntra remains decoupled from Vexa and continues working without a bot when `VEXA_BASE_URL` / `VEXA_API_KEY` are unset.

## 5. Recall.ai Integration Decisions (Participant-Based Diarization & Events)
- **Docs:** `https://docs.recall.ai/docs/meeting-participants-events`, `https://docs.recall.ai/docs/diarization`, `https://docs.recall.ai/reference/bot_create`
- **Diarization Mode:** `recording_config.transcript.diarization.use_separate_streams_when_available: true` (Perfect/Separate-Stream Diarization with automatic fallback to Google Meet Speaker-Timeline Diarization when streams are shared).
- **Webhook Security:** Svix / Standard Webhooks HMAC-SHA256 verification (`svix-id`/`svix-timestamp`/`svix-signature` or `webhook-id`/`webhook-timestamp`/`webhook-signature`) using `whsec_` signing secrets, with 5-minute replay tolerance.
- **Post-Meeting Artifacts:** `media_shortcuts.participant_events.data` (`participants_download_url`, `participant_events_download_url`, `speaker_timeline_download_url`) and `media_shortcuts.transcript.data.download_url` are pre-signed URLs fetched with `GET` (no `Authorization` header).
- **Authentication:** `Authorization: Token {RECALL_API_KEY}` against `https://{RECALL_REGION}.recall.ai/api/v1` (default `us-west-2`).

## 6. Vexa Open-Source Architecture Adaptation (Apache-2.0 Attribution)
- **Reference Repository:** `https://github.com/Vexa-ai/vexa` (Apache-2.0 License).
- **Exact Vexa Source Files Inspected & Adapted:**
  - `meetings/bot/modules/gmeet-capture/src/audio.ts` — Per-participant `<audio>`/`<video>` `MediaStream` discovery & 16 kHz PCM capture (`createGmeetCapture`).
  - `meetings/bot/modules/gmeet-capture/src/speakers.ts` — Google Meet DOM tile scanning (`[data-participant-id]`, `span.notranslate`, `[data-self-name]` self-exclusion, `KNOWN_SPEAKING_CLASSES`).
  - `meetings/bot/modules/gmeet-capture/src/naming.ts` — `GmeetChannelBinder` audio-energy ↔ speaking-glow correlation (`tauMs=2500`, `loudThreshold=0.02`, `minScore=2.5`, 1:1 channel exclusivity, `UNKNOWN` below floor).
- **What Vexa Does NOT Implement:** Verified in `gmeet-capture` that Vexa does **not** observe remote participant mic mute/unmute or camera ON/OFF state in Google Meet. Syntra keeps remote mic/camera as `Not Available` unless a bot/extension explicitly observes a state transition.
