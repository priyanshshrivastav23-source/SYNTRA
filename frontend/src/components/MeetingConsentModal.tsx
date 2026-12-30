"use client";

import { ExternalLink, Mic, MonitorSpeaker, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import type { MeetingItem } from "@/lib/types";

interface MeetingConsentModalProps {
  meeting: MeetingItem;
  onClose: () => void;
  onJoinWithTranscription: (opts: { captureMic: boolean; captureTabAudio: boolean }) => Promise<void>;
  onJoinWithoutTranscription: () => void;
}

export function MeetingConsentModal({
  meeting,
  onClose,
  onJoinWithTranscription,
  onJoinWithoutTranscription,
}: MeetingConsentModalProps) {
  const [captureMic, setCaptureMic] = useState(true);
  const [captureTabAudio, setCaptureTabAudio] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleStart() {
    setError(null);
    if (!captureMic && !captureTabAudio) {
      setError("Select at least Microphone or Google Meet Tab Audio to start transcription.");
      return;
    }
    setStarting(true);
    try {
      await onJoinWithTranscription({ captureMic, captureTabAudio });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start live transcription.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/45 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-lg w-full overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <span className="h-8 w-8 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
              <ShieldCheck className="w-4 h-4" />
            </span>
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Meeting Transcription Consent
              </h3>
              <p className="text-[11px] text-slate-500 truncate max-w-[320px]">
                {meeting.title}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-6 space-y-4">
          <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-4 text-xs text-slate-600 space-y-1.5">
            <p className="font-semibold text-slate-900">Before Syntra captures audio:</p>
            <ul className="list-disc pl-4 space-y-1">
              <li>Meeting audio is captured only after your explicit permission.</li>
              <li>Audio is streamed to Syntra&apos;s configured transcription service (Gemini Live multilingual STT).</li>
              <li>Timestamped transcripts, AI summaries, and action items are stored in Syntra under your organization&apos;s RBAC policy.</li>
              <li>Please ensure participants are informed in accordance with your organization&apos;s recording policy.</li>
            </ul>
          </div>

          <div className="space-y-2.5">
            <label className="flex items-start gap-3 p-3 rounded-xl border border-slate-200 cursor-pointer hover:bg-slate-50/70">
              <input
                type="checkbox"
                checked={captureMic}
                onChange={(e) => setCaptureMic(e.target.checked)}
                className="mt-0.5 rounded border-slate-300 text-blue-600"
              />
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                  <Mic className="w-3.5 h-3.5 text-blue-600" />
                  Capture your microphone audio
                </div>
                <div className="text-[11px] text-slate-500 mt-0.5">
                  Captures your voice directly. Does not capture other participants on its own.
                </div>
              </div>
            </label>

            <label className="flex items-start gap-3 p-3 rounded-xl border border-slate-200 cursor-pointer hover:bg-slate-50/70">
              <input
                type="checkbox"
                checked={captureTabAudio}
                onChange={(e) => setCaptureTabAudio(e.target.checked)}
                className="mt-0.5 rounded border-slate-300 text-blue-600"
              />
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
                  <MonitorSpeaker className="w-3.5 h-3.5 text-emerald-600" />
                  Capture Google Meet browser tab audio
                </div>
                <div className="text-[11px] text-slate-500 mt-0.5">
                  When prompted by your browser, select the Google Meet tab and check <strong>Share tab audio</strong> to transcribe other participants.
                </div>
              </div>
            </label>
          </div>

          {error && (
            <div className="rounded-xl bg-red-50 border border-red-200 px-3.5 py-2.5 text-xs text-red-700">
              {error}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
            <button
              type="button"
              onClick={() => {
                onJoinWithoutTranscription();
                onClose();
              }}
              className="h-9 px-3.5 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-medium text-slate-700 inline-flex items-center gap-1.5"
            >
              Join without transcription <ExternalLink className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={handleStart}
              disabled={starting}
              className="h-9 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white text-xs font-semibold inline-flex items-center gap-1.5"
            >
              {starting ? "Requesting permissions…" : "Join & Start Live Transcription"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
