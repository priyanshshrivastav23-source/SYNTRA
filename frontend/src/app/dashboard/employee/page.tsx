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
import type { EmployeeDashboardData } from "@/lib/types";
import { ActivityRing } from "@/components/ActivityRing";
import { DashboardShell, type NavItem } from "@/components/DashboardShell";
import { MeetingListCard } from "@/components/MeetingListCard";

export default function EmployeeDashboardPage() {
  const router = useRouter();
  const [data, setData] = useState<EmployeeDashboardData | null>(null);
  const [section, setSection] = useState("overview");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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
        const dash = await api.getEmployeeDashboard();
        if (!active) return;
        setData(dash);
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

  const filterMeetings = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (items: EmployeeDashboardData["upcoming_meetings"]) =>
      q ? items.filter((m) => m.title.toLowerCase().includes(q)) : items;
  }, [search]);

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F6F8] text-sm text-slate-500">
        Loading your Syntra workspace…
      </div>
    );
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
                <a
                  href={nextMeeting.meeting_link}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-5 h-10 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                >
                  Open Meet link <ExternalLink className="w-3.5 h-3.5" />
                </a>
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
        <div className="syntra-card p-6">
          <h2 className="text-base font-semibold text-slate-900 mb-4">My Assigned Teams</h2>
          {data.teams.length === 0 ? (
            <div className="rounded-xl bg-slate-50 border border-dashed border-slate-200 py-10 text-center text-sm text-slate-500">
              No teams assigned yet.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {data.teams.map((team) => (
                <div key={team.team_id} className="rounded-xl border border-slate-200 p-4">
                  <div className="font-semibold text-slate-900">{team.team_name}</div>
                  {team.description && (
                    <p className="text-xs text-slate-500 mt-1">{team.description}</p>
                  )}
                  <div className="mt-3 text-xs text-slate-600 flex gap-4">
                    <span>{team.manager_ids.length} manager(s)</span>
                    <span>{team.employee_ids.length} member(s)</span>
                  </div>
                </div>
              ))}
            </div>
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
