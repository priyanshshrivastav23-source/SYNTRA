"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  CalendarDays,
  FileBarChart,
  Home,
  Settings,
  UserCheck,
  Users,
  Video,
} from "lucide-react";
import { api, getGoogleLoginUrl, roleHomePath } from "@/lib/api";
import type { ManagerDashboardData, MeetingItem, TeamOverviewItem } from "@/lib/types";
import { ActivityRing } from "@/components/ActivityRing";
import { DashboardShell, type NavItem } from "@/components/DashboardShell";
import { MeetingListCard } from "@/components/MeetingListCard";
import { TeamDetailModal } from "@/components/TeamDetailModal";
import { WorkspaceSkeleton } from "@/components/WorkspaceSkeleton";

export default function ManagerDashboardPage() {
  const router = useRouter();
  const [data, setData] = useState<ManagerDashboardData | null>(null);
  const [teamSummaries, setTeamSummaries] = useState<TeamOverviewItem[]>([]);
  const [openTeamId, setOpenTeamId] = useState<string | null>(null);
  const [section, setSection] = useState("overview");
  const [selectedTeamId, setSelectedTeamId] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [assignModal, setAssignModal] = useState<MeetingItem | null>(null);
  const [targetTeamId, setTargetTeamId] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    const [dash, sumRes] = await Promise.all([
      api.getManagerDashboard(),
      api.listTeamSummaries().catch(() => ({ teams: [] as TeamOverviewItem[] })),
    ]);
    setData(dash);
    setTeamSummaries(sumRes.teams);
    if (!targetTeamId && dash.teams.length > 0) {
      setTargetTeamId(dash.teams[0].team_id);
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
        if (me.user.role !== "manager") {
          router.replace(roleHomePath(me.user.role));
          return;
        }
        const [dash, sumRes] = await Promise.all([
          api.getManagerDashboard(),
          api.listTeamSummaries().catch(() => ({ teams: [] as TeamOverviewItem[] })),
        ]);
        if (!active) return;
        setData(dash);
        setTeamSummaries(sumRes.teams);
        if (dash.teams.length > 0) {
          setTargetTeamId(dash.teams[0].team_id);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load manager dashboard.");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [router]);

  // Keep invitation status & member counts synchronized automatically every 30s.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible" && data) {
        refresh().catch(() => {});
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [data]);

  async function handleAssignMeeting() {
    if (!assignModal || !targetTeamId) return;
    const key = assignModal.conference_record_id || assignModal.meeting_code || assignModal.meeting_id;
    if (!key) return;
    try {
      await api.assignMeetingToTeam(targetTeamId, key, data?.user.user_id);
      setNotice(`Assigned "${assignModal.title}" to team.`);
      setAssignModal(null);
      await refresh();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Assignment failed.");
    }
  }

  const filterMeetings = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (items: MeetingItem[]) =>
      items.filter((m) => {
        if (q && !m.title.toLowerCase().includes(q)) return false;
        if (selectedTeamId !== "all" && m.team_id !== selectedTeamId) return false;
        return true;
      });
  }, [search, selectedTeamId]);

  if (loading) {
    return <WorkspaceSkeleton label="Loading manager workspace" />;
  }

  if (error || !data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F6F8] p-6">
        <div className="syntra-card p-6 max-w-md w-full text-center text-sm text-red-600">
          {error || "Unable to load manager dashboard."}
        </div>
      </div>
    );
  }

  const navItems: NavItem[] = [
    { id: "overview", label: "Overview", icon: <Home className="w-4 h-4" /> },
    { id: "teams", label: "My Teams", icon: <Users className="w-4 h-4" />, badge: data.summary.assigned_teams_count },
    { id: "members", label: "Team Members", icon: <UserCheck className="w-4 h-4" />, badge: data.summary.team_members_count },
    { id: "meetings", label: "Team Meetings", icon: <CalendarDays className="w-4 h-4" />, badge: data.summary.upcoming_count },
    { id: "participants", label: "Participants", icon: <Video className="w-4 h-4" /> },
    { id: "reports", label: "Reports", icon: <FileBarChart className="w-4 h-4" />, badge: data.summary.reports_available_count },
    { id: "settings", label: "Settings", icon: <Settings className="w-4 h-4" /> },
  ];

  const totalM = data.summary.upcoming_count + data.summary.completed_count;
  const ringItems = [
    { label: "Teams", value: data.summary.assigned_teams_count, total: Math.max(data.summary.assigned_teams_count, 1), color: "#F59E0B" },
    { label: "Upcoming", value: data.summary.upcoming_count, total: Math.max(totalM, 1), color: "#06B6D4" },
    { label: "Completed", value: data.summary.completed_count, total: Math.max(totalM, 1), color: "#2563EB" },
  ];

  return (
    <DashboardShell
      role="manager"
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
        dotColor: ["#F59E0B", "#2563EB", "#06B6D4", "#10B981"][i % 4],
      }))}
      onSelectWorkspace={(id) => {
        setSelectedTeamId(id);
        setSection("meetings");
      }}
      headerRight={
        data.teams.length > 0 ? (
          <select
            value={selectedTeamId}
            onChange={(e) => setSelectedTeamId(e.target.value)}
            className="h-9 px-3 rounded-xl border border-slate-200 bg-white text-xs font-medium text-slate-700"
          >
            <option value="all">All assigned & unassigned</option>
            {data.teams.map((t) => (
              <option key={t.team_id} value={t.team_id}>
                {t.team_name}
              </option>
            ))}
          </select>
        ) : undefined
      }
    >
      {notice && (
        <div className="mb-4 rounded-xl bg-blue-50 border border-blue-200 px-4 py-2.5 text-xs text-blue-800 flex items-center justify-between">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} className="font-semibold">
            Dismiss
          </button>
        </div>
      )}

      {(!data.google_connection.connected || data.google_connection.needs_reconnect) && (
        <div className="mb-6 rounded-2xl bg-amber-50 border border-amber-200 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm text-amber-900">
            <strong>Google account not connected</strong> —{" "}
            {data.google_error || "Connect your Google account to sync team meetings."}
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
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <div className="syntra-card p-6 grid grid-cols-2 gap-4 md:col-span-2">
              {[
                { label: "Assigned Teams", value: data.summary.assigned_teams_count },
                { label: "Team Members", value: data.summary.team_members_count },
                { label: "Upcoming Meetings", value: data.summary.upcoming_count },
                { label: "Completed Reports", value: data.summary.reports_available_count },
              ].map((stat) => (
                <div key={stat.label} className="rounded-xl bg-slate-50 border border-slate-100 p-4">
                  <div className="text-xs font-medium text-slate-500">{stat.label}</div>
                  <div className="text-3xl font-semibold text-slate-900 mt-1 tabular-nums">
                    {stat.value}
                  </div>
                </div>
              ))}
            </div>

            <div className="syntra-card p-6 flex items-center justify-center">
              <ActivityRing items={ringItems} />
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <MeetingListCard
              title="Upcoming Team Meetings"
              items={filterMeetings(data.upcoming_meetings)}
              emptyMessage="No upcoming meetings."
              showTeamBadge
              onAssignTeam={data.teams.length > 0 ? (m) => setAssignModal(m) : undefined}
            />
            <MeetingListCard
              title="Completed Team Meetings"
              items={filterMeetings(data.completed_meetings)}
              emptyMessage="No completed meetings available."
              showTeamBadge
              onAssignTeam={data.teams.length > 0 ? (m) => setAssignModal(m) : undefined}
            />
          </div>
        </div>
      )}

      {section === "teams" && (
        <div className="space-y-4">
          <h2 className="text-base font-semibold text-slate-900">My Assigned Teams</h2>
          {teamSummaries.length === 0 ? (
            <div className="syntra-card p-10 text-center text-sm text-slate-500">
              No teams assigned yet.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {teamSummaries.map((t) => {
                const stats = t.invitation_stats;
                return (
                  <button
                    key={t.team_id}
                    type="button"
                    onClick={() => setOpenTeamId(t.team_id)}
                    className="syntra-card p-5 text-left hover:border-blue-300 transition-colors space-y-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="text-base font-semibold text-slate-900">{t.team_name}</div>
                        <p className="text-xs text-slate-500 mt-0.5">{t.description || "No description"}</p>
                      </div>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 shrink-0">
                        Manage & Invite
                      </span>
                    </div>
                    <div className="text-xs text-slate-600 space-y-0.5">
                      <div>
                        <strong className="text-slate-800">Reporting Manager:</strong>{" "}
                        {t.reporting_manager?.name || "Unassigned"}
                      </div>
                      <div>
                        <strong className="text-slate-800">SPOC:</strong>{" "}
                        {t.spoc?.name || "Not assigned"}
                      </div>
                    </div>
                    <div className="grid grid-cols-3 gap-2 text-center pt-2 border-t border-slate-100 text-xs">
                      <div>
                        <div className="font-semibold text-slate-900 tabular-nums">{t.active_members_count ?? t.employees.length}</div>
                        <div className="text-[10px] text-slate-400">Active</div>
                      </div>
                      <div>
                        <div className="font-semibold text-emerald-700 tabular-nums">{stats?.accepted_count ?? 0}</div>
                        <div className="text-[10px] text-slate-400">Accepted</div>
                      </div>
                      <div>
                        <div className="font-semibold text-amber-700 tabular-nums">{stats?.pending_count ?? 0}</div>
                        <div className="text-[10px] text-slate-400">Pending</div>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {section === "members" && (
        <div className="syntra-card p-6">
          <h2 className="text-base font-semibold text-slate-900 mb-4">Team Members</h2>
          {data.team_members.length === 0 ? (
            <p className="text-sm text-slate-500 py-6 text-center">No employees assigned to your teams yet.</p>
          ) : (
            <div className="divide-y divide-slate-100">
              {data.team_members.map((m) => (
                <div key={m.user_id} className="py-3 flex items-center justify-between gap-3">
                  <div>
                    <div className="text-sm font-medium text-slate-900">{m.name}</div>
                    <div className="text-xs text-slate-500">{m.google_email}</div>
                  </div>
                  <span
                    className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full ${
                      m.google_connection?.connected
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-slate-100 text-slate-500"
                    }`}
                  >
                    {m.google_connection?.connected ? "Google connected" : "Not connected"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {section === "meetings" && (
        <div className="space-y-5">
          <MeetingListCard
            title="Upcoming Meetings"
            items={filterMeetings(data.upcoming_meetings)}
            emptyMessage="No upcoming meetings."
            showTeamBadge
            onAssignTeam={data.teams.length > 0 ? (m) => setAssignModal(m) : undefined}
          />
          <MeetingListCard
            title="Completed Meetings"
            items={filterMeetings(data.completed_meetings)}
            emptyMessage="No completed meetings available."
            showTeamBadge
            onAssignTeam={data.teams.length > 0 ? (m) => setAssignModal(m) : undefined}
          />
        </div>
      )}

      {(section === "participants" || section === "reports") && (
        <MeetingListCard
          title="Completed Meetings & Participant Reports"
          items={filterMeetings(data.completed_meetings)}
          emptyMessage="Meeting report unavailable."
          showTeamBadge
        />
      )}

      {section === "settings" && (
        <div className="syntra-card p-6 max-w-xl space-y-4">
          <h2 className="text-base font-semibold text-slate-900">Manager Settings</h2>
          <div className="text-sm space-y-2 text-slate-600">
            <div><strong className="text-slate-900">Name:</strong> {data.user.name}</div>
            <div><strong className="text-slate-900">Email:</strong> {data.user.google_email}</div>
            <div><strong className="text-slate-900">Google status:</strong> {data.google_connection.status}</div>
          </div>
          <a
            href={getGoogleLoginUrl()}
            className="inline-flex h-10 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold items-center"
          >
            Reconnect Google Account
          </a>
        </div>
      )}

      {openTeamId && (() => {
        const activeTeam = teamSummaries.find((t) => t.team_id === openTeamId);
        return activeTeam ? (
          <TeamDetailModal
            team={activeTeam}
            isAdmin={false}
            onClose={() => setOpenTeamId(null)}
            onUpdated={async (msg) => {
              if (msg) setNotice(msg);
              await refresh();
            }}
          />
        ) : null;
      })()}

      {/* Assign Meeting to Team Modal */}
      {assignModal && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="syntra-card p-6 max-w-sm w-full space-y-4">
            <h3 className="text-base font-semibold text-slate-900">Assign meeting to team</h3>
            <p className="text-xs text-slate-500">{assignModal.title}</p>
            <select
              value={targetTeamId}
              onChange={(e) => setTargetTeamId(e.target.value)}
              className="w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
            >
              {data.teams.map((t) => (
                <option key={t.team_id} value={t.team_id}>
                  {t.team_name}
                </option>
              ))}
            </select>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAssignModal(null)}
                className="h-9 px-3 rounded-xl border border-slate-200 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleAssignMeeting}
                className="h-9 px-4 rounded-xl bg-blue-600 text-white text-xs font-semibold"
              >
                Assign
              </button>
            </div>
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
