"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  CalendarClock,
  CalendarDays,
  CheckCircle2,
  ExternalLink,
  FileBarChart,
  Home,
  Settings,
  Users,
  Video,
} from "lucide-react";
import { api, formatSecondsClock, getGoogleLoginUrl, roleHomePath } from "@/lib/api";
import type { EmployeeDashboardData, TeamOverviewItem } from "@/lib/types";
import { ActivityRing } from "@/components/ActivityRing";
import { DashboardShell, type NavItem } from "@/components/DashboardShell";
import { useLiveTranscription } from "@/components/LiveTranscriptionContext";
import { MeetingConsentModal } from "@/components/MeetingConsentModal";
import { MeetingListCard } from "@/components/MeetingListCard";
import { WorkspaceSkeleton } from "@/components/WorkspaceSkeleton";

export default function EmployeeDashboardPage() {
  const router = useRouter();
  const [data, setData] = useState<EmployeeDashboardData | null>(null);
  const [teamOverview, setTeamOverview] = useState<TeamOverviewItem[]>([]);
  const [teamLoading, setTeamLoading] = useState(true);
  const [teamError, setTeamError] = useState<string | null>(null);
  const [section, setSection] = useState("overview");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [consentOpen, setConsentOpen] = useState(false);
  const { startMeetingTranscription } = useLiveTranscription();

  async function loadTeamOverview() {
    setTeamLoading(true);
    setTeamError(null);
    try {
      const ov = await api.getMyTeamOverview();
      setTeamOverview(ov.teams);
    } catch (err) {
      setTeamError(err instanceof Error ? err.message : "Failed to load team details.");
    } finally {
      setTeamLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await api.authMe();
        if (!active) return;
        if (!me.registered || me.status !== "active" || !me.user) {
          router.replace("/onboarding");
          return;
        }
        if (me.user.role === "admin" || me.user.role === "manager") {
          // Employee dashboard is allowed for employees; admins/managers go to their own workspace by default
        }
        const [dash, ovResult] = await Promise.allSettled([
          api.getEmployeeDashboard(),
          api.getMyTeamOverview(),
        ]);
        if (!active) return;
        if (dash.status === "rejected") {
          throw dash.reason;
        }
        setData(dash.value);
        if (ovResult.status === "fulfilled") {
          setTeamOverview(ovResult.value.teams);
          setTeamError(null);
        } else {
          setTeamError(
            ovResult.reason instanceof Error
              ? ovResult.reason.message
              : "Failed to load team details."
          );
        }
        setTeamLoading(false);
      } catch (err) {
        if (!active) return;
        const msg = err instanceof Error ? err.message : "Failed to load dashboard.";
        if (msg.toLowerCase().includes("not authenticated") || msg.toLowerCase().includes("authentication")) {
          router.replace("/login");
          return;
        }
        setError(msg);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [router]);

  useEffect(() => {
    const onReportReady = () => {
      api
        .getEmployeeDashboard()
        .then((dash) => setData(dash))
        .catch(() => undefined);
    };
    window.addEventListener("syntra:report-ready", onReportReady);
    return () => window.removeEventListener("syntra:report-ready", onReportReady);
  }, []);

  const filterMeetings = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (items: EmployeeDashboardData["upcoming_meetings"]) =>
      q ? items.filter((m) => m.title.toLowerCase().includes(q)) : items;
  }, [search]);

  if (loading) {
    return <WorkspaceSkeleton label="Loading your Syntra workspace" />;
  }

  if (error || !data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F6F8] p-6">
        <div className="syntra-card p-6 max-w-md w-full text-center">
          <p className="text-sm text-red-600">{error || "Unable to load dashboard."}</p>
          <button
            type="button"
            onClick={() => router.replace("/login")}
            className="mt-4 h-9 px-4 rounded-xl bg-slate-900 text-white text-xs font-medium"
          >
            Back to sign in
          </button>
        </div>
      </div>
    );
  }

  const navItems: NavItem[] = [
    { id: "overview", label: "Overview", icon: <Home className="w-4 h-4" /> },
    { id: "team", label: "My Team", icon: <Users className="w-4 h-4" />, badge: data.summary.assigned_teams_count },
    { id: "meetings", label: "My Meetings", icon: <CalendarDays className="w-4 h-4" />, badge: data.summary.upcoming_count },
    { id: "attendance", label: "My Attendance", icon: <CheckCircle2 className="w-4 h-4" /> },
    { id: "reports", label: "Reports", icon: <FileBarChart className="w-4 h-4" />, badge: data.summary.completed_count },
    { id: "settings", label: "Settings", icon: <Settings className="w-4 h-4" /> },
  ];

  const totalMeetings = data.summary.upcoming_count + data.summary.completed_count;
  const ringItems = [
    { label: "Upcoming", value: data.summary.upcoming_count, total: Math.max(totalMeetings, 1), color: "#F59E0B" },
    { label: "Tomorrow", value: data.summary.tomorrow_count, total: Math.max(data.summary.upcoming_count, 1), color: "#06B6D4" },
    { label: "Completed", value: data.summary.completed_count, total: Math.max(totalMeetings, 1), color: "#2563EB" },
  ];

  const nextMeeting = data.next_upcoming_meeting;
  const lastAttended = data.last_attended_meeting;

  return (
    <DashboardShell
      role={data.user.role}
      user={data.user}
      organization={data.organization}
      navItems={navItems}
      activeSection={section}
      onSelectSection={setSection}
      searchQuery={search}
      onSearchChange={setSearch}
      workspaceLinks={data.teams.map((t, i) => ({
        id: t.team_id,
        label: t.team_name,
        dotColor: ["#2563EB", "#06B6D4", "#F59E0B", "#10B981"][i % 4],
      }))}
      onSelectWorkspace={() => setSection("team")}
      headerRight={
        data.user.role !== "employee" ? (
          <Link
            href={roleHomePath(data.user.role)}
            className="text-xs font-medium text-blue-600 hover:underline"
          >
            Switch to {data.user.role} dashboard →
          </Link>
        ) : undefined
      }
    >
      {(!data.google_connection.connected || data.google_connection.needs_reconnect) && (
        <div className="mb-6 rounded-2xl bg-amber-50 border border-amber-200 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm text-amber-900">
            <strong>
              {data.google_connection.connected
                ? "Reconnect Google account"
                : "Google account not connected"}
            </strong>{" "}
            — {data.google_error || "Connect Google Calendar and Meet read permissions to view real meetings."}
          </div>
          <a
            href={getGoogleLoginUrl()}
            className="h-9 px-4 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold inline-flex items-center"
          >
            Connect Google
          </a>
        </div>
      )}

      {section === "overview" && (
        <div className="space-y-6">
          {/* Bento top row matching reference dashboard */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Next Upcoming Meeting */}
            <div className="lg:col-span-4 syntra-card p-6 flex flex-col justify-between">
              <div>
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">
                  <CalendarClock className="w-4 h-4 text-blue-600" />
                  Next Upcoming Meeting
                </div>
                {nextMeeting ? (
                  <>
                    <h2 className="text-xl font-semibold text-slate-900 leading-snug">
                      {nextMeeting.title}
                    </h2>
                    <div className="mt-2 text-sm text-slate-600">
                      {nextMeeting.scheduled_start_time_formatted || nextMeeting.date || "Scheduled"}
                    </div>
                    {nextMeeting.scheduled_end_time_formatted && (
                      <div className="text-xs text-slate-400 mt-0.5">
                        Ends {nextMeeting.scheduled_end_time_formatted}
                      </div>
                    )}
                  </>
                ) : (
                  <p className="text-sm text-slate-500 py-4">No upcoming meetings.</p>
                )}
              </div>

              {nextMeeting?.meeting_link && (
                <>
                  <button
                    type="button"
                    onClick={() => setConsentOpen(true)}
                    className="mt-5 h-10 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                  >
                    Join Meeting <ExternalLink className="w-3.5 h-3.5" />
                  </button>
                  {consentOpen && (
                    <MeetingConsentModal
                      meeting={nextMeeting}
                      onClose={() => setConsentOpen(false)}
                      onJoinWithTranscription={(opts) =>
                        startMeetingTranscription(nextMeeting, opts)
                      }
                      onJoinWithoutTranscription={() => {
                        if (nextMeeting.meeting_link) {
                          window.open(nextMeeting.meeting_link, "_blank", "noopener,noreferrer");
                        }
                      }}
                    />
                  )}
                </>
              )}
            </div>

            {/* Last Attended Duration Clock */}
            <div className="lg:col-span-4 syntra-card p-6 flex flex-col justify-between">
              <div className="flex items-center justify-between">
                <span className="text-[14px] font-semibold text-slate-900">
                  Last attended meeting
                </span>
                <Video className="w-4 h-4 text-slate-400" />
              </div>

              <div className="my-5 text-center">
                <div className="text-[38px] font-semibold tracking-tight text-slate-950 tabular-nums">
                  {formatSecondsClock(lastAttended?.duration_seconds)}
                </div>
                <div className="text-xs text-slate-500 mt-1">
                  {lastAttended
                    ? lastAttended.title
                    : data.last_attended_note || "No attended meeting matched yet."}
                </div>
              </div>

              {lastAttended?.conference_record_id ? (
                <Link
                  href={`/meetings/${encodeURIComponent(lastAttended.conference_record_id)}`}
                  className="h-9 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium inline-flex items-center justify-center"
                >
                  View attendance report
                </Link>
              ) : (
                <div className="h-9 rounded-xl bg-slate-50 border border-slate-100 text-[11px] text-slate-400 flex items-center justify-center">
                  Matched only when your participant record is verified
                </div>
              )}
            </div>

            {/* Activity Ring */}
            <div className="lg:col-span-4 syntra-card p-6 flex flex-col justify-between">
              <div className="flex items-center justify-between mb-4">
                <span className="text-[14px] font-semibold text-slate-900">Activity</span>
                <span className="text-[11px] font-medium text-blue-600">Real counts</span>
              </div>
              <ActivityRing items={ringItems} />
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <MeetingListCard
              title="Tomorrow's Meetings (IST)"
              items={filterMeetings(data.tomorrow_meetings)}
              emptyMessage="No meetings scheduled for tomorrow."
            />
            <MeetingListCard
              title="Recent Completed Meetings"
              items={filterMeetings(data.completed_meetings.slice(0, 6))}
              emptyMessage="No completed meetings available."
            />
          </div>
        </div>
      )}

      {section === "team" && (
        <div className="space-y-5">
          {teamLoading ? (
            <div className="syntra-card p-8 text-center text-sm text-slate-500">
              Loading your team details…
            </div>
          ) : teamError ? (
            <div className="syntra-card p-6 border border-red-200 bg-red-50/50 flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-red-700">{teamError}</p>
              <button
                type="button"
                onClick={loadTeamOverview}
                className="h-9 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium"
              >
                Retry
              </button>
            </div>
          ) : teamOverview.length === 0 ? (
            <div className="syntra-card p-10 text-center text-sm text-slate-500">
              No teams assigned yet.
            </div>
          ) : (
            teamOverview.map((team) => (
              <div key={team.team_id} className="syntra-card p-6 space-y-6">
                <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-blue-600">
                      Assigned Team
                    </div>
                    <h2 className="text-xl font-semibold text-slate-900 mt-0.5">
                      {team.team_name}
                    </h2>
                    {team.description && (
                      <p className="text-sm text-slate-500 mt-1">{team.description}</p>
                    )}
                  </div>
                  <span className="px-3 py-1 rounded-full bg-slate-100 text-xs font-semibold text-slate-700">
                    {team.total_members} member{team.total_members === 1 ? "" : "s"}
                  </span>
                </div>

                {/* Reporting Manager & SPOC */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
                      Reporting Manager
                    </h3>
                    {team.reporting_manager ? (
                      <div className="rounded-xl bg-amber-50/50 border border-amber-200/70 p-4 flex items-center gap-3">
                        {team.reporting_manager.picture ? (
                          <img
                            src={team.reporting_manager.picture}
                            alt={team.reporting_manager.name}
                            className="h-10 w-10 rounded-full object-cover border border-amber-200"
                          />
                        ) : (
                          <span className="h-10 w-10 rounded-full bg-amber-600 text-white text-xs font-semibold flex items-center justify-center shrink-0">
                            {(team.reporting_manager.name || "M").slice(0, 2).toUpperCase()}
                          </span>
                        )}
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-semibold text-slate-900 truncate">
                              {team.reporting_manager.name}
                            </span>
                            <span className="px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 text-[10px] font-semibold shrink-0">
                              Reporting Manager
                            </span>
                          </div>
                          <div className="text-xs text-slate-600 truncate">
                            {team.reporting_manager.google_email}
                          </div>
                        </div>
                      </div>
                    ) : (
                      <p className="text-xs text-slate-500">No Reporting Manager assigned yet.</p>
                    )}
                  </div>

                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
                      SPOC (Single Point of Contact)
                    </h3>
                    {team.spoc ? (
                      <div className="rounded-xl bg-cyan-50/50 border border-cyan-200/70 p-4 flex items-center gap-3">
                        {team.spoc.picture ? (
                          <img
                            src={team.spoc.picture}
                            alt={team.spoc.name}
                            className="h-10 w-10 rounded-full object-cover border border-cyan-200"
                          />
                        ) : (
                          <span className="h-10 w-10 rounded-full bg-cyan-600 text-white text-xs font-semibold flex items-center justify-center shrink-0">
                            {(team.spoc.name || "S").slice(0, 2).toUpperCase()}
                          </span>
                        )}
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-slate-900 truncate">
                            {team.spoc.name}
                          </div>
                          <div className="text-xs text-slate-600 truncate">
                            {team.spoc.google_email}
                          </div>
                          {(team.spoc.designation || team.spoc_designation) && (
                            <div className="text-[11px] text-cyan-800 truncate">
                              {team.spoc.designation || team.spoc_designation}
                            </div>
                          )}
                        </div>
                      </div>
                    ) : (
                      <p className="text-xs text-slate-500">No SPOC assigned yet.</p>
                    )}
                  </div>
                </div>

                {/* Team Members Roster */}
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
                    Team Members ({team.employees.length})
                  </h3>
                  {team.employees.length === 0 ? (
                    <p className="text-xs text-slate-500">No teammates have joined this team yet.</p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                      {team.employees.map((emp) => (
                        <div
                          key={emp.user_id}
                          className="rounded-xl border border-slate-200 p-3.5 flex items-center gap-3"
                        >
                          {emp.picture ? (
                            <img
                              src={emp.picture}
                              alt={emp.name}
                              className="h-9 w-9 rounded-full object-cover border border-slate-200"
                            />
                          ) : (
                            <span className="h-9 w-9 rounded-full bg-slate-900 text-white text-[11px] font-semibold flex items-center justify-center shrink-0">
                              {(emp.name || "E").slice(0, 2).toUpperCase()}
                            </span>
                          )}
                          <div className="min-w-0">
                            <div className="text-xs font-semibold text-slate-900 truncate">
                              {emp.name}
                              {emp.user_id === data.user.user_id && (
                                <span className="ml-1.5 text-[10px] text-blue-600">(You)</span>
                              )}
                            </div>
                            <div className="text-[11px] text-slate-500 truncate">
                              {emp.google_email}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {section === "meetings" && (
        <div className="space-y-5">
          <MeetingListCard
            title="Upcoming Calendar Meetings"
            items={filterMeetings(data.upcoming_meetings)}
            emptyMessage="No upcoming meetings."
            showTeamBadge
          />
          <MeetingListCard
            title="Tomorrow's Meetings (IST)"
            items={filterMeetings(data.tomorrow_meetings)}
            emptyMessage="No meetings scheduled for tomorrow."
            showTeamBadge
          />
        </div>
      )}

      {section === "attendance" && (
        <div className="space-y-5">
          <div className="syntra-card p-6">
            <h2 className="text-base font-semibold text-slate-900 mb-2">
              Last Attended Meeting
            </h2>
            {lastAttended ? (
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-4 mt-4 text-sm">
                <div>
                  <div className="text-xs text-slate-400">Title</div>
                  <div className="font-semibold text-slate-900 mt-0.5">{lastAttended.title}</div>
                </div>
                <div>
                  <div className="text-xs text-slate-400">Actual Start (IST)</div>
                  <div className="text-slate-800 mt-0.5">
                    {lastAttended.actual_start_time_formatted || "—"}
                  </div>
                </div>
                <div>
                  <div className="text-xs text-slate-400">Duration</div>
                  <div className="text-slate-800 mt-0.5">
                    {lastAttended.duration_formatted || "—"}
                  </div>
                </div>
                <div>
                  <div className="text-xs text-slate-400">Participants</div>
                  <div className="text-slate-800 mt-0.5">
                    {lastAttended.participant_count ?? "Unavailable"}
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-sm text-slate-500 mt-2">
                {data.last_attended_note || "No attended meeting matched yet."}
              </p>
            )}
          </div>

          <MeetingListCard
            title="Completed Meetings You Attended"
            items={filterMeetings(
              data.completed_meetings.filter((m) => m.attended_by_current_user)
            )}
            emptyMessage="No completed meetings could be reliably matched to your participant record."
          />
        </div>
      )}

      {section === "reports" && (
        <MeetingListCard
          title="Available Meeting Reports"
          items={filterMeetings(data.completed_meetings)}
          emptyMessage="Meeting report unavailable."
          showTeamBadge
        />
      )}

      {section === "settings" && (
        <div className="syntra-card p-6 max-w-xl space-y-4">
          <h2 className="text-base font-semibold text-slate-900">Account & Google Connection</h2>
          <div className="text-sm space-y-2 text-slate-600">
            <div><strong className="text-slate-900">Name:</strong> {data.user.name}</div>
            <div><strong className="text-slate-900">Email:</strong> {data.user.google_email}</div>
            <div><strong className="text-slate-900">Role:</strong> {data.user.role}</div>
            <div>
              <strong className="text-slate-900">Google status:</strong>{" "}
              {data.google_connection.status}
            </div>
          </div>
          <a
            href={getGoogleLoginUrl()}
            className="inline-flex h-10 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold items-center"
          >
            Reconnect Google Account
          </a>
        </div>
      )}
    </DashboardShell>
  );
}
