"use client";

import { useState } from "react";
import { RefreshCw, UserPlus, X } from "lucide-react";
import { api } from "@/lib/api";
import type { TeamOverviewItem, UserProfile } from "@/lib/types";
import { EmailChipInput } from "./EmailChipInput";

interface TeamDetailModalProps {
  team: TeamOverviewItem;
  isAdmin: boolean;
  managers?: UserProfile[];
  allOrgUsers?: UserProfile[];
  onClose: () => void;
  onUpdated: (message?: string) => Promise<void>;
}

const STATUS_BADGE: Record<string, string> = {
  accepted: "bg-emerald-50 text-emerald-700",
  pending: "bg-amber-50 text-amber-700",
  active: "bg-amber-50 text-amber-700",
  expired: "bg-slate-100 text-slate-600",
  revoked: "bg-red-50 text-red-700",
};

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat("en-IN", {
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "Asia/Kolkata",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export function TeamDetailModal({
  team,
  isAdmin,
  managers = [],
  allOrgUsers = [],
  onClose,
  onUpdated,
}: TeamDetailModalProps) {
  const [newEmails, setNewEmails] = useState<string[]>([]);
  const [invalidCount, setInvalidCount] = useState(0);
  const [inviting, setInviting] = useState(false);

  const [selectedRm, setSelectedRm] = useState(team.reporting_manager?.user_id || "");
  const [selectedSpoc, setSelectedSpoc] = useState(team.spoc?.user_id || "");
  const [spocDesignation, setSpocDesignation] = useState(team.spoc_designation || "");
  const [savingAssignments, setSavingAssignments] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "info" | "error"; text: string } | null>(null);

  const stats = team.invitation_stats;
  const accepted = stats?.accepted_count ?? team.active_members_count ?? team.employees.length;
  const trackedTotal = stats?.active_tracked_total ?? team.employees.length;
  const progressPct = trackedTotal > 0 ? Math.min(100, Math.round((accepted / trackedTotal) * 100)) : 0;

  async function handleAddMembers(e: React.FormEvent) {
    e.preventDefault();
    if (newEmails.length === 0 || invalidCount > 0) return;
    setInviting(true);
    setFeedback(null);
    try {
      const res = await api.addTeamInvitations(team.team_id, newEmails);
      setNewEmails([]);
      setInvalidCount(0);
      const parts = [`${res.emails_sent_count} sent`];
      if (res.emails_failed_count > 0) parts.push(`${res.emails_failed_count} failed`);
      if (res.emails_pending_gmail_count > 0) parts.push(`${res.emails_pending_gmail_count} need Gmail consent`);
      if (res.emails_skipped_count > 0) parts.push(`${res.emails_skipped_count} skipped`);
      setFeedback({ kind: "info", text: `Invitations processed: ${parts.join(", ")}.` });
      await onUpdated();
    } catch (err) {
      setFeedback({ kind: "error", text: err instanceof Error ? err.message : "Failed to invite members." });
    } finally {
      setInviting(false);
    }
  }

  async function handleSaveAssignments() {
    setSavingAssignments(true);
    setFeedback(null);
    try {
      await api.updateTeam(team.team_id, {
        reporting_manager_id: selectedRm,
        spoc_id: selectedSpoc,
        spoc_designation: spocDesignation.trim(),
      });
      setFeedback({ kind: "info", text: "Team assignments updated." });
      await onUpdated("Reporting Manager / SPOC updated.");
    } catch (err) {
      setFeedback({ kind: "error", text: err instanceof Error ? err.message : "Failed to update assignments." });
    } finally {
      setSavingAssignments(false);
    }
  }

  const addDisabled = inviting || invalidCount > 0 || newEmails.length === 0;
  const addDisabledReason =
    invalidCount > 0
      ? "Remove invalid email chip(s) before sending invitations."
      : newEmails.length === 0
      ? "Add at least one valid email address."
      : undefined;

  return (
    <div className="fixed inset-0 z-50 bg-black/45 backdrop-blur-[2px] flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-100 flex items-start justify-between gap-4">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-blue-600">
              {team.organization_name || "Organization"}
            </div>
            <h2 className="text-xl font-semibold text-slate-950 mt-0.5">{team.team_name}</h2>
            {team.description && <p className="text-xs text-slate-500 mt-0.5">{team.description}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            aria-label="Close team details"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {feedback && (
            <div
              className={`rounded-xl border px-4 py-2.5 text-xs ${
                feedback.kind === "error"
                  ? "bg-red-50 border-red-200 text-red-700"
                  : "bg-blue-50 border-blue-200 text-blue-800"
              }`}
            >
              {feedback.text}
            </div>
          )}

          {/* Progress & Metadata */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="rounded-xl bg-slate-50 border border-slate-100 p-4 space-y-1">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Created
              </div>
              <div className="text-sm font-medium text-slate-900">{formatDate(team.created_at)}</div>
            </div>
            <div className="rounded-xl bg-slate-50 border border-slate-100 p-4 space-y-1 md:col-span-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-700">Onboarding Progress</span>
                <span className="font-semibold text-slate-900 tabular-nums">
                  {accepted} of {trackedTotal} employees onboarded
                  {stats?.is_fully_onboarded && (
                    <span className="ml-2 text-[10px] px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700">
                      Complete
                    </span>
                  )}
                </span>
              </div>
              <div className="h-2 rounded-full bg-slate-200 overflow-hidden mt-2">
                <div
                  className="h-full rounded-full bg-blue-600 transition-all duration-500"
                  style={{ width: `${progressPct}%` }}
                />
              </div>
            </div>
          </div>

          {/* Organizational Structure: Reporting Manager & SPOC */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="rounded-xl border border-amber-200/80 bg-amber-50/40 p-4 space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-800">
                Reporting Manager
              </div>
              {team.reporting_manager ? (
                <div>
                  <div className="text-sm font-semibold text-slate-900">{team.reporting_manager.name}</div>
                  <div className="text-xs text-slate-600">{team.reporting_manager.google_email}</div>
                </div>
              ) : (
                <div className="text-xs text-slate-500">Not assigned</div>
              )}

              {isAdmin && (
                <div className="pt-2 flex flex-col gap-2">
                  <label className="text-[11px] font-medium text-slate-600">
                    Change Reporting Manager
                  </label>
                  <select
                    value={selectedRm}
                    onChange={(e) => setSelectedRm(e.target.value)}
                    className="h-9 px-2.5 rounded-lg border border-slate-200 bg-white text-xs"
                  >
                    <option value="">Unassigned</option>
                    {managers.map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.name} ({m.google_email})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            <div className="rounded-xl border border-cyan-200/80 bg-cyan-50/40 p-4 space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-cyan-800">
                SPOC (Single Point of Contact)
              </div>
              {team.spoc ? (
                <div>
                  <div className="text-sm font-semibold text-slate-900">{team.spoc.name}</div>
                  <div className="text-xs text-slate-600">{team.spoc.google_email}</div>
                  {(team.spoc.designation || team.spoc_designation) && (
                    <div className="text-[11px] text-cyan-800 mt-0.5">
                      {team.spoc.designation || team.spoc_designation}
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-xs text-slate-500">Not assigned</div>
              )}

              {isAdmin && (
                <div className="pt-2 space-y-2">
                  <select
                    value={selectedSpoc}
                    onChange={(e) => setSelectedSpoc(e.target.value)}
                    className="w-full h-9 px-2.5 rounded-lg border border-slate-200 bg-white text-xs"
                  >
                    <option value="">No SPOC</option>
                    {allOrgUsers.map((u) => (
                      <option key={u.user_id} value={u.user_id}>
                        {u.name} ({u.role})
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    value={spocDesignation}
                    onChange={(e) => setSpocDesignation(e.target.value)}
                    placeholder="SPOC designation (optional)"
                    className="w-full h-9 px-2.5 rounded-lg border border-slate-200 bg-white text-xs"
                  />
                </div>
              )}
            </div>
          </div>

          {isAdmin && (
            <div className="flex justify-end">
              <button
                type="button"
                disabled={savingAssignments}
                onClick={handleSaveAssignments}
                className="h-9 px-4 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white text-xs font-semibold"
              >
                {savingAssignments ? "Saving…" : "Save Reporting Manager & SPOC"}
              </button>
            </div>
          )}

          {/* Add New Members (Admin & Assigned Reporting Manager) */}
          <form onSubmit={handleAddMembers} className="rounded-xl border border-slate-200 p-4 space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <UserPlus className="w-4 h-4 text-blue-600" />
              Add New Members
            </div>
            <EmailChipInput
              emails={newEmails}
              onChange={setNewEmails}
              onInvalidCountChange={setInvalidCount}
              placeholder="Enter employee email and press Enter"
            />
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] text-slate-500">
                {addDisabledReason || ""}
              </span>
              <button
                type="submit"
                disabled={addDisabled}
                title={addDisabledReason}
                className="h-9 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-xs font-semibold"
              >
                {inviting ? "Sending…" : "Send Invitations"}
              </button>
            </div>
          </form>

          {/* Employee Invitation Status Table */}
          <div>
            <h3 className="text-sm font-semibold text-slate-900 mb-3">
              Employee Invitation Status
            </h3>
            {!team.invitations || team.invitations.length === 0 ? (
              <p className="text-xs text-slate-500 py-4 text-center rounded-xl bg-slate-50 border border-dashed border-slate-200">
                No invitations sent for this team yet.
              </p>
            ) : (
              <div className="rounded-xl border border-slate-200 overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead className="bg-slate-50 border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="py-2.5 px-3.5">Employee</th>
                      <th className="py-2.5 px-3.5">Email</th>
                      <th className="py-2.5 px-3.5">Invitation Status</th>
                      <th className="py-2.5 px-3.5">Email Delivery</th>
                      {isAdmin && <th className="py-2.5 px-3.5 text-right">Actions</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {team.invitations.map((inv) => {
                      const effectiveStatus = inv.status === "pending" && inv.email_status === "failed" ? "failed" : inv.status;
                      return (
                        <tr key={inv.invitation_id}>
                          <td className="py-2.5 px-3.5 font-medium text-slate-900">
                            {inv.employee_name || "Pending signup"}
                          </td>
                          <td className="py-2.5 px-3.5 font-mono text-slate-600">
                            {inv.email || "—"}
                          </td>
                          <td className="py-2.5 px-3.5">
                            <span
                              className={`inline-flex px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase ${
                                STATUS_BADGE[inv.status] || "bg-slate-100 text-slate-600"
                              }`}
                            >
                              {effectiveStatus}
                            </span>
                          </td>
                          <td className="py-2.5 px-3.5 text-slate-500 capitalize">
                            {(inv.email_status || "—").replace(/_/g, " ")}
                          </td>
                          {isAdmin && (
                            <td className="py-2.5 px-3.5 text-right space-x-2">
                              {inv.status !== "accepted" && !inv.code && (
                                <button
                                  type="button"
                                  onClick={async () => {
                                    try {
                                      await api.resendTeamInvitation(inv.invitation_id);
                                      setFeedback({ kind: "info", text: `Resent invitation to ${inv.email}.` });
                                      await onUpdated();
                                    } catch (err) {
                                      setFeedback({ kind: "error", text: err instanceof Error ? err.message : "Resend failed." });
                                    }
                                  }}
                                  className="text-blue-600 font-semibold hover:underline"
                                >
                                  Resend
                                </button>
                              )}
                              {(inv.status === "pending" || inv.status === "active") && (
                                <button
                                  type="button"
                                  onClick={async () => {
                                    try {
                                      await api.revokeTeamInvitation(inv.invitation_id);
                                      setFeedback({ kind: "info", text: `Revoked invitation for ${inv.email}.` });
                                      await onUpdated();
                                    } catch (err) {
                                      setFeedback({ kind: "error", text: err instanceof Error ? err.message : "Revoke failed." });
                                    }
                                  }}
                                  className="text-red-600 font-semibold hover:underline"
                                >
                                  Revoke
                                </button>
                              )}
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Active Members Only */}
          <div>
            <h3 className="text-sm font-semibold text-slate-900 mb-3">
              Active Team Members ({team.employees.length})
            </h3>
            {team.employees.length === 0 ? (
              <p className="text-xs text-slate-500">No employees have accepted yet.</p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {team.employees.map((emp) => (
                  <div key={emp.user_id} className="rounded-xl border border-slate-200 px-3 py-2.5 flex items-center gap-2.5">
                    <span className="h-8 w-8 rounded-full bg-slate-900 text-white text-[10px] font-semibold flex items-center justify-center shrink-0">
                      {(emp.name || "E").slice(0, 2).toUpperCase()}
                    </span>
                    <div className="min-w-0">
                      <div className="text-xs font-semibold text-slate-900 truncate">{emp.name}</div>
                      <div className="text-[11px] text-slate-500 truncate">{emp.google_email}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Assignment History (Admin view) */}
          {isAdmin && team.assignment_history && team.assignment_history.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                Assignment History
              </h3>
              <div className="space-y-1 text-[11px] text-slate-600">
                {team.assignment_history.slice().reverse().map((h, i) => (
                  <div key={i} className="flex justify-between gap-2">
                    <span>
                      <strong>{h.role_label}:</strong> {h.user_name}
                    </span>
                    <span className="text-slate-400">{formatDate(h.assigned_at)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-100 bg-slate-50 flex items-center justify-between">
          <button
            type="button"
            onClick={() => onUpdated()}
            className="text-xs font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh status
          </button>
          <button
            type="button"
            onClick={onClose}
            className="h-9 px-4 rounded-xl border border-slate-200 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
