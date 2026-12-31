# Syntra — Live Multilingual Transcription, Speaker Diarization & AI Meeting Intelligence

This document explains how Syntra's real-time transcription, multi-speaker diarization, and post-meeting AI intelligence pipeline was designed and implemented from the ground up, including the technologies evaluated, the final stack chosen, and the end-to-end data flow.

---

## 1. Evolution & Technology Decisions

### 1.1 Evaluating Wispr Flow vs. Gemini Live API
- **Initial Requirement:** Real-time multilingual transcription (English, Hindi, Hinglish) with partial/final updates, timestamps, and post-meeting AI summaries.
- **Wispr Flow Investigation:**
  - Wispr Flow provides a consumer desktop app and a separate **Developer Platform** (`platform.wisprflow.ai`, WebSocket `wss://platform-api.wisprflow.ai/api/v1/dash/ws`).
  - Because the project account was a **desktop-only account** (no `WISPRFLOW_API_KEY`), we built a swappable `StreamingTranscriptionProvider` interface in [`transcription_service.py`](../transcription_service.py) with a boundary adapter (`WisprFlowTranscriptionProvider`) and selected **Gemini Live API** as the active streaming engine.
- **Why Gemini Live (`gemini-3.5-transcribe-live`):**
  - Connects over bidirectional WebSocket (`v1beta` via `google-genai` SDK).
  - Accepts raw **16 kHz, 16-bit mono PCM** audio (`audio/pcm;rate=16000`).
  - Streams incremental `input_transcription` updates and supports automatic multilingual recognition across **English, Hindi, and Hinglish** without hardcoding a single language.

### 1.2 Solving Multi-Speaker Diarization
- **Why single-speaker output happened originally:**
  - Neither Wispr Flow nor Gemini Live `input_audio_transcription` returns speaker IDs on a mixed single-channel meeting stream.
  - Browser audio capture mixes microphone + Google Meet tab audio into one 16 kHz mono stream (`source: "mixed"`), so a simple mic-vs-tab heuristic labeled everything `Speaker 1`.
- **Why we chose WeSpeaker ResNet34 (`sherpa-onnx`):**
  - Python 3.14 on Windows (`AMD64`) has native wheels for `sherpa-onnx` (`2.0.4`) and `numpy` (`2.6.0`).
  - `wespeaker_en_voxceleb_resnet34.onnx` (26.5 MB) runs locally on CPU with zero external API calls, zero Hugging Face token requirements, and fast per-segment inference.
  - Extracts **256-dimensional L2-normalized voice embeddings** and clusters speakers online using cosine similarity (`SIMILARITY_THRESHOLD = 0.45`).

### 1.3 Post-Meeting AI Intelligence
- **Model:** `gemini-3.5-flash-lite` (with automatic fallback to `gemini-3.5-flash` and `gemini-flash-latest` on transient `503`/`429` spikes).
- **Grounded Generation:** Summarizes and extracts action items **strictly from persisted transcript segments** (with speaker labels and timestamps), never inventing owners, deadlines, or decisions.

---

## 2. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Browser Audio Capture** | Web Audio API (`AudioContext` at `16000 Hz`), `getUserMedia`, `getDisplayMedia` | Captures microphone and/or Google Meet tab audio, mixes into 16-bit mono PCM, encodes Base64 ~1s chunks |
| **Frontend State & UI** | Next.js 15, React 19, TypeScript, Tailwind CSS | Consent modal, WebSocket client with auto-reconnect, compact floating `LiveTranscript` bar, Meeting Details tabs |
| **Backend API & Streaming** | FastAPI, Uvicorn, WebSockets | Authenticated REST + WebSocket endpoints, RBAC enforcement, non-blocking audio relay |
| **Live Speech-to-Text** | Google `google-genai` SDK (`gemini-3.5-transcribe-live`, `v1beta`) | Real-time multilingual streaming transcription (English, Hindi, Hinglish) |
| **Speaker Diarization** | `sherpa-onnx` + `numpy` + `wespeaker_en_voxceleb_resnet34.onnx` | Local neural speaker embeddings and online clustering (`Speaker 1`, `Speaker 2`, `Speaker 3`, ...) |
| **AI Summary & Actions** | Google Gemini (`gemini-3.5-flash-lite` + fallbacks) | Executive summary, key topics, decisions, observations, and action items with chunking for long meetings |
| **Database** | MongoDB Atlas (`pymongo`) | Persistent sessions, deduplicated transcript segments, speaker centroids, summaries, and action items |

---

## 3. End-to-End Architecture & Data Flow

```text
Employee clicks "Join Meeting"
        │
        ▼
[MeetingConsentModal] ──► Explicit user consent (Mic + Google Meet Tab Audio)
        │
        ▼
[audioCapture.ts] ──► AudioContext (16 kHz) mixes Mic + Tab audio → ~1s Int16 PCM Base64 chunks
        │
        ▼  WebSocket: /ws/meetings/{meeting_id}/transcription?session_id=...
[routes_transcription.py]
   ├──► [GeminiLiveTranscriptionProvider] ──► Partial & Final transcript text + script language
   └──► [MeetingSpeakerDiarizer] (WeSpeaker ONNX) ──► Cosine clustering → Speaker 1 / 2 / 3...
        │
        ├──► Partial events ──► WebSocket ──► [LiveTranscriptionBar] updates active line in-place
        └──► Final events ──► [transcript_repository.py] ──► MongoDB `transcript_segments` + `meeting_speakers`
                                                                    │
Employee clicks "OFF"                                               ▼
        │                                            [meeting_summary_service.py]
        ▼                                            [action_item_service.py]
[Stop & Finalize] ──► Flush audio → Mark session `completed` ──► Gemini Summary & Action Items
                                                                    │
                                                                    ▼
                                                     Appears automatically in Dashboard "Reports"
                                                     and `/meetings/{id}` (Overview, Transcript, Summary, Action Items)
```

---

## 4. Step-by-Step How Each Module Works

### 4.1 Explicit Consent & Audio Capture ([`audioCapture.ts`](../frontend/src/lib/audioCapture.ts), [`MeetingConsentModal.tsx`](../frontend/src/components/MeetingConsentModal.tsx))
1. Clicking **Join** on any upcoming meeting opens the **Meeting Transcription Consent** modal (no hidden recording).
2. The employee chooses whether to capture **microphone audio** (`getUserMedia` with echo cancellation, noise suppression, auto-gain) and/or **Google Meet browser tab audio** (`getDisplayMedia({ video: true, audio: true })` — the video track is stopped immediately after permission, keeping only the tab audio track).
3. Both streams feed into a single `16000 Hz` `AudioContext` mixer node (`ScriptProcessorNode` buffer `4096`), accumulated to `16000` samples (`~1.0s`), converted to signed 16-bit little-endian PCM, Base64-encoded, and sent over WebSocket with its meeting-relative `offset_ms`.

### 4.2 Streaming Transcription ([`transcription_service.py`](../transcription_service.py))
- `GeminiLiveTranscriptionProvider` opens a `v1beta` Live session (`response_modalities=["TEXT"]`, `input_audio_transcription=AudioTranscriptionConfig()`).
- Incoming `input_transcription` fragments are merged incrementally into partial `TranscriptEvent`s (`is_final=False`) so the UI updates the live line in-place without duplicates.
- On `turn_complete` / `generation_complete` / stream end, the buffered utterance is emitted as `is_final=True` with its `[start_ms, end_ms]` meeting-relative offsets and script-based language hint (`en`, `hi`, `hi-en`).

### 4.3 Neural Speaker Diarization ([`speaker_service.py`](../speaker_service.py))
1. **Singleton Model:** `get_speaker_extractor()` loads `models/wespeaker_en_voxceleb_resnet34.onnx` once per FastAPI process.
2. **Rolling Audio Buffer:** `MeetingSpeakerDiarizer.append_audio_pcm16()` stores float32 audio chunks indexed by meeting-relative milliseconds (up to a 2-minute rolling window).
3. **Embedding & Clustering:** When a transcript event arrives for `[start_ms, end_ms]`:
   - Extracts the matching audio slice and trims silence (`|sample| > 0.008`, `rms >= 0.004`, minimum `0.50s` voiced audio).
   - Computes a 256-dim L2-normalized WeSpeaker embedding via `asyncio.to_thread(...)` so the FastAPI event loop is never blocked.
   - Compares cosine similarity against all registered speakers in the meeting:
     - **Match (`similarity >= 0.45`):** Assigns that `Speaker N` and updates its centroid with a running average.
     - **New Voice (`similarity < 0.45`):** Registers `Speaker N+1` and saves its centroid to MongoDB `meeting_speakers`.
   - Utterances shorter than `0.50s` or below the RMS gate reuse the most recent active speaker instead of creating false speakers.
4. **Reconnect Continuity:** On WebSocket reconnect, `load_existing_speakers()` reloads saved centroids from MongoDB so speaker IDs do not reset.

### 4.4 Floating Live Transcript UI ([`LiveTranscriptionContext.tsx`](../frontend/src/components/LiveTranscriptionContext.tsx), [`LiveTranscriptionBar.tsx`](../frontend/src/components/LiveTranscriptionBar.tsx))
- **Collapsed State:** Compact bottom pill showing status dot, `"Live Transcript"` (or `Finalizing Transcript` / `Generating Report` / `Paused` / `Reconnecting` / `Completed` / `Failed`), animated waveform, and `MM:SS` duration.
- **Expanded State:** Scrollable live transcript with `HH:MM:SS` timestamps, color-coded speaker badges (`Speaker 1`, `Speaker 2`, `Speaker 3`), latest speech preview, **Pause/Resume**, and explicit **OFF** button.
- **Resilience:**
  - Switching browser tabs or collapsing the bar never stops recording.
  - Unexpected WebSocket drops trigger up to 3 automatic reconnect attempts while keeping finalized segments safe in MongoDB and `localStorage`.
  - Pressing **OFF** stops capture, flushes buffers, runs an idempotent `stop` sequence, generates the AI report, and dispatches `syntra:report-ready` to refresh the dashboard.
- **Cross-Tab Note:** Because Syntra is a web app without a Chrome extension, the floating bar renders inside the Syntra tab while audio capture continues in the background while you use Google Meet.

### 4.5 Post-Meeting AI Summary & Action Items ([`meeting_summary_service.py`](../meeting_summary_service.py), [`action_item_service.py`](../action_item_service.py))
- **Long-Transcript Chunking:** Transcripts under `22,000` characters are summarized in a single pass; longer transcripts are split with 2-line overlaps, summarized per chunk, and synthesized into one cohesive report.
- **Strict Grounding:** Outputs `overview` (title, date, duration, identified speakers, purpose), `executive_summary`, `key_topics`, `decisions`, `important_points`, and `action_items` (`"Unassigned"` / `"Not specified"` when omitted in speech).
- **Failure Handling:** If Gemini fails, the finalized transcript remains intact, `meeting_summaries.processing_status` is saved as `"failed"` with the error message, and the user can click **Regenerate** in the Summary tab.

---

## 5. MongoDB Collections & Indexes ([`db.py`](../db.py), [`transcript_repository.py`](../transcript_repository.py))

| Collection | Key Fields | Unique / Query Indexes |
|---|---|---|
| `transcription_sessions` | `session_id`, `meeting_id`, `organization_id`, `initiated_by`, `team_id`, `status`, `duration_ms`, `transcription_provider`, `detected_languages` | `session_id` (unique); `(organization_id, meeting_id, started_at)` |
| `transcript_segments` | `segment_id`, `session_id`, `meeting_id`, `organization_id`, `speaker_id`, `start_ms`, `end_ms`, `start_time`, `end_time`, `text`, `language`, `is_final` | `(meeting_id, segment_id)` (unique); `(organization_id, meeting_id, start_ms)` |
| `meeting_speakers` | `meeting_id`, `organization_id`, `speaker_id`, `display_name`, `centroid`, `sample_count`, `first_seen`, `last_seen` | `(organization_id, meeting_id, speaker_id)` (unique) |
| `meeting_summaries` | `meeting_id`, `organization_id`, `overview`, `executive_summary`, `key_topics`, `decisions`, `important_points`, `ai_provider`, `model`, `processing_status`, `error`, `transcript_segment_count` | `(organization_id, meeting_id)` (unique) |
| `action_items` | `action_item_id`, `meeting_id`, `organization_id`, `description`, `assigned_to`, `deadline`, `priority`, `status`, `transcript_segment_id`, `timestamp_label` | `action_item_id` (unique); `(organization_id, meeting_id)` |

---

## 6. API Endpoints & RBAC ([`routes_transcription.py`](../routes_transcription.py), [`routes_enterprise.py`](../routes_enterprise.py))

All endpoints require an authenticated `syntra_session` cookie and enforce `organization_id` isolation plus `user_can_access_team()` RBAC:
- `POST /meetings/{meeting_id}/transcription/start` — Creates a transcription session and returns the WebSocket path.
- `WS /ws/meetings/{meeting_id}/transcription?session_id=...` — Streams 16 kHz PCM audio, runs Gemini Live STT + WeSpeaker diarization, persists final segments, and triggers post-meeting AI intelligence on `stop`.
- `POST /meetings/{meeting_id}/transcription/stop` — Idempotent stop & intelligence generation fallback.
- `GET /meetings/{meeting_id}/transcript?q=...` — Returns chronological finalized segments (with optional search filter) and identified speakers.
- `GET /meetings/{meeting_id}/summary` & `POST /meetings/{meeting_id}/summary/regenerate` — Retrieves or regenerates the Gemini summary and action items.
- `GET /meetings/{meeting_id}/action-items` & `PATCH /meetings/{meeting_id}/action-items/{action_item_id}` — Lists action items and updates task status (`Pending`, `In Progress`, `Completed`).
- **Dashboard Reports Integration:** `list_saved_transcription_reports()` + `_merge_saved_transcription_reports()` automatically surface completed transcription sessions inside the **Reports** section of the Employee, Manager, and Admin dashboards without duplicating Google Meet conference records.
