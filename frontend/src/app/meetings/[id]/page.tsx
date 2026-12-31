"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  CalendarDays,
  CheckSquare,
  ChevronDown,
  ChevronUp,
  Clock,
  FileText,
  RefreshCw,
  Search,
  Sparkles,
  Users,
  Video,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  ActionItem,
  ActionItemStatus,
  MeetingReport,
  MeetingSummaryData,
  ParticipantAnalyticsResponse,
  TranscriptSegment,
  TranscriptionSession,
} from "@/lib/types";
import { SyntraLogo } from "@/components/SyntraLogo";

type DetailTab = "overview" | "transcript" | "summary" | "actions" | "participants";

function MeetingDetailContent() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const meetingKey = decodeURIComponent(params.id);
  const ownerUserId = searchParams.get("owner_user_id") || undefined;

  const [tab, setTab] = useState<DetailTab>("overview");
  const [report, setReport] = useState<MeetingReport | null>(null);
  const [session, setSession] = useState<TranscriptionSession | null>(null);
  const [segments, setSegments] = useState<(TranscriptSegment & { speaker_display_name?: string })[]>([]);
  const [speakerNames, setSpeakerNames] = useState<Record<string, string>>({});
  const [editingSpeakerId, setEditingSpeakerId] = useState<string | null>(null);
  const [editingSpeakerInput, setEditingSpeakerInput] = useState("");
  const [summary, setSummary] = useState<MeetingSummaryData | null>(null);
  const [actionItems, setActionItems] = useState<ActionItem[]>([]);
  const [analytics, setAnalytics] = useState<ParticipantAnalyticsResponse | null>(null);
  const [transcriptQuery, setTranscriptQuery] = useState("");
  const [regenerating, setRegenerating] = useState(false);
  const [syncingParticipants, setSyncingParticipants] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [repRes, trRes, sumRes, actRes, anaRes] = await Promise.allSettled([
      api.getMeetingReport(meetingKey, ownerUserId),
      api.getMeetingTranscript(meetingKey),
      api.getMeetingSummary(meetingKey),
      api.getMeetingActionItems(meetingKey),
      api.getParticipantAnalytics(meetingKey),
    ]);

    if (repRes.status === "fulfilled") {
      setReport(repRes.value);
      if (repRes.value.participant_analytics) {
        setAnalytics(repRes.value.participant_analytics);
      }
    }
    if (anaRes.status === "fulfilled" && (repRes.status !== "fulfilled" || !repRes.value.participant_analytics)) {
      setAnalytics(anaRes.value);
    }
    if (trRes.status === "fulfilled") {
      setSession(trRes.value.session);
      setSegments(trRes.value.segments);
      const map: Record<string, string> = {};
      for (const spk of trRes.value.speakers || []) {
        map[spk.speaker_id] = spk.display_name || spk.speaker_id;
      }
      setSpeakerNames(map);
    }
    if (sumRes.status === "fulfilled") {
      setSummary(sumRes.value.summary);
    }
    if (actRes.status === "fulfilled") {
      setActionItems(actRes.value.action_items);
    }

    if (
      repRes.status === "rejected" &&
      (trRes.status === "rejected" || !trRes.value.session)
    ) {
      setError(
        repRes.reason instanceof Error
          ? repRes.reason.message
          : "Meeting details unavailable."
      );
    }
    setLoading(false);
  }, [meetingKey, ownerUserId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleRegenerateSummary() {
    setRegenerating(true);
    try {
      const res = await api.regenerateMeetingSummary(meetingKey);
      setSummary(res.summary);
      setActionItems(res.action_items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate AI summary.");
    } finally {
      setRegenerating(false);
    }
  }

  async function handleRetryParticipants() {
    setSyncingParticipants(true);
    try {
      const res = await api.syncMeetingParticipants(meetingKey);
      setAnalytics(res);
      const rep = await api.getMeetingReport(meetingKey, ownerUserId).catch(() => null);
      if (rep) setReport(rep);
    } finally {
      setSyncingParticipants(false);
    }
  }

  async function handleActionStatusChange(itemId: string, nextStatus: ActionItemStatus) {
    try {
      const res = await api.updateActionItemStatus(meetingKey, itemId, nextStatus);
      setActionItems((prev) =>
        prev.map((a) => (a.action_item_id === itemId ? res.action_item : a))
      );
    } catch {
      // keep existing status on error
    }
  }

  const filteredSegments = transcriptQuery.trim()
    ? segments.filter(
        (s) =>
          s.text.toLowerCase().includes(transcriptQuery.trim().toLowerCase()) ||
          s.speaker_id.toLowerCase().includes(transcriptQuery.trim().toLowerCase())
      )
    : segments;

  const title = report?.meeting.title || session?.meeting_title || "Meeting Details";
  const meetingDate = report?.meeting.date || session?.started_at?.slice(0, 10) || "—";

  const tabs: { id: DetailTab; label: string; count?: number }[] = [
    { id: "overview", label: "Overview" },
    { id: "transcript", label: "Transcript", count: segments.length },
    { id: "summary", label: "Summary" },
    { id: "actions", label: "Action Items", count: actionItems.length },
    {
      id: "participants",
      label: "Participants",
      count: report?.participants_summary.total_participants ?? analytics?.participants.length,
    },
  ];

  return (
    <div className="min-h-screen bg-[#F5F6F8] text-slate-900">
      <header className="h-16 bg-white border-b border-slate-200/80 px-6 flex items-center justify-between">
        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={() => router.back()}
            className="h-9 px-3 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-medium inline-flex items-center gap-1.5"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            Back
          </button>
          <Link href="/">
            <SyntraLogo size={20} />
          </Link>
        </div>
        <span className="text-xs text-slate-500 font-mono">Asia/Kolkata (IST)</span>
      </header>

      <main className="max-w-[1160px] mx-auto p-6 lg:p-8 space-y-6">
        {loading ? (
          <div className="syntra-card p-10 text-center text-sm text-slate-500">
            Loading meeting intelligence…
          </div>
        ) : error && !report && !session ? (
          <div className="syntra-card p-10 text-center text-sm text-red-600">{error}</div>
        ) : (
          <>
            {/* Header Summary */}
            <div className="syntra-card p-6 lg:p-8">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[11px] font-semibold">
                    <Video className="w-3 h-3" />
                    {report ? "Completed Google Meet" : "Syntra Meeting Session"}
                  </span>
                  <h1 className="mt-3 text-2xl sm:text-3xl font-semibold tracking-tight text-slate-950">
                    {title}
                  </h1>
                  <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-slate-500">
                    <span>Date: {meetingDate}</span>
                    {report?.meeting.meeting_code && (
                      <span>Code: {report.meeting.meeting_code}</span>
                    )}
                    <span className="font-mono">ID: {meetingKey}</span>
                  </div>
                </div>

                <div className="rounded-2xl bg-slate-50 border border-slate-200/80 px-5 py-3 text-right">
                  <div className="text-[11px] font-medium text-slate-500 uppercase tracking-wider">
                    Duration
                  </div>
                  <div className="text-xl font-semibold text-slate-950 mt-0.5">
                    {report?.meeting.duration.duration_formatted ||
                      (session
                        ? `${Math.floor((session.duration_ms || 0) / 60000)}m ${Math.floor(
                            ((session.duration_ms || 0) % 60000) / 1000
                          )}s`
                        : "Unavailable")}
                  </div>
                </div>
              </div>

              {/* Navigation Tabs */}
              <div className="mt-6 pt-4 border-t border-slate-100 flex flex-wrap gap-2">
                {tabs.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTab(t.id)}
                    className={`h-9 px-4 rounded-xl text-xs font-semibold inline-flex items-center gap-2 transition-colors ${
                      tab === t.id
                        ? "bg-slate-900 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200/70"
                    }`}
                  >
                    <span>{t.label}</span>
                    {t.count !== undefined && (
                      <span
                        className={`px-1.5 py-0.5 rounded-full text-[10px] ${
                          tab === t.id ? "bg-white/20 text-white" : "bg-white text-slate-600"
                        }`}
                      >
                        {t.count}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            </div>

            {tab === "overview" && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="syntra-card p-5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 mb-2">
                    <CalendarDays className="w-4 h-4 text-blue-600" />
                    Scheduled Calendar Timing
                  </div>
                  {report?.meeting.calendar_matched ? (
                    <div className="space-y-1 text-xs text-slate-600">
                      <div>
                        Start:{" "}
                        <strong className="text-slate-900">
                          {report.meeting.scheduled_timing.scheduled_start_time_formatted ||
                            report.meeting.scheduled_timing.scheduled_start_date ||
                            "—"}
                        </strong>
                      </div>
                      <div>
                        End:{" "}
                        <strong className="text-slate-900">
                          {report.meeting.scheduled_timing.scheduled_end_time_formatted ||
                            report.meeting.scheduled_timing.scheduled_end_date ||
                            "—"}
                        </strong>
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">
                      No matching Google Calendar event found.
                    </p>
                  )}
                </div>

                <div className="syntra-card p-5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-emerald-800 mb-2">
                    <Clock className="w-4 h-4 text-emerald-600" />
                    Actual Meet Conference Timing
                  </div>
                  {report ? (
                    <div className="space-y-1 text-xs text-slate-600">
                      <div>
                        Start:{" "}
                        <strong className="text-slate-900">
                          {report.meeting.actual_timing.actual_start_time_formatted || "—"}
                        </strong>
                      </div>
                      <div>
                        End:{" "}
                        <strong className="text-slate-900">
                          {report.meeting.actual_timing.actual_end_time_formatted || "—"}
                        </strong>
                      </div>
                      <div className="text-[11px] font-mono text-slate-400 pt-1">
                        UTC: {report.meeting.actual_timing.actual_start_time || "—"} →{" "}
                        {report.meeting.actual_timing.actual_end_time || "—"}
                      </div>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">
                      Live transcription session started {session?.started_at || "—"} (Provider:{" "}
                      {session?.transcription_provider || "—"}).
                    </p>
                  )}
                </div>
              </div>
            )}

            {tab === "transcript" && (
              <div className="syntra-card p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                    <FileText className="w-4 h-4 text-blue-600" />
                    Timestamped Transcript ({filteredSegments.length})
                  </h2>
                  <div className="flex items-center gap-2 h-9 px-3 rounded-xl bg-slate-100 border border-transparent focus-within:border-slate-300 focus-within:bg-white">
                    <Search className="w-3.5 h-3.5 text-slate-400" />
                    <input
                      type="text"
                      value={transcriptQuery}
                      onChange={(e) => setTranscriptQuery(e.target.value)}
                      placeholder="Search transcript…"
                      className="bg-transparent text-xs text-slate-800 outline-none w-48"
                    />
                  </div>
                </div>

                {filteredSegments.length === 0 ? (
                  <p className="text-sm text-slate-500 py-8 text-center">
                    No transcript segments recorded for this meeting yet.
                  </p>
                ) : (
                  <>
                    {Object.keys(speakerNames).length > 0 && (
                      <div className="flex flex-wrap items-center gap-2 pb-2 border-b border-slate-100 text-xs">
                        <span className="text-slate-400 font-medium">Speakers (click to rename):</span>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api.autoMapSpeakers(meetingKey);
                              await loadAll();
                            } catch {
                              // ignore if unavailable
                            }
                          }}
                          className="px-2.5 py-0.5 rounded-full border border-blue-200 bg-blue-50 text-blue-700 font-medium hover:bg-blue-100 transition-colors"
                          title="Match speakers using active-speaker timeline and Meet participants"
                        >
                          Auto-Map Names
                        </button>
                        {Object.entries(speakerNames).map(([spkId, dispName]) =>
                          editingSpeakerId === spkId ? (
                            <form
                              key={spkId}
                              className="inline-flex items-center gap-1"
                              onSubmit={async (e) => {
                                e.preventDefault();
                                const clean = editingSpeakerInput.trim();
                                if (!clean) return;
                                try {
                                  await api.renameMeetingSpeaker(meetingKey, spkId, clean);
                                  setSpeakerNames((prev) => ({ ...prev, [spkId]: clean }));
                                  setSegments((prev) =>
                                    prev.map((s) =>
                                      s.speaker_id === spkId ? { ...s, speaker_display_name: clean } : s
                                    )
                                  );
                                } finally {
                                  setEditingSpeakerId(null);
                                }
                              }}
                            >
                              <input
                                type="text"
                                value={editingSpeakerInput}
                                onChange={(e) => setEditingSpeakerInput(e.target.value)}
                                className="px-2 py-0.5 rounded border border-blue-300 bg-white text-slate-800 outline-none w-36"
                                autoFocus
                              />
                              <button
                                type="submit"
                                className="px-2 py-0.5 rounded bg-blue-600 text-white font-medium"
                              >
                                Save
                              </button>
                            </form>
                          ) : (
                            <button
                              key={spkId}
                              type="button"
                              onClick={() => {
                                setEditingSpeakerId(spkId);
                                setEditingSpeakerInput(dispName);
                              }}
                              className="px-2.5 py-0.5 rounded-full bg-slate-100 hover:bg-blue-50 hover:text-blue-700 text-slate-700 font-medium transition-colors"
                              title={`Rename ${spkId}`}
                            >
                              {dispName}
                            </button>
                          )
                        )}
                      </div>
                    )}
                    <div className="divide-y divide-slate-100 max-h-[540px] overflow-y-auto pr-1">
                      {filteredSegments.map((seg) => (
                        <div key={seg.segment_id} className="py-3 flex items-start gap-4 text-xs">
                          <span className="font-mono text-slate-400 shrink-0 pt-0.5">
                            {seg.start_time}
                          </span>
                          <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-semibold shrink-0">
                            {speakerNames[seg.speaker_id] || seg.speaker_display_name || seg.speaker_id}
                          </span>
                          <p className="text-slate-900 leading-relaxed flex-1">{seg.text}</p>
                          {seg.language && seg.language !== "auto" && (
                            <span className="text-[10px] uppercase font-mono text-slate-400 shrink-0">
                              {seg.language}
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}

            {tab === "summary" && (
              <div className="syntra-card p-6 space-y-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-blue-600" />
                    AI Meeting Summary
                  </h2>
                  {segments.length > 0 && (
                    <button
                      type="button"
                      onClick={handleRegenerateSummary}
                      disabled={regenerating}
                      className="h-8 px-3 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-medium inline-flex items-center gap-1.5"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${regenerating ? "animate-spin" : ""}`} />
                      {regenerating ? "Generating…" : summary ? "Regenerate" : "Generate Summary"}
                    </button>
                  )}
                </div>

                {!summary ? (
                  <p className="text-sm text-slate-500 py-8 text-center">
                    No AI summary generated yet. Record a live transcript first, then click Generate Summary.
                  </p>
                ) : summary.processing_status === "failed" ? (
                  <div className="rounded-xl bg-red-50 border border-red-200 p-4 text-xs text-red-700 space-y-2">
                    <div className="font-semibold">Gemini summary generation failed</div>
                    <p>{summary.error || "An error occurred while contacting Gemini."}</p>
                    <p className="text-slate-600">Your finalized transcript segments are preserved. Click Regenerate to retry.</p>
                  </div>
                ) : (
                  <div className="space-y-5 text-sm">
                    {summary.overview?.purpose && (
                      <div className="rounded-xl bg-blue-50/50 border border-blue-100 p-4">
                        <div className="text-xs font-semibold uppercase tracking-wider text-blue-700 mb-1">
                          Meeting Overview
                        </div>
                        <p className="text-slate-800">{summary.overview.purpose}</p>
                        {summary.overview.participants && summary.overview.participants.length > 0 && (
                          <div className="mt-2 text-xs text-slate-600">
                            Identified Speakers: {summary.overview.participants.join(", ")}
                          </div>
                        )}
                      </div>
                    )}

                    <div>
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                        Executive Summary
                      </h3>
                      <p className="text-slate-700 leading-relaxed">
                        {summary.executive_summary || summary.discussion_summary}
                      </p>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      <div className="rounded-xl border border-slate-200 p-4">
                        <h4 className="text-xs font-semibold text-slate-900 mb-2">Key Topics</h4>
                        {summary.key_topics.length === 0 ? (
                          <p className="text-xs text-slate-400">None identified.</p>
                        ) : (
                          <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600">
                            {summary.key_topics.map((t, i) => (
                              <li key={i}>{t}</li>
                            ))}
                          </ul>
                        )}
                      </div>

                      <div className="rounded-xl border border-slate-200 p-4">
                        <h4 className="text-xs font-semibold text-slate-900 mb-2">Decisions Made</h4>
                        {summary.decisions.length === 0 ? (
                          <p className="text-xs text-slate-400">No explicit decisions recorded.</p>
                        ) : (
                          <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600">
                            {summary.decisions.map((d, i) => (
                              <li key={i}>{d}</li>
                            ))}
                          </ul>
                        )}
                      </div>

                      <div className="rounded-xl border border-slate-200 p-4">
                        <h4 className="text-xs font-semibold text-slate-900 mb-2">Important Observations</h4>
                        {summary.important_points.length === 0 ? (
                          <p className="text-xs text-slate-400">None noted.</p>
                        ) : (
                          <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600">
                            {summary.important_points.map((p, i) => (
                              <li key={i}>{p}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>

                    {summary.model && (
                      <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                        <span>
                          AI Provider: {summary.ai_provider || "google-gemini"} · Model: {summary.model}
                        </span>
                        <span>
                          Generated: {summary.generated_at}
                          {typeof summary.transcript_segment_count === "number"
                            ? ` · ${summary.transcript_segment_count} segments`
                            : ""}
                        </span>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {tab === "actions" && (
              <div className="syntra-card p-6 space-y-4">
                <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                  <CheckSquare className="w-4 h-4 text-emerald-600" />
                  Action Items ({actionItems.length})
                </h2>

                {actionItems.length === 0 ? (
                  <p className="text-sm text-slate-500 py-8 text-center">
                    No explicit action items extracted from this meeting.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-slate-200 text-slate-400 uppercase tracking-wider">
                        <tr>
                          <th className="py-2.5 pr-4">Action Item</th>
                          <th className="py-2.5 pr-4">Assigned To</th>
                          <th className="py-2.5 pr-4">Deadline</th>
                          <th className="py-2.5 pr-4">Timestamp</th>
                          <th className="py-2.5">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {actionItems.map((item) => (
                          <tr key={item.action_item_id}>
                            <td className="py-3 pr-4 font-medium text-slate-900">
                              {item.description}
                            </td>
                            <td className="py-3 pr-4 text-slate-600">{item.assigned_to}</td>
                            <td className="py-3 pr-4 text-slate-600">{item.deadline}</td>
                            <td className="py-3 pr-4 font-mono text-slate-400">
                              {item.timestamp_label || "—"}
                            </td>
                            <td className="py-3">
                              <select
                                value={item.status}
                                onChange={(e) =>
                                  handleActionStatusChange(
                                    item.action_item_id,
                                    e.target.value as ActionItemStatus
                                  )
                                }
                                className="h-8 px-2 rounded-lg border border-slate-200 bg-white text-xs text-slate-800"
                              >
                                <option value="Pending">Pending</option>
                                <option value="In Progress">In Progress</option>
                                <option value="Completed">Completed</option>
                              </select>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {tab === "participants" && (
              <div className="space-y-5">
                {/* 1. Participants Table */}
                <div className="syntra-card p-6 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                      <Users className="w-4 h-4 text-slate-500" />
                      Participants ({analytics?.participants.length ?? report?.participants.length ?? 0})
                    </h2>
                    <button
                      type="button"
                      onClick={handleRetryParticipants}
                      disabled={syncingParticipants}
                      className="h-8 px-3 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-medium inline-flex items-center gap-1.5"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${syncingParticipants ? "animate-spin" : ""}`} />
                      {syncingParticipants ? "Syncing Meet…" : "Retry Participant Data"}
                    </button>
                  </div>

                  {analytics?.coverage && analytics.coverage.total_participants > 0 && (
                    <div className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-50 border border-slate-200 px-4 py-2.5 text-xs text-slate-700">
                      <span>
                        Mic/Cam Coverage:{" "}
                        <strong>
                          {analytics.coverage.mic_cam_coverage_pct}% (
                          {analytics.coverage.mic_cam_captured_count}/
                          {analytics.coverage.total_participants})
                        </strong>
                      </span>
                      <span className="text-slate-300">·</span>
                      <span>
                        Verified Device Coverage:{" "}
                        <strong>
                          {analytics.coverage.device_coverage_pct}% (
                          {analytics.coverage.device_verified_count}/
                          {analytics.coverage.total_participants})
                        </strong>
                      </span>
                      {analytics.coverage.capture_lost_count > 0 && (
                        <>
                          <span className="text-slate-300">·</span>
                          <span className="px-2 py-0.5 rounded-full bg-red-100 text-red-700 font-semibold">
                            Capture Lost ({analytics.coverage.capture_lost_count})
                          </span>
                        </>
                      )}
                    </div>
                  )}

                  {analytics?.participant_sync_status &&
                    analytics.participant_sync_status !== "SUCCESS" && (
                      <div
                        className={`rounded-xl border px-4 py-3 text-xs ${
                          analytics.participant_sync_status === "FAILED" ||
                          analytics.participant_sync_status === "PERMISSION_DENIED"
                            ? "bg-red-50 border-red-200 text-red-700"
                            : "bg-amber-50 border-amber-200 text-amber-800"
                        }`}
                      >
                        {analytics.participant_sync_status === "NOT_YET_AVAILABLE" &&
                          "Participant data is still being retrieved from Google Meet. Click Retry Participant Data in a few seconds."}
                        {analytics.participant_sync_status === "ZERO_PARTICIPANTS" &&
                          "No participant records were returned by Google Meet."}
                        {analytics.participant_sync_status === "NO_MEET_LINK" &&
                          "No Google Meet conference link was attached to this session."}
                        {analytics.participant_sync_status === "LOCAL_ONLY" &&
                          "Google Meet participants have not been retrieved yet. Click Retry Participant Data."}
                        {(analytics.participant_sync_status === "FAILED" ||
                          analytics.participant_sync_status === "PERMISSION_DENIED") &&
                          (analytics.participant_sync_error ||
                            "Participant records could not be retrieved. Click Retry Participant Data.")}
                      </div>
                    )}

                  {(!analytics || analytics.participants.length === 0) && (!report || report.participants.length === 0) ? (
                    <p className="text-sm text-slate-500 py-6 text-center">
                      No participant records were returned by Google Meet.
                    </p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 text-slate-400 uppercase tracking-wider">
                          <tr>
                            <th className="py-2.5 pr-4">Participant</th>
                            <th className="py-2.5 pr-4">Device</th>
                            <th className="py-2.5 pr-4">Join Time</th>
                            <th className="py-2.5 pr-4">Leave Time</th>
                            <th className="py-2.5">Attendance</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {(analytics?.participants.length ? analytics.participants : (report?.participants || []).map((rp) => ({
                            participant_id: rp.participant_id || rp.name || "p",
                            participant_name: rp.name || "Unnamed participant",
                            device_category: "Unknown",
                            first_join_time: rp.first_join_time_formatted || rp.first_join_time,
                            last_leave_time: rp.last_leave_time_formatted || rp.last_leave_time,
                            attendance_duration_formatted: rp.total_attendance_duration.duration_formatted,
                          }))).map((row) => (
                            <tr key={row.participant_id}>
                              <td className="py-3 pr-4 font-semibold text-slate-900">
                                {row.participant_name}
                              </td>
                              <td className="py-3 pr-4 text-slate-600">
                                {(() => {
                                  const est =
                                    "experimental_device_estimation" in row
                                      ? (row.experimental_device_estimation as
                                          | {
                                              display_label: string;
                                              confidence: number;
                                              detection_method: string;
                                              observed_at?: string;
                                            }
                                          | null
                                          | undefined)
                                      : null;
                                  if (row.device_category && row.device_category !== "Unknown") {
                                    return <span>{row.device_category}</span>;
                                  }
                                  if (est) {
                                    return (
                                      <div className="space-y-0.5">
                                        <span className="font-medium text-slate-700">{est.display_label}</span>
                                        <span className="block text-[10px] text-slate-400">
                                          {Math.round(est.confidence * 100)}% · {est.detection_method}
                                          {est.observed_at ? ` · ${new Date(est.observed_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}
                                        </span>
                                      </div>
                                    );
                                  }
                                  return <span>Unknown</span>;
                                })()}
                              </td>
                              <td className="py-3 pr-4 text-slate-600">
                                {row.first_join_time ? new Date(row.first_join_time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Unavailable"}
                              </td>
                              <td className="py-3 pr-4 text-slate-600">
                                {row.last_leave_time ? new Date(row.last_leave_time).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Unavailable"}
                              </td>
                              <td className="py-3 font-medium text-slate-900">
                                {row.attendance_duration_formatted || "Unavailable"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {/* 2. Participant Activity (Mic & Camera) */}
                {analytics && (analytics.participants.length > 0 || (analytics.local_observations?.length ?? 0) > 0) && (
                  <div className="syntra-card p-6 space-y-4">
                    <h3 className="text-base font-semibold text-slate-900">
                      Participant Activity
                    </h3>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {[...analytics.participants, ...(analytics.local_observations || [])].map((pa) => (
                        <div
                          key={`${pa.participant_id}-${pa.data_source || "src"}`}
                          className="rounded-xl border border-slate-200 p-4 space-y-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-slate-900">{pa.participant_name}</span>
                            <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 text-[10px] font-semibold">
                              {pa.data_completeness}
                            </span>
                          </div>
                          <div className="grid grid-cols-3 gap-2 text-slate-600">
                            <div>
                              <span className="text-slate-400 block text-[10px] uppercase">Microphone</span>
                              <strong className="text-slate-900">
                                {pa.mic.on_duration_formatted || "Not Available"}
                              </strong>
                              {pa.mic.off_duration_formatted && (
                                <span className="block text-[11px] text-slate-500">
                                  OFF: {pa.mic.off_duration_formatted}
                                </span>
                              )}
                            </div>
                            <div>
                              <span className="text-slate-400 block text-[10px] uppercase">Camera</span>
                              <strong className="text-slate-900">
                                {pa.camera.on_duration_formatted || "Not Available"}
                              </strong>
                              {pa.camera.off_duration_formatted && (
                                <span className="block text-[11px] text-slate-500">
                                  OFF: {pa.camera.off_duration_formatted}
                                </span>
                              )}
                            </div>
                            <div>
                              <span className="text-slate-400 block text-[10px] uppercase">Screen Share</span>
                              <strong className="text-slate-900">
                                {pa.screen_share?.on_duration_formatted || "Not Available"}
                              </strong>
                            </div>
                          </div>
                          <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-400">
                            <span>Events captured: {pa.captured_event_count ?? pa.activity_history.length}</span>
                            <span>
                              {pa.data_source === "google_meet_rest_v2"
                                ? "Source: Google Meet"
                                : "Source: Local Browser"}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* 3. Speaking Analytics (only when valid diarized transcript data exists) */}
                {analytics && analytics.speaking_analytics.length > 0 && (
                  <div className="syntra-card p-6 space-y-3">
                    <h3 className="text-base font-semibold text-slate-900">
                      Speaking Analytics
                    </h3>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-slate-200 text-slate-400 uppercase tracking-wider">
                          <tr>
                            <th className="py-2 pr-4">Speaker</th>
                            <th className="py-2 pr-4">Speaking Duration</th>
                            <th className="py-2 pr-4">Speaking Turns</th>
                            <th className="py-2">Words Spoken</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {analytics.speaking_analytics.map((sa) => (
                            <tr key={sa.speaker_id}>
                              <td className="py-2.5 pr-4 font-semibold text-slate-900">
                                {sa.speaker_id}
                              </td>
                              <td className="py-2.5 pr-4 text-slate-700">
                                {sa.speaking_duration_formatted || "Unavailable"}{" "}
                                <span className="text-[10px] text-slate-400">(Estimated)</span>
                              </td>
                              <td className="py-2.5 pr-4 text-slate-600">{sa.speaking_turn_count}</td>
                              <td className="py-2.5 text-slate-600">{sa.total_words_spoken}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {/* 4. Collapsible Activity Timeline */}
                {analytics && analytics.activity_timeline.length > 0 && (
                  <div className="syntra-card overflow-hidden">
                    <button
                      type="button"
                      onClick={() => setTimelineOpen((v) => !v)}
                      className="w-full px-6 py-4 flex items-center justify-between text-left hover:bg-slate-50/70 transition-colors"
                    >
                      <span className="text-sm font-semibold text-slate-900">
                        Activity Timeline ({analytics.activity_timeline.length})
                      </span>
                      {timelineOpen ? (
                        <ChevronUp className="w-4 h-4 text-slate-400" />
                      ) : (
                        <ChevronDown className="w-4 h-4 text-slate-400" />
                      )}
                    </button>
                    {timelineOpen && (
                      <div className="px-6 pb-5 border-t border-slate-100 divide-y divide-slate-100 text-xs max-h-72 overflow-y-auto">
                        {analytics.activity_timeline
                          .filter((ev) => ev.event_type !== "heartbeat")
                          .map((ev, i) => (
                          <div key={`${ev.event_id}-${i}`} className="py-2.5 flex items-center justify-between gap-3">
                            <div className="flex items-center gap-3 min-w-0">
                              <span className="font-mono text-slate-400 shrink-0">
                                {new Date(ev.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
                              </span>
                              <span className="font-medium text-slate-900 truncate">
                                {ev.participant_name || "Participant"} — {ev.event_type.replace(/_/g, " ")}
                              </span>
                            </div>
                            <span className="text-[11px] text-slate-400 shrink-0">
                              {ev.source === "google_meet_participant_sessions"
                                ? "Google Meet"
                                : ev.source === "chrome_extension_dom"
                                ? "Chrome Extension"
                                : ev.source === "meeting_baas_bot"
                                ? "Meeting BaaS"
                                : ev.source === "recall_ai_bot"
                                ? "Recall.ai"
                                : "Local Browser"}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}

export default function MeetingDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-[#F5F6F8] text-sm text-slate-500">
          Loading report…
        </div>
      }
    >
      <MeetingDetailContent />
    </Suspense>
  );
}
