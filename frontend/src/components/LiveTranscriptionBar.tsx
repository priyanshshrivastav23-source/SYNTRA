"use client";

import Link from "next/link";
import { ChevronDown, ChevronUp, Pause, Play, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { formatSecondsClock } from "@/lib/api";
import type { TranscriptionStatus } from "@/lib/types";
import { useLiveTranscription } from "./LiveTranscriptionContext";

const SPEAKER_BADGE_COLORS = [
  "bg-blue-50 text-blue-700 border-blue-200/70",
  "bg-emerald-50 text-emerald-700 border-emerald-200/70",
  "bg-amber-50 text-amber-800 border-amber-200/70",
  "bg-purple-50 text-purple-700 border-purple-200/70",
  "bg-cyan-50 text-cyan-700 border-cyan-200/70",
];

function getSpeakerBadgeClass(speakerId: string): string {
  const num = Number.parseInt(speakerId.replace(/\D+/g, ""), 10);
  const idx = Number.isFinite(num) && num > 0 ? (num - 1) % SPEAKER_BADGE_COLORS.length : 0;
  return SPEAKER_BADGE_COLORS[idx];
}

const STATUS_LABELS: Record<TranscriptionStatus, string> = {
  idle: "Idle",
  requesting_permission: "Requesting Permission",
  connecting: "Connecting",
  recording: "Live Transcript",
  transcribing: "Live Transcript",
  paused: "Paused",
  reconnecting: "Reconnecting",
  finalizing: "Finalizing Transcript",
  fetching_participants: "Fetching Participants",
  generating_report: "Generating Report",
  failed: "Failed",
  completed: "Completed",
};

export function LiveTranscriptionBar() {
  const {
    isOpen,
    meetingId,
    meetingTitle,
    status,
    durationSec,
    segments,
    partialSegment,
    error,
    pauseTranscription,
    resumeTranscription,
    stopTranscription,
    dismissBar,
  } = useLiveTranscription();

  const [expanded, setExpanded] = useState(false);
  const [stopping, setStopping] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (expanded && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [expanded, segments, partialSegment]);

  if (!isOpen) return null;

  const isActiveAudio = status === "recording" || status === "transcribing";
  const latestText =
    partialSegment?.text ||
    (segments.length > 0 ? segments[segments.length - 1].text : "");

  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 w-[min(680px,calc(100vw-2rem))]">
      <div className="bg-white/95 backdrop-blur-md border border-slate-200 shadow-2xl rounded-2xl overflow-hidden">
        {expanded && (
          <div className="border-b border-slate-100">
            <div className="px-4 py-2.5 bg-slate-50/80 flex items-center justify-between gap-3 border-b border-slate-100">
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-900 truncate">
                  {meetingTitle || "Live Meeting"}
                </div>
                <div className="text-[11px] text-slate-500">
                  Status: <strong className="text-slate-700">{STATUS_LABELS[status]}</strong> ·{" "}
                  {formatSecondsClock(durationSec)}
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px]">
                  <span
                    className={`px-2 py-0.5 rounded-full font-medium ${
                      isActiveAudio
                        ? "bg-emerald-50 text-emerald-700"
                        : status === "paused"
                        ? "bg-amber-50 text-amber-800"
                        : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    Local Mic: {isActiveAudio ? "ON" : status === "paused" ? "Paused" : "Inactive"}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-500 font-medium">
                    Camera: Not Captured (Meet API)
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {isActiveAudio && (
                  <button
                    type="button"
                    onClick={pauseTranscription}
                    className="h-7 px-2.5 rounded-lg border border-slate-200 hover:bg-white text-[11px] font-medium text-slate-700 inline-flex items-center gap-1"
                  >
                    <Pause className="w-3 h-3" /> Pause
                  </button>
                )}
                {status === "paused" && (
                  <button
                    type="button"
                    onClick={resumeTranscription}
                    className="h-7 px-2.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-medium inline-flex items-center gap-1"
                  >
                    <Play className="w-3 h-3" /> Resume
                  </button>
                )}
                {status !== "completed" &&
                  status !== "failed" &&
                  status !== "finalizing" &&
                  status !== "fetching_participants" &&
                  status !== "generating_report" && (
                  <button
                    type="button"
                    disabled={stopping}
                    onClick={async () => {
                      setStopping(true);
                      await stopTranscription();
                      setStopping(false);
                    }}
                    className="h-7 px-2.5 rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                  >
                    <Square className="w-3 h-3" /> {stopping ? "Saving…" : "OFF"}
                  </button>
                )}
                {meetingId && status === "completed" && (
                  <Link
                    href={`/meetings/${encodeURIComponent(meetingId)}`}
                    className="h-7 px-2.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-semibold inline-flex items-center"
                  >
                    View Insights
                  </Link>
                )}
              </div>
            </div>

            {error && (
              <div className="px-4 py-2 bg-red-50 border-b border-red-100 text-[11px] text-red-700">
                {error}
              </div>
            )}

            <div
              ref={scrollRef}
              className="max-h-60 overflow-y-auto px-4 py-3 space-y-2.5 text-xs"
            >
              {segments.length === 0 && !partialSegment ? (
                <p className="text-slate-400 text-center py-4">
                  {isActiveAudio
                    ? "Listening… speak in English, Hindi, or Hinglish."
                    : "No speech recognized yet."}
                </p>
              ) : (
                <>
                  {segments.map((seg) => (
                    <div key={seg.segment_id} className="flex items-start gap-2.5">
                      <span className="font-mono text-[10px] text-slate-400 pt-0.5 shrink-0">
                        {seg.start_time}
                      </span>
                      <div className="min-w-0">
                        <span
                          className={`inline-block px-1.5 py-0.5 rounded-md border text-[10px] font-semibold mr-1.5 ${getSpeakerBadgeClass(
                            seg.speaker_id
                          )}`}
                        >
                          {seg.speaker_id}
                        </span>
                        <span className="text-slate-900">{seg.text}</span>
                      </div>
                    </div>
                  ))}
                  {partialSegment && (
                    <div className="flex items-start gap-2.5 opacity-75">
                      <span className="font-mono text-[10px] text-blue-500 pt-0.5 shrink-0">
                        {partialSegment.start_time}
                      </span>
                      <div className="min-w-0 italic text-slate-700">
                        <span className="font-semibold not-italic text-blue-700 mr-1.5">
                          {partialSegment.speaker_id}:
                        </span>
                        {partialSegment.text}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>

            {latestText && (
              <div className="px-4 py-2 bg-slate-50/60 border-t border-slate-100 text-[11px] text-slate-500 truncate">
                Latest: <span className="text-slate-800">{latestText}</span>
              </div>
            )}
          </div>
        )}

        {/* Compact Collapsed Bar */}
        <div className="px-4 h-12 flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="flex items-center gap-3 min-w-0 flex-1 text-left"
          >
            <span
              className={`h-2.5 w-2.5 rounded-full shrink-0 ${
                isActiveAudio
                  ? "bg-red-500 animate-pulse"
                  : status === "completed"
                  ? "bg-emerald-500"
                  : status === "failed"
                  ? "bg-red-600"
                  : "bg-amber-500"
              }`}
            />
            <span className="text-xs font-semibold text-slate-900 truncate">
              {STATUS_LABELS[status]}
            </span>

            {isActiveAudio && (
              <span className="flex items-end gap-0.5 h-3.5 shrink-0" aria-hidden>
                <span className="w-0.5 bg-blue-600 rounded-full animate-pulse h-2" />
                <span className="w-0.5 bg-blue-600 rounded-full animate-pulse h-3.5" />
                <span className="w-0.5 bg-blue-600 rounded-full animate-pulse h-2.5" />
                <span className="w-0.5 bg-blue-600 rounded-full animate-pulse h-3" />
              </span>
            )}

            <span className="text-xs font-mono text-slate-500 tabular-nums shrink-0">
              {formatSecondsClock(durationSec)}
            </span>
          </button>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => setExpanded((v) => !v)}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
              aria-label={expanded ? "Collapse transcript" : "Expand transcript"}
            >
              {expanded ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
            </button>
            {(status === "completed" || status === "failed") && (
              <button
                type="button"
                onClick={dismissBar}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
                aria-label="Dismiss"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
