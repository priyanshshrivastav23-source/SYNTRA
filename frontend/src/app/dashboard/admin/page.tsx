"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  CalendarDays,
  Copy,
  Eye,
  Home,
  Inbox,
  Settings,
  Shield,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { api, getGoogleLoginUrl, roleHomePath } from "@/lib/api";
import type {
  AccessRequestItem,
  AdminDashboardData,
  InvitationItem,
  Role,
} from "@/lib/types";
import { ActivityRing } from "@/components/ActivityRing";
import { DashboardShell, type NavItem } from "@/components/DashboardShell";
import { MeetingListCard } from "@/components/MeetingListCard";

function formatShortDate(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("en-IN", {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZone: "Asia/Kolkata",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export default function AdminDashboardPage() {
  const router = useRouter();
  const [data, setData] = useState<AdminDashboardData | null>(null);
  const [section, setSection] = useState("overview");
  const [reqTab, setReqTab] = useState<"pending" | "approved" | "rejected" | "invites">("pending");
  const [search, setSearch] = useState("");
  const [filterManager, setFilterManager] = useState("");
  const [filterTeam, setFilterTeam] = useState("");
  const [filterStatus, setFilterStatus] = useState("");
  const [filterDate, setFilterDate] = useState("");
  const [notice, setNotice] = useState<{ kind: "info" | "error"; text: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Forms
  const [newTeamName, setNewTeamName] = useState("");
  const [newTeamDesc, setNewTeamDesc] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("employee");
  const [orgName, setOrgName] = useState("");

  // Requests & Invitations
  const [accessRequests, setAccessRequests] = useState<AccessRequestItem[]>([]);
  const [invitations, setInvitations] = useState<InvitationItem[]>([]);
  const [selectedReq, setSelectedReq] = useState<AccessRequestItem | null>(null);
  const [reviewRole, setReviewRole] = useState<"manager" | "employee">("employee");
  const [reviewTeamId, setReviewTeamId] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [processingReq, setProcessingReq] = useState(false);

  const [codeRole, setCodeRole] = useState<"manager" | "employee">("employee");
  const [codeEmail, setCodeEmail] = useState("");
  const [codeTeamId, setCodeTeamId] = useState("");
  const [codeMaxUses, setCodeMaxUses] = useState(1);

  async function loadDashboard(filters?: {
    manager_id?: string;
    team_id?: string;
    status?: string;
    date?: string;
  }) {
    const [dash, reqsRes, invsRes] = await Promise.all([
      api.getAdminDashboard(filters),
      api.listAccessRequests(),
      api.listInvitations(),
    ]);
    setData(dash);
    setOrgName(dash.organization?.organization_name || "");
    setAccessRequests(reqsRes.access_requests);
    setInvitations(invsRes.invitations);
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
        if (me.user.role !== "admin") {
          router.replace(roleHomePath(me.user.role));
          return;
        }
        await loadDashboard();
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load admin dashboard.");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [router]);

  function openRequestDetail(req: AccessRequestItem) {
    setSelectedReq(req);
    setReviewRole(req.requested_role);
    setReviewTeamId("");
    setRejectReason("");
  }

  async function applyFilters() {
    await loadDashboard({
      manager_id: filterManager || undefined,
      team_id: filterTeam || undefined,
      status: filterStatus || undefined,
      date: filterDate || undefined,
    });
  }

  async function handleCreateTeam(e: React.FormEvent) {
    e.preventDefault();
    if (!newTeamName.trim()) return;
    try {
      await api.createTeam(newTeamName.trim(), newTeamDesc.trim());
      setNewTeamName("");
      setNewTeamDesc("");
      setNotice({ kind: "info", text: "Team created." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to create team." });
    }
  }

  async function handleInviteUser(e: React.FormEvent) {
    e.preventDefault();
    if (!inviteEmail.trim() || !inviteName.trim()) return;
    try {
      await api.inviteUser({
        google_email: inviteEmail.trim(),
        name: inviteName.trim(),
        role: inviteRole,
      });
      setInviteEmail("");
      setInviteName("");
      setNotice({ kind: "info", text: "User invited." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to invite user." });
    }
  }

  async function handleRoleChange(userId: string, newRole: Role) {
    try {
      await api.updateUserRole(userId, newRole);
      setNotice({ kind: "info", text: "User role updated." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to update role." });
    }
  }

  async function handleAssignMember(teamId: string, userId: string, role: Role) {
    try {
      if (role === "manager") {
        await api.assignManager(teamId, userId);
      } else {
        await api.assignEmployee(teamId, userId);
      }
      setNotice({ kind: "info", text: "Team assignment updated." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Assignment failed." });
    }
  }

  async function handleRemoveMember(teamId: string, userId: string, role: Role) {
    try {
      if (role === "manager") {
        await api.removeManager(teamId, userId);
      } else {
        await api.removeEmployee(teamId, userId);
      }
      setNotice({ kind: "info", text: "Removed from team." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Removal failed." });
    }
  }

  async function handleSaveOrg(e: React.FormEvent) {
    e.preventDefault();
    if (!orgName.trim()) return;
    try {
      await api.updateOrganization(orgName.trim());
      setNotice({ kind: "info", text: "Organization updated." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Update failed." });
    }
  }

  async function handleApproveRequest(req: AccessRequestItem, role: "manager" | "employee", teamId: string) {
    setProcessingReq(true);
    try {
      await api.approveAccessRequest(req.request_id, {
        role,
        team_ids: teamId ? [teamId] : [],
      });
      setNotice({ kind: "info", text: `Approved ${req.full_name} as ${role}.` });
      setSelectedReq(null);
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Approval failed." });
    } finally {
      setProcessingReq(false);
    }
  }

  async function handleRejectRequest(req: AccessRequestItem, reason: string) {
    setProcessingReq(true);
    try {
      await api.rejectAccessRequest(req.request_id, reason || "Declined by organization Admin.");
      setNotice({ kind: "info", text: `Rejected request from ${req.full_name}.` });
      setSelectedReq(null);
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Rejection failed." });
    } finally {
      setProcessingReq(false);
    }
  }

  async function handleCreateInviteCode(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await api.createInvitation({
        role: codeRole,
        email: codeEmail.trim() || undefined,
        team_id: codeTeamId || undefined,
        max_uses: codeMaxUses,
      });
      setCodeEmail("");
      setCodeTeamId("");
      setCodeMaxUses(1);
      setNotice({ kind: "info", text: `Created invitation code: ${res.invitation.code}` });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to create invitation code." });
    }
  }

  async function handleRevokeInviteCode(invitationId: string) {
    try {
      await api.revokeInvitation(invitationId);
      setNotice({ kind: "info", text: "Invitation code revoked." });
      await loadDashboard();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof Error ? err.message : "Failed to revoke invitation." });
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F6F8] text-sm text-slate-500">
        Loading admin workspace…
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F5F6F8] p-6">
        <div className="syntra-card p-6 max-w-md w-full text-center text-sm text-red-600">
          {error || "Unable to load admin dashboard."}
        </div>
      </div>
    );
  }

  const pendingReqs = accessRequests.filter((r) => r.status === "pending");
  const approvedReqs = accessRequests.filter((r) => r.status === "approved");
  const rejectedReqs = accessRequests.filter((r) => r.status === "rejected");
  const activeTabReqs =
    reqTab === "pending" ? pendingReqs : reqTab === "approved" ? approvedReqs : rejectedReqs;

  // Clean 7-item Microsoft Teams-inspired navigation
  const navItems: NavItem[] = [
    { id: "overview", label: "Overview", icon: <Home className="w-4 h-4" /> },
    { id: "requests", label: "Requests", icon: <Inbox className="w-4 h-4" />, badge: pendingReqs.length },
    { id: "teams", label: "Teams", icon: <Users className="w-4 h-4" />, badge: data.summary.total_teams },
    { id: "managers", label: "Managers", icon: <Shield className="w-4 h-4" />, badge: data.summary.total_managers },
    { id: "employees", label: "Employees", icon: <UserCheck className="w-4 h-4" />, badge: data.summary.total_employees },
    { id: "meetings", label: "Meetings", icon: <CalendarDays className="w-4 h-4" />, badge: data.summary.upcoming_count + data.summary.completed_count },
    { id: "settings", label: "Settings", icon: <Settings className="w-4 h-4" /> },
  ];

  const q = search.trim().toLowerCase();
  const visibleUpcoming = q
    ? data.upcoming_meetings.filter((m) => m.title.toLowerCase().includes(q))
    : data.upcoming_meetings;
  const visibleCompleted = q
    ? data.completed_meetings.filter((m) => m.title.toLowerCase().includes(q))
    : data.completed_meetings;

  const totalAccounts = Math.max(data.account_statuses.length, 1);
  const totalMeetings = Math.max(data.summary.upcoming_count + data.summary.completed_count, 1);

  return (
    <DashboardShell
      role="admin"
      user={data.user}
      organization={data.organization}
      navItems={navItems}
      activeSection={section}
      onSelectSection={setSection}
      searchQuery={search}
      onSearchChange={setSearch}
      primaryAction={{ label: "New Team", onClick: () => setSection("teams") }}
      workspaceLinks={data.teams.map((t, i) => ({
        id: t.team_id,
        label: t.team_name,
        dotColor: ["#2563EB", "#06B6D4", "#F59E0B", "#10B981"][i % 4],
      }))}
      onSelectWorkspace={(id) => {
        setFilterTeam(id);
        setSection("meetings");
      }}
    >
      {notice && (
        <div
          className={`mb-4 rounded-xl border px-4 py-2.5 text-xs flex items-center justify-between ${
            notice.kind === "error"
              ? "bg-red-50 border-red-200 text-red-700"
              : "bg-blue-50 border-blue-200 text-blue-800"
          }`}
        >
          <span>{notice.text}</span>
          <button type="button" onClick={() => setNotice(null)} className="font-semibold">
            Dismiss
          </button>
        </div>
      )}

      {/* OVERVIEW */}
      {section === "overview" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="lg:col-span-8 grid grid-cols-2 sm:grid-cols-3 gap-4">
              <button
                type="button"
                onClick={() => {
                  setReqTab("pending");
                  setSection("requests");
                }}
                className="syntra-card p-5 text-left hover:border-blue-300 transition-colors"
              >
                <div className="text-xs font-medium text-slate-500">Pending Requests</div>
                <div className="text-3xl font-semibold text-slate-900 mt-1.5 tabular-nums">
                  {pendingReqs.length}
                </div>
              </button>
              {[
                { label: "Teams", value: data.summary.total_teams, target: "teams" },
                { label: "Managers", value: data.summary.total_managers, target: "managers" },
                { label: "Employees", value: data.summary.total_employees, target: "employees" },
                { label: "Upcoming Meetings", value: data.summary.upcoming_count, target: "meetings" },
                { label: "Completed Meetings", value: data.summary.completed_count, target: "meetings" },
              ].map((stat) => (
                <button
                  key={stat.label}
                  type="button"
                  onClick={() => setSection(stat.target)}
                  className="syntra-card p-5 text-left hover:border-slate-300 transition-colors"
                >
                  <div className="text-xs font-medium text-slate-500">{stat.label}</div>
                  <div className="text-3xl font-semibold text-slate-900 mt-1.5 tabular-nums">
                    {stat.value}
                  </div>
                </button>
              ))}
            </div>

            <div className="lg:col-span-4 syntra-card p-6 flex flex-col justify-center">
              <div className="text-sm font-semibold text-slate-900 mb-4">Organization Activity</div>
              <ActivityRing
                items={[
                  { label: "Google Linked", value: data.summary.connected_accounts_count, total: totalAccounts, color: "#F59E0B" },
                  { label: "Upcoming", value: data.summary.upcoming_count, total: totalMeetings, color: "#06B6D4" },
                  { label: "Completed", value: data.summary.completed_count, total: totalMeetings, color: "#2563EB" },
                ]}
              />
            </div>
          </div>

          <div className="syntra-card p-5">
            <h2 className="text-sm font-semibold text-slate-900 mb-3">
              Google Account Connection Status
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {data.account_statuses.map((acct) => (
                <div
                  key={acct.user_id}
                  className="rounded-xl border border-slate-200/80 p-3.5 flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-900 truncate">
                      {acct.name || acct.google_email}
                    </div>
                    <div className="text-[11px] text-slate-500 capitalize">{acct.role}</div>
                  </div>
                  <span
                    className={`shrink-0 text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                      acct.google_connection.connected && !acct.google_connection.needs_reconnect
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-amber-50 text-amber-700"
                    }`}
                  >
                    {acct.google_connection.connected
                      ? acct.google_connection.needs_reconnect
                        ? "Reconnect"
                        : "Connected"
                      : "Not connected"}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <MeetingListCard
              title="Upcoming Meetings"
              items={visibleUpcoming.slice(0, 6)}
              emptyMessage="No upcoming meetings."
              showOwner
              showTeamBadge
            />
            <MeetingListCard
              title="Completed Meetings"
              items={visibleCompleted.slice(0, 6)}
              emptyMessage="No completed meetings available."
              showOwner
              showTeamBadge
            />
          </div>
        </div>
      )}

      {/* REQUESTS (Unified center: Pending / Approved / Rejected / Invitations) */}
      {section === "requests" && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="inline-flex p-1 rounded-xl bg-white border border-slate-200/80 gap-1 text-xs font-semibold">
              {[
                { id: "pending", label: `Pending (${pendingReqs.length})` },
                { id: "approved", label: `Approved (${approvedReqs.length})` },
                { id: "rejected", label: `Rejected (${rejectedReqs.length})` },
                { id: "invites", label: `Invite Codes (${invitations.filter((i) => i.status === "active").length})` },
              ].map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setReqTab(t.id as typeof reqTab)}
                  className={`h-8 px-3.5 rounded-lg transition-colors ${
                    reqTab === t.id
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>

          {reqTab !== "invites" ? (
            <div className="syntra-card overflow-hidden">
              {activeTabReqs.length === 0 ? (
                <div className="p-12 text-center text-sm text-slate-500">
                  No {reqTab} requests.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-sm">
                    <thead className="bg-slate-50 border-b border-slate-200/80 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      <tr>
                        <th className="py-3 px-4">Applicant</th>
                        <th className="py-3 px-4">Requested Role</th>
                        <th className="py-3 px-4">Organization</th>
                        <th className="py-3 px-4">Submitted</th>
                        <th className="py-3 px-4">Status</th>
                        <th className="py-3 px-4 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {activeTabReqs.map((req) => {
                        const isUnmatched = !req.organization_id;
                        return (
                          <tr key={req.request_id} className="hover:bg-slate-50/60">
                            <td className="py-3.5 px-4">
                              <div className="font-semibold text-slate-900 text-[13px]">
                                {req.full_name}
                              </div>
                              <div className="text-xs text-slate-500">{req.work_email}</div>
                            </td>
                            <td className="py-3.5 px-4">
                              <span className="inline-flex px-2.5 py-0.5 rounded-full text-[11px] font-semibold capitalize bg-slate-100 text-slate-700">
                                {req.requested_role}
                              </span>
                              {req.approved_role && req.status === "approved" && (
                                <div className="text-[11px] text-emerald-700 mt-0.5 capitalize">
                                  Granted: {req.approved_role}
                                </div>
                              )}
                            </td>
                            <td className="py-3.5 px-4 text-xs text-slate-700">
                              <div>{req.organization_name || "—"}</div>
                              {isUnmatched && (
                                <div className="text-[10px] font-medium text-amber-700 mt-0.5">
                                  Legacy unmatched org name
                                </div>
                              )}
                            </td>
                            <td className="py-3.5 px-4 text-xs text-slate-500">
                              {formatShortDate(req.created_at)}
                            </td>
                            <td className="py-3.5 px-4">
                              <span
                                className={`inline-flex px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                                  req.status === "pending"
                                    ? "bg-amber-50 text-amber-700"
                                    : req.status === "approved"
                                    ? "bg-emerald-50 text-emerald-700"
                                    : "bg-red-50 text-red-700"
                                }`}
                              >
                                {req.status}
                              </span>
                            </td>
                            <td className="py-3.5 px-4 text-right">
                              <div className="inline-flex items-center gap-2">
                                <button
                                  type="button"
                                  onClick={() => openRequestDetail(req)}
                                  className="h-8 px-3 rounded-lg border border-slate-200 hover:bg-white text-xs font-medium text-slate-700 inline-flex items-center gap-1"
                                >
                                  <Eye className="w-3.5 h-3.5" />
                                  {req.status === "pending" ? "Review" : "Details"}
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ) : (
            <div className="syntra-card p-6 space-y-5">
              <form
                onSubmit={handleCreateInviteCode}
                className="grid grid-cols-1 md:grid-cols-5 gap-3 items-end"
              >
                <div>
                  <label className="text-xs font-medium text-slate-600">Role</label>
                  <select
                    value={codeRole}
                    onChange={(e) => setCodeRole(e.target.value as "manager" | "employee")}
                    className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm bg-white"
                  >
                    <option value="employee">Employee</option>
                    <option value="manager">Manager</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-600">Email (optional)</label>
                  <input
                    type="email"
                    value={codeEmail}
                    onChange={(e) => setCodeEmail(e.target.value)}
                    placeholder="Any email"
                    className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-600">Team (optional)</label>
                  <select
                    value={codeTeamId}
                    onChange={(e) => setCodeTeamId(e.target.value)}
                    className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm bg-white"
                  >
                    <option value="">None</option>
                    {data.teams.map((t) => (
                      <option key={t.team_id} value={t.team_id}>
                        {t.team_name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-slate-600">Max Uses</label>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    value={codeMaxUses}
                    onChange={(e) => setCodeMaxUses(Number(e.target.value) || 1)}
                    className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="h-10 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
                >
                  Generate Code
                </button>
              </form>

              {invitations.length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">
                  No invitation codes created yet.
                </p>
              ) : (
                <div className="divide-y divide-slate-100">
                  {invitations.map((inv) => (
                    <div
                      key={inv.invitation_id}
                      className="py-3 flex flex-wrap items-center justify-between gap-3"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-sm font-semibold text-slate-900">
                            {inv.code}
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              navigator.clipboard?.writeText(inv.code);
                              setNotice({ kind: "info", text: `Copied ${inv.code}` });
                            }}
                            className="text-slate-400 hover:text-slate-700"
                            aria-label="Copy invite code"
                          >
                            <Copy className="w-3.5 h-3.5" />
                          </button>
                          <span className="text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                            {inv.role}
                          </span>
                          <span
                            className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded-full ${
                              inv.status === "active"
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-slate-100 text-slate-500"
                            }`}
                          >
                            {inv.status}
                          </span>
                        </div>
                        <div className="text-xs text-slate-500 mt-0.5">
                          Uses: {inv.used_count}/{inv.max_uses}
                          {inv.email ? ` · ${inv.email}` : ""}
                        </div>
                      </div>
                      {inv.status === "active" && (
                        <button
                          type="button"
                          onClick={() => handleRevokeInviteCode(inv.invitation_id)}
                          className="h-8 px-3 rounded-lg border border-red-200 text-red-600 hover:bg-red-50 text-xs font-medium"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* TEAMS */}
      {section === "teams" && (
        <div className="space-y-6">
          <form onSubmit={handleCreateTeam} className="syntra-card p-6 grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <div>
              <label className="text-xs font-medium text-slate-600">Team Name</label>
              <input
                type="text"
                value={newTeamName}
                onChange={(e) => setNewTeamName(e.target.value)}
                placeholder="e.g. Platform Engineering"
                className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
                required
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-600">Description</label>
              <input
                type="text"
                value={newTeamDesc}
                onChange={(e) => setNewTeamDesc(e.target.value)}
                placeholder="Optional description"
                className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
              />
            </div>
            <button
              type="submit"
              className="h-10 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
            >
              Create Team
            </button>
          </form>

          {data.teams.length === 0 ? (
            <div className="syntra-card p-10 text-center text-sm text-slate-500">
              No teams created yet.
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {data.teams.map((team) => (
                <div key={team.team_id} className="syntra-card p-5 space-y-4">
                  <div>
                    <div className="text-base font-semibold text-slate-900">{team.team_name}</div>
                    {team.description && <div className="text-xs text-slate-500 mt-0.5">{team.description}</div>}
                  </div>

                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                      Managers ({team.manager_ids.length})
                    </div>
                    <div className="flex flex-wrap gap-2 mb-2">
                      {team.manager_ids.map((mid) => {
                        const m = data.managers.find((u) => u.user_id === mid);
                        return (
                          <span
                            key={mid}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 text-xs"
                          >
                            {m?.name || mid}
                            <button
                              type="button"
                              onClick={() => handleRemoveMember(team.team_id, mid, "manager")}
                              className="text-amber-600 hover:text-red-600"
                            >
                              ×
                            </button>
                          </span>
                        );
                      })}
                    </div>
                    {data.managers.length > 0 && (
                      <select
                        defaultValue=""
                        onChange={(e) => {
                          if (e.target.value) handleAssignMember(team.team_id, e.target.value, "manager");
                          e.target.value = "";
                        }}
                        className="h-8 px-2.5 rounded-lg border border-slate-200 text-xs bg-white"
                      >
                        <option value="">+ Assign manager…</option>
                        {data.managers
                          .filter((m) => !team.manager_ids.includes(m.user_id))
                          .map((m) => (
                            <option key={m.user_id} value={m.user_id}>
                              {m.name} ({m.google_email})
                            </option>
                          ))}
                      </select>
                    )}
                  </div>

                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                      Employees ({team.employee_ids.length})
                    </div>
                    <div className="flex flex-wrap gap-2 mb-2">
                      {team.employee_ids.map((eid) => {
                        const emp = data.employees.find((u) => u.user_id === eid);
                        return (
                          <span
                            key={eid}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-cyan-50 text-cyan-800 text-xs"
                          >
                            {emp?.name || eid}
                            <button
                              type="button"
                              onClick={() => handleRemoveMember(team.team_id, eid, "employee")}
                              className="text-cyan-600 hover:text-red-600"
                            >
                              ×
                            </button>
                          </span>
                        );
                      })}
                    </div>
                    {data.employees.length > 0 && (
                      <select
                        defaultValue=""
                        onChange={(e) => {
                          if (e.target.value) handleAssignMember(team.team_id, e.target.value, "employee");
                          e.target.value = "";
                        }}
                        className="h-8 px-2.5 rounded-lg border border-slate-200 text-xs bg-white"
                      >
                        <option value="">+ Assign employee…</option>
                        {data.employees
                          .filter((emp) => !team.employee_ids.includes(emp.user_id))
                          .map((emp) => (
                            <option key={emp.user_id} value={emp.user_id}>
                              {emp.name} ({emp.google_email})
                            </option>
                          ))}
                      </select>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* MANAGERS */}
      {section === "managers" && (
        <div className="syntra-card p-6">
          <h2 className="text-base font-semibold text-slate-900 mb-4">Managers</h2>
          {data.managers.length === 0 ? (
            <p className="text-sm text-slate-500">No managers registered yet.</p>
          ) : (
            <div className="divide-y divide-slate-100">
              {data.managers.map((mgr) => {
                const mgrTeams = data.teams.filter((t) => t.manager_ids.includes(mgr.user_id));
                return (
                  <div key={mgr.user_id} className="py-4 flex flex-wrap items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-semibold text-slate-900">{mgr.name}</div>
                      <div className="text-xs text-slate-500">{mgr.google_email}</div>
                      <div className="text-[11px] text-slate-400 mt-1">
                        Teams: {mgrTeams.length > 0 ? mgrTeams.map((t) => t.team_name).join(", ") : "None assigned"}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full ${
                          mgr.google_connection?.connected
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-amber-50 text-amber-700"
                        }`}
                      >
                        {mgr.google_connection?.connected ? "Google connected" : "Not connected"}
                      </span>
                      <button
                        type="button"
                        onClick={async () => {
                          setFilterManager(mgr.user_id);
                          setSection("meetings");
                          await loadDashboard({ manager_id: mgr.user_id });
                        }}
                        className="h-8 px-3 rounded-lg border border-slate-200 text-xs font-medium hover:bg-slate-50"
                      >
                        View meetings
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* EMPLOYEES */}
      {section === "employees" && (
        <div className="space-y-6">
          <form onSubmit={handleInviteUser} className="syntra-card p-6 grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
            <div>
              <label className="text-xs font-medium text-slate-600">Google Email</label>
              <input
                type="email"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="user@company.com"
                className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
                required
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-600">Full Name</label>
              <input
                type="text"
                value={inviteName}
                onChange={(e) => setInviteName(e.target.value)}
                placeholder="Full Name"
                className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
                required
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-600">Role</label>
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value as Role)}
                className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm bg-white"
              >
                <option value="employee">Employee</option>
                <option value="manager">Manager</option>
                <option value="admin">Admin</option>
              </select>
            </div>
            <button
              type="submit"
              className="h-10 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
            >
              Add User
            </button>
          </form>

          <div className="syntra-card p-6">
            <h2 className="text-base font-semibold text-slate-900 mb-4">Organization Members</h2>
            <div className="divide-y divide-slate-100">
              {[...data.managers, ...data.employees].length === 0 ? (
                <p className="text-sm text-slate-500 py-6 text-center">No managers or employees yet.</p>
              ) : (
                [...data.managers, ...data.employees].map((u) => (
                  <div key={u.user_id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-sm font-semibold text-slate-900">{u.name}</div>
                      <div className="text-xs text-slate-500">
                        {u.google_email} · {u.status}
                      </div>
                    </div>
                    <select
                      value={u.role}
                      onChange={(e) => handleRoleChange(u.user_id, e.target.value as Role)}
                      className="h-8 px-2.5 rounded-lg border border-slate-200 text-xs font-medium bg-white"
                    >
                      <option value="employee">employee</option>
                      <option value="manager">manager</option>
                      <option value="admin">admin</option>
                    </select>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* MEETINGS (Unified Meetings + Reports) */}
      {section === "meetings" && (
        <div className="space-y-5">
          <div className="syntra-card p-4 flex flex-wrap items-end gap-3">
            <div>
              <label className="text-[11px] font-medium text-slate-500">Manager</label>
              <select
                value={filterManager}
                onChange={(e) => setFilterManager(e.target.value)}
                className="block mt-1 h-9 px-3 rounded-xl border border-slate-200 text-xs bg-white"
              >
                <option value="">All authorized</option>
                {data.managers.map((m) => (
                  <option key={m.user_id} value={m.user_id}>{m.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-[11px] font-medium text-slate-500">Team</label>
              <select
                value={filterTeam}
                onChange={(e) => setFilterTeam(e.target.value)}
                className="block mt-1 h-9 px-3 rounded-xl border border-slate-200 text-xs bg-white"
              >
                <option value="">All teams</option>
                {data.teams.map((t) => (
                  <option key={t.team_id} value={t.team_id}>{t.team_name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-[11px] font-medium text-slate-500">Status</label>
              <select
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value)}
                className="block mt-1 h-9 px-3 rounded-xl border border-slate-200 text-xs bg-white"
              >
                <option value="">All</option>
                <option value="upcoming">Upcoming</option>
                <option value="completed">Completed</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] font-medium text-slate-500">Date</label>
              <input
                type="date"
                value={filterDate}
                onChange={(e) => setFilterDate(e.target.value)}
                className="block mt-1 h-9 px-3 rounded-xl border border-slate-200 text-xs"
              />
            </div>
            <button
              type="button"
              onClick={applyFilters}
              className="h-9 px-4 rounded-xl bg-slate-900 text-white text-xs font-medium"
            >
              Apply filters
            </button>
          </div>

          <MeetingListCard
            title="Upcoming Meetings"
            items={visibleUpcoming}
            emptyMessage="No upcoming meetings."
            showOwner
            showTeamBadge
          />
          <MeetingListCard
            title="Completed Meetings & Reports"
            items={visibleCompleted}
            emptyMessage="No completed meetings available."
            showOwner
            showTeamBadge
          />
        </div>
      )}

      {/* SETTINGS (Organization + Admin Google connection consolidated) */}
      {section === "settings" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <form onSubmit={handleSaveOrg} className="syntra-card p-6 space-y-4">
            <h2 className="text-base font-semibold text-slate-900">Organization</h2>
            <div>
              <label className="text-xs font-medium text-slate-600">Organization Name</label>
              <input
                type="text"
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm"
                required
              />
            </div>
            <div className="text-xs text-slate-500">
              Timezone: <strong>{data.organization?.timezone || "Asia/Kolkata"}</strong>
            </div>
            <button
              type="submit"
              className="h-10 px-5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold"
            >
              Save Organization
            </button>
          </form>

          <div className="syntra-card p-6 space-y-4">
            <h2 className="text-base font-semibold text-slate-900">Admin Google Account</h2>
            <div className="text-sm space-y-2 text-slate-600">
              <div><strong className="text-slate-900">Admin:</strong> {data.user.name}</div>
              <div><strong className="text-slate-900">Email:</strong> {data.user.google_email}</div>
              <div><strong className="text-slate-900">Google status:</strong> {data.user.google_connection?.status}</div>
            </div>
            <a
              href={getGoogleLoginUrl("admin")}
              className="inline-flex h-10 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold items-center"
            >
              Reconnect Google Account
            </a>
          </div>
        </div>
      )}

      {/* Request Details & Review Modal */}
      {selectedReq && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <div className="syntra-card max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-base font-semibold text-slate-900">{selectedReq.full_name}</h3>
                <p className="text-xs text-slate-500">{selectedReq.work_email}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedReq(null)}
                className="p-1 text-slate-400 hover:text-slate-700"
                aria-label="Close modal"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="rounded-xl bg-slate-50 border border-slate-100 p-4 text-xs space-y-2">
              <div className="flex justify-between">
                <span className="text-slate-500">Requested Role</span>
                <span className="font-semibold capitalize text-slate-900">
                  {selectedReq.requested_role}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Organization</span>
                <span className="font-medium text-slate-900">
                  {selectedReq.organization_name || "—"}
                </span>
              </div>
              {selectedReq.job_title && (
                <div className="flex justify-between">
                  <span className="text-slate-500">Job Title</span>
                  <span className="text-slate-900">{selectedReq.job_title}</span>
                </div>
              )}
              {selectedReq.department && (
                <div className="flex justify-between">
                  <span className="text-slate-500">Department</span>
                  <span className="text-slate-900">{selectedReq.department}</span>
                </div>
              )}
              {selectedReq.team_name && (
                <div className="flex justify-between">
                  <span className="text-slate-500">Team</span>
                  <span className="text-slate-900">{selectedReq.team_name}</span>
                </div>
              )}
              {selectedReq.team_size != null && (
                <div className="flex justify-between">
                  <span className="text-slate-500">Team Size</span>
                  <span className="text-slate-900">{selectedReq.team_size}</span>
                </div>
              )}
              <div className="flex justify-between">
                <span className="text-slate-500">Submitted</span>
                <span className="text-slate-900">{formatShortDate(selectedReq.created_at)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Status</span>
                <span className="font-semibold uppercase text-slate-900">{selectedReq.status}</span>
              </div>
              {selectedReq.rejection_reason && (
                <div className="pt-2 border-t border-slate-200 text-red-700">
                  Reason: {selectedReq.rejection_reason}
                </div>
              )}
              {!selectedReq.organization_id && (
                <div className="pt-2 border-t border-slate-200 text-amber-700">
                  Note: Applicant typed &quot;{selectedReq.organization_name}&quot; before the organization selector was added. Approving will assign them to <strong>{data.organization?.organization_name}</strong>.
                </div>
              )}
            </div>

            {selectedReq.status === "pending" && (
              <div className="space-y-3">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-[11px] font-medium text-slate-600">Grant Role</label>
                    <select
                      value={reviewRole}
                      onChange={(e) => setReviewRole(e.target.value as "manager" | "employee")}
                      className="mt-1 w-full h-9 px-2.5 rounded-lg border border-slate-200 text-xs bg-white"
                    >
                      <option value="employee">Employee</option>
                      <option value="manager">Manager</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-[11px] font-medium text-slate-600">Assign Team</label>
                    <select
                      value={reviewTeamId}
                      onChange={(e) => setReviewTeamId(e.target.value)}
                      className="mt-1 w-full h-9 px-2.5 rounded-lg border border-slate-200 text-xs bg-white"
                    >
                      <option value="">None yet</option>
                      {data.teams.map((t) => (
                        <option key={t.team_id} value={t.team_id}>
                          {t.team_name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="text-[11px] font-medium text-slate-600">
                    Rejection Reason (optional)
                  </label>
                  <input
                    type="text"
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                    placeholder="Optional note if declining"
                    className="mt-1 w-full h-9 px-3 rounded-lg border border-slate-200 text-xs"
                  />
                </div>

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    disabled={processingReq}
                    onClick={() => handleRejectRequest(selectedReq, rejectReason)}
                    className="h-9 px-4 rounded-xl border border-red-200 text-red-600 hover:bg-red-50 text-xs font-semibold disabled:opacity-50"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={processingReq}
                    onClick={() => handleApproveRequest(selectedReq, reviewRole, reviewTeamId)}
                    className="h-9 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold disabled:opacity-50"
                  >
                    Approve as {reviewRole}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </DashboardShell>
  );
}
