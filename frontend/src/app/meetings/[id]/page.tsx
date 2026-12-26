"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ArrowLeft, CalendarDays, Clock, Users, Video } from "lucide-react";
import { api } from "@/lib/api";
import type { MeetingReport } from "@/lib/types";
import { SyntraLogo } from "@/components/SyntraLogo";

function MeetingDetailContent() {
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const conferenceId = params.id;
  const ownerUserId = searchParams.get("owner_user_id") || undefined;

  const [report, setReport] = useState<MeetingReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await api.getMeetingReport(conferenceId, ownerUserId);
        if (!active) return;
        setReport(res);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Meeting report unavailable.");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [conferenceId, ownerUserId]);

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
            Loading meeting report…
          </div>
        ) : error || !report ? (
          <div className="syntra-card p-10 text-center text-sm text-red-600">
            {error || "Meeting report unavailable."}
          </div>
        ) : (
          <>
            {/* Header Summary */}
            <div className="syntra-card p-6 lg:p-8">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[11px] font-semibold">
                    <Video className="w-3 h-3" />
                    Completed Google Meet
                  </span>
                  <h1 className="mt-3 text-2xl sm:text-3xl font-semibold tracking-tight text-slate-950">
                    {report.meeting.title}
                  </h1>
                  <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-slate-500">
                    <span>Date: {report.meeting.date || "—"}</span>
                    <span>Code: {report.meeting.meeting_code || "—"}</span>
                    <span className="font-mono">ID: {report.meeting.conference_record_id}</span>
                  </div>
                </div>

                <div className="rounded-2xl bg-slate-50 border border-slate-200/80 px-5 py-3 text-right">
                  <div className="text-[11px] font-medium text-slate-500 uppercase tracking-wider">
                    Actual Duration
                  </div>
                  <div className="text-xl font-semibold text-slate-950 mt-0.5">
                    {report.meeting.duration.duration_formatted || "Unavailable"}
                  </div>
                </div>
              </div>

              {/* Scheduled vs Actual strictly separated */}
              <div className="mt-6 grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl border border-slate-200 p-4 bg-slate-50/50">
                  <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 mb-2">
                    <CalendarDays className="w-4 h-4 text-blue-600" />
                    Scheduled Calendar Timing
                  </div>
                  {report.meeting.calendar_matched ? (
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

                <div className="rounded-xl border border-slate-200 p-4 bg-emerald-50/40">
                  <div className="flex items-center gap-2 text-xs font-semibold text-emerald-800 mb-2">
                    <Clock className="w-4 h-4 text-emerald-600" />
                    Actual Meet Conference Timing
                  </div>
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
                </div>
              </div>
            </div>

            {/* Actual Participants & Individual Sessions */}
            <div className="syntra-card p-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
                  <Users className="w-4 h-4 text-slate-500" />
                  Actual Participants ({report.participants_summary.total_participants})
                </h2>
              </div>

              {report.participants.length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">
                  No participant records available.
                </p>
              ) : (
                <div className="space-y-4">
                  {report.participants.map((p, idx) => (
                    <div
                      key={p.participant_id || idx}
                      className="rounded-xl border border-slate-200 p-4"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-semibold text-slate-900">
                              {p.name || "Unnamed participant"}
                            </span>
                            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 uppercase">
                              {p.user_type}
                            </span>
                            {p.is_current_user && (
                              <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700">
                                You
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] font-mono text-slate-400 mt-1">
                            ID: {p.participant_id || "—"}
                            {p.identifier ? ` · ${p.identifier}` : ""}
                          </div>
                          <div className="text-xs text-slate-500 mt-1">
                            First join: {p.first_join_time_formatted || "—"} · Last leave:{" "}
                            {p.last_leave_time_formatted || "—"}
                          </div>
                        </div>

                        <div className="text-right">
                          <div className="text-[11px] text-slate-400">
                            Total Attendance (from {p.total_sessions} session
                            {p.total_sessions === 1 ? "" : "s"})
                          </div>
                          <div className="text-sm font-semibold text-slate-900">
                            {p.total_attendance_duration.duration_formatted || "Unavailable"}
                          </div>
                        </div>
                      </div>

                      {p.sessions.length > 0 && (
                        <div className="mt-3 pt-3 border-t border-slate-100 space-y-1.5">
                          {p.sessions.map((s, sIdx) => (
                            <div
                              key={s.session_id || sIdx}
                              className="flex flex-wrap items-center justify-between gap-2 text-xs bg-slate-50 rounded-lg px-3 py-2"
                            >
                              <span className="text-slate-600">
                                Session {sIdx + 1}: {s.join_time_formatted || "—"} →{" "}
                                {s.leave_time_formatted || "Active / missing"}
                              </span>
                              <span className="font-medium text-slate-900">
                                {s.duration_formatted || "—"}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Invited Calendar Attendees (kept strictly separate!) */}
            {report.invited_attendees.length > 0 && (
              <div className="syntra-card p-6">
                <h2 className="text-base font-semibold text-slate-900 mb-3">
                  Invited Calendar Attendees ({report.invited_attendees.length})
                </h2>
                <p className="text-xs text-slate-500 mb-3">
                  Listed from Google Calendar separately — invitation does not imply attendance.
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                  {report.invited_attendees.map((att, i) => (
                    <div
                      key={`${att.email}-${i}`}
                      className="rounded-xl bg-slate-50 border border-slate-100 px-3 py-2 text-xs"
                    >
                      <div className="font-medium text-slate-900 truncate">
                        {att.name || att.email}
                      </div>
                      <div className="text-slate-500 truncate">{att.email}</div>
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 mt-0.5">
                        {att.status || "unknown"}
                      </div>
                    </div>
                  ))}
                </div>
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
