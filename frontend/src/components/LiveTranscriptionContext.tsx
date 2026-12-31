"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, getTranscriptionWsUrl } from "@/lib/api";
import { startMeetingAudioCapture, type AudioCaptureController } from "@/lib/audioCapture";
import { collectBrowserDeviceSignals } from "@/lib/deviceSignals";
import type {
  MeetingItem,
  TranscriptSegment,
  TranscriptionStatus,
} from "@/lib/types";

interface ActiveTranscriptionState {
  meetingId: string;
  meetingTitle: string;
  sessionId: string;
  status: TranscriptionStatus;
  durationSec: number;
  segments: TranscriptSegment[];
  partialSegment: TranscriptSegment | null;
  error: string | null;
  provider: string | null;
}

interface LiveTranscriptionContextValue extends ActiveTranscriptionState {
  isOpen: boolean;
  startMeetingTranscription: (
    meeting: MeetingItem,
    opts: { captureMic: boolean; captureTabAudio: boolean }
  ) => Promise<void>;
  pauseTranscription: () => void;
  resumeTranscription: () => void;
  stopTranscription: () => Promise<void>;
  dismissBar: () => void;
}

const STORAGE_KEY = "syntra_active_transcription";

const LiveTranscriptionContext = createContext<LiveTranscriptionContextValue | null>(null);

export function LiveTranscriptionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<ActiveTranscriptionState>({
    meetingId: "",
    meetingTitle: "",
    sessionId: "",
    status: "idle",
    durationSec: 0,
    segments: [],
    partialSegment: null,
    error: null,
    provider: null,
  });

  const wsRef = useRef<WebSocket | null>(null);
  const captureRef = useRef<AudioCaptureController | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const statusRef = useRef<TranscriptionStatus>("idle");
  const reconnectAttemptRef = useRef(0);
  const activeWsPathRef = useRef<string>("");
  statusRef.current = state.status;

  // Recover persisted transcript if browser refreshed mid-meeting
  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const saved = JSON.parse(raw) as { meetingId: string; meetingTitle: string; sessionId: string };
      if (!saved.meetingId) return;
      api
        .getMeetingTranscript(saved.meetingId)
        .then((res) => {
          if (!res.session) return;
          setState({
            meetingId: saved.meetingId,
            meetingTitle: res.session.meeting_title || saved.meetingTitle,
            sessionId: res.session.session_id,
            status: res.session.status === "completed" ? "completed" : "reconnecting",
            durationSec: Math.floor((res.session.duration_ms || 0) / 1000),
            segments: res.segments,
            partialSegment: null,
            error:
              res.session.status === "completed"
                ? null
                : "Session interrupted by page reload. Existing finalized segments are preserved.",
            provider: res.session.transcription_provider,
          });
        })
        .catch(() => {
          localStorage.removeItem(STORAGE_KEY);
        });
    } catch {
      // ignore storage errors
    }
  }, []);

  const clearTimer = () => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  const cleanupStreams = useCallback(() => {
    clearTimer();
    try {
      captureRef.current?.stop();
    } catch {
      // ignore
    }
    captureRef.current = null;
    try {
      wsRef.current?.close();
    } catch {
      // ignore
    }
    wsRef.current = null;
  }, []);

  const startMeetingTranscription = useCallback(
    async (meeting: MeetingItem, opts: { captureMic: boolean; captureTabAudio: boolean }) => {
      cleanupStreams();

      const meetingId = meeting.meeting_id || meeting.conference_record_id || `mtg_${Date.now()}`;
      setState({
        meetingId,
        meetingTitle: meeting.title,
        sessionId: "",
        status: "requesting_permission",
        durationSec: 0,
        segments: [],
        partialSegment: null,
        error: null,
        provider: null,
      });

      // Open the scheduled Google Meet tab right away if present
      if (meeting.meeting_link) {
        window.open(meeting.meeting_link, "_blank", "noopener,noreferrer");
      }

      let ws: WebSocket | null = null;
      let capture: AudioCaptureController | null = null;

      try {
        const started = await api.startTranscription(meetingId, {
          meeting_title: meeting.title,
          meeting_link: meeting.meeting_link,
          team_id: meeting.team_id,
          owner_user_id: meeting.owner?.user_id || null,
        });

        setState((prev) => ({
          ...prev,
          sessionId: started.session.session_id,
          status: "connecting",
          provider: started.session.transcription_provider,
        }));

        localStorage.setItem(
          STORAGE_KEY,
          JSON.stringify({
            meetingId,
            meetingTitle: meeting.title,
            sessionId: started.session.session_id,
          })
        );

        const wsUrl = getTranscriptionWsUrl(started.ws_path);
        activeWsPathRef.current = wsUrl;
        reconnectAttemptRef.current = 0;

        const attachSocketHandlers = (socket: WebSocket) => {
          socket.onmessage = (event) => {
            try {
              const payload = JSON.parse(event.data);
              if (payload.type === "status") {
                setState((prev) => ({
                  ...prev,
                  status: payload.status,
                  error: payload.error || (payload.status === "recording" ? null : prev.error),
                  provider: payload.provider || prev.provider,
                }));
                return;
              }
              if (payload.type === "transcript" && payload.segment) {
                const seg = payload.segment as TranscriptSegment;
                if (payload.is_final) {
                  setState((prev) => ({
                    ...prev,
                    status: prev.status === "paused" ? "paused" : "transcribing",
                    partialSegment: null,
                    segments: prev.segments.some((s) => s.segment_id === seg.segment_id)
                      ? prev.segments.map((s) => (s.segment_id === seg.segment_id ? seg : s))
                      : [...prev.segments, seg],
                  }));
                } else {
                  setState((prev) => ({
                    ...prev,
                    status: prev.status === "paused" ? "paused" : "transcribing",
                    partialSegment: seg,
                  }));
                }
              }
            } catch {
              // ignore malformed frame
            }
          };

          socket.onclose = () => {
            if (
              statusRef.current === "completed" ||
              statusRef.current === "failed" ||
              statusRef.current === "idle" ||
              statusRef.current === "finalizing" ||
              statusRef.current === "generating_report"
            ) {
              return;
            }
            if (reconnectAttemptRef.current < 3 && activeWsPathRef.current) {
              reconnectAttemptRef.current += 1;
              const delayMs = reconnectAttemptRef.current * 1500;
              setState((prev) => ({
                ...prev,
                status: "reconnecting",
                error: "Connection interrupted. Reconnecting… finalized segments are preserved.",
              }));
              setTimeout(() => {
                if (statusRef.current === "completed" || statusRef.current === "idle") {
                  return;
                }
                try {
                  const nextWs = new WebSocket(activeWsPathRef.current);
                  wsRef.current = nextWs;
                  nextWs.onopen = () => {
                    reconnectAttemptRef.current = 0;
                    setState((prev) => ({ ...prev, status: "recording", error: null }));
                  };
                  attachSocketHandlers(nextWs);
                } catch {
                  // will retry or remain in reconnecting
                }
              }, delayMs);
            } else {
              clearTimer();
              setState((prev) => ({
                ...prev,
                status: "reconnecting",
                error: "Connection interrupted. Finalized transcript segments are saved.",
              }));
            }
          };
        };

        ws = new WebSocket(wsUrl);
        wsRef.current = ws;

        await new Promise<void>((resolve, reject) => {
          if (!ws) return reject(new Error("WebSocket unavailable."));
          ws.onopen = () => resolve();
          ws.onerror = () => reject(new Error("Could not connect to Syntra transcription stream."));
        });

        attachSocketHandlers(ws);

        capture = await startMeetingAudioCapture({
          captureMic: opts.captureMic,
          captureTabAudio: opts.captureTabAudio,
          onChunk: (pcmBase64, offsetMs, source) => {
            const activeWs = wsRef.current;
            if (activeWs && activeWs.readyState === WebSocket.OPEN) {
              activeWs.send(
                JSON.stringify({
                  type: "audio",
                  pcm_b64: pcmBase64,
                  offset_ms: offsetMs,
                  source,
                })
              );
            }
          },
          onError: (msg) => {
            setState((prev) => ({ ...prev, error: msg }));
          },
        });
        captureRef.current = capture;

        // Record verified local browser join + mic_on events with UA Client Hints
        const nowIso = new Date().toISOString();
        const devSignals = await collectBrowserDeviceSignals();
        const ua = devSignals.user_agent || (typeof navigator !== "undefined" ? navigator.userAgent : undefined);
        api
          .recordParticipantActivityEvent(meetingId, {
            event_type: "participant_joined",
            timestamp: nowIso,
            participant_session_id: started.session.session_id,
            source: "syntra_browser_observer",
            user_agent: ua,
            client_hints: devSignals.client_hints,
          })
          .catch(() => undefined);
        if (opts.captureMic) {
          api
            .recordParticipantActivityEvent(meetingId, {
              event_type: "mic_on",
              timestamp: nowIso,
              participant_session_id: started.session.session_id,
              source: "syntra_browser_observer",
              user_agent: ua,
            })
            .catch(() => undefined);
        }

        setState((prev) => ({ ...prev, status: "recording" }));
        timerRef.current = setInterval(() => {
          setState((prev) =>
            prev.status === "recording" || prev.status === "transcribing"
              ? { ...prev, durationSec: prev.durationSec + 1 }
              : prev
          );
        }, 1000);
      } catch (err) {
        cleanupStreams();
        const msg = err instanceof Error ? err.message : "Failed to start transcription.";
        setState((prev) => ({
          ...prev,
          status: "failed",
          error: msg,
        }));
        throw new Error(msg);
      }
    },
    [cleanupStreams]
  );

  const pauseTranscription = useCallback(() => {
    captureRef.current?.pause();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "pause" }));
    }
    if (state.meetingId && state.sessionId) {
      api
        .recordParticipantActivityEvent(state.meetingId, {
          event_type: "mic_off",
          timestamp: new Date().toISOString(),
          participant_session_id: state.sessionId,
          source: "syntra_browser_observer",
        })
        .catch(() => undefined);
    }
    setState((prev) => ({ ...prev, status: "paused" }));
  }, [state.meetingId, state.sessionId]);

  const resumeTranscription = useCallback(() => {
    captureRef.current?.resume();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "resume" }));
    }
    if (state.meetingId && state.sessionId) {
      api
        .recordParticipantActivityEvent(state.meetingId, {
          event_type: "mic_on",
          timestamp: new Date().toISOString(),
          participant_session_id: state.sessionId,
          source: "syntra_browser_observer",
        })
        .catch(() => undefined);
    }
    setState((prev) => ({ ...prev, status: "recording" }));
  }, [state.meetingId, state.sessionId]);

  const stopTranscription = useCallback(async () => {
    clearTimer();
    activeWsPathRef.current = "";
    const durationMs = captureRef.current?.getElapsedMs() || state.durationSec * 1000;
    try {
      captureRef.current?.stop();
    } catch {
      // ignore
    }
    captureRef.current = null;
    if (state.meetingId && state.sessionId) {
      const stopIso = new Date().toISOString();
      await Promise.allSettled([
        api.recordParticipantActivityEvent(state.meetingId, {
          event_type: "mic_off",
          timestamp: stopIso,
          participant_session_id: state.sessionId,
          source: "syntra_browser_observer",
        }),
        api.recordParticipantActivityEvent(state.meetingId, {
          event_type: "participant_left",
          timestamp: stopIso,
          participant_session_id: state.sessionId,
          source: "syntra_browser_observer",
        }),
      ]);
    }
    setState((prev) => ({ ...prev, status: "finalizing" }));

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "stop", duration_ms: durationMs }));
      for (let i = 0; i < 12; i++) {
        if (statusRef.current === "completed") break;
        await new Promise((r) => setTimeout(r, 500));
      }
    }

    if (statusRef.current !== "completed" && state.meetingId && state.sessionId) {
      setState((prev) => ({ ...prev, status: "generating_report" }));
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          await api.stopTranscription(state.meetingId, {
            session_id: state.sessionId,
            duration_ms: durationMs,
            generate_intelligence: true,
          });
          break;
        } catch {
          await new Promise((r) => setTimeout(r, 1000));
        }
      }
    }

    try {
      wsRef.current?.close();
    } catch {
      // ignore
    }
    wsRef.current = null;
    localStorage.removeItem(STORAGE_KEY);
    setState((prev) => ({ ...prev, status: "completed", partialSegment: null }));
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("syntra:report-ready", { detail: { meetingId: state.meetingId } }));
    }
  }, [state.durationSec, state.meetingId, state.sessionId]);

  const dismissBar = useCallback(() => {
    cleanupStreams();
    localStorage.removeItem(STORAGE_KEY);
    setState({
      meetingId: "",
      meetingTitle: "",
      sessionId: "",
      status: "idle",
      durationSec: 0,
      segments: [],
      partialSegment: null,
      error: null,
      provider: null,
    });
  }, [cleanupStreams]);

  return (
    <LiveTranscriptionContext.Provider
      value={{
        ...state,
        isOpen: state.status !== "idle",
        startMeetingTranscription,
        pauseTranscription,
        resumeTranscription,
        stopTranscription,
        dismissBar,
      }}
    >
      {children}
    </LiveTranscriptionContext.Provider>
  );
}

export function useLiveTranscription() {
  const ctx = useContext(LiveTranscriptionContext);
  if (!ctx) {
    throw new Error("useLiveTranscription must be used inside LiveTranscriptionProvider");
  }
  return ctx;
}
