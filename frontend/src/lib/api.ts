import type {
  AccessRequestItem,
  AdminDashboardData,
  AuthMeResponse,
  EmployeeDashboardData,
  InvitationItem,
  InvitationPreview,
  InvitationTemplate,
  InvitationTemplateId,
  ManagerDashboardData,
  MeetingReport,
  NotificationItem,
  Organization,
  Role,
  Team,
  TeamOverviewItem,
  UserProfile,
} from "./types";

export const API_BASE =
  (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export function getGoogleLoginUrl(
  entry?: "admin" | "invite",
  options?: { selectAccount?: boolean; returnTo?: string }
): string {
  if (entry === "admin") return `${API_BASE}/auth/admin/login`;
  const params = new URLSearchParams({ next: "frontend" });
  if (entry === "invite") params.set("entry", "invite");
  if (options?.selectAccount ?? true) params.set("select_account", "1");
  if (options?.returnTo) params.set("return_to", options.returnTo);
  return `${API_BASE}/auth/google/login?${params.toString()}`;
}

export function getGmailConnectUrl(returnTo = "/dashboard/admin"): string {
  return `${API_BASE}/auth/gmail/connect?return_to=${encodeURIComponent(returnTo)}`;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (Array.isArray(body?.detail)) {
        detail = body.detail
          .map((item: { loc?: string[]; msg?: string }) => {
            const field = item.loc ? item.loc[item.loc.length - 1] : "";
            return field ? `${field}: ${item.msg || "invalid"}` : item.msg || "Invalid value";
          })
          .join("; ");
      } else if (body?.detail) {
        detail = String(body.detail);
      }
    } catch {
      // keep default detail
    }
    throw new ApiError(detail, res.status);
  }

  return res.json() as Promise<T>;
}

export const api = {
  authMe: () => apiFetch<AuthMeResponse>("/auth/me"),
  logout: () => apiFetch<{ status: string }>("/auth/logout", { method: "POST" }),
  healthDb: () =>
    apiFetch<{ configured: boolean; connected: boolean; database: string; message: string }>(
      "/health/db"
    ),

  listPublicOrganizations: () =>
    apiFetch<{ organizations: { organization_id: string; organization_name: string }[] }>(
      "/organizations/public"
    ),

  validateInvitation: (code: string) =>
    apiFetch<{
      valid: boolean;
      reason?: string;
      role?: "manager" | "employee";
      organization_name?: string | null;
      team_name?: string | null;
      manager_name?: string | null;
      email_restricted?: boolean;
      account_mismatch?: boolean;
      invited_email?: string | null;
      signed_in_email?: string | null;
    }>(`/invitations/validate?code=${encodeURIComponent(code)}`),

  listInvitationTemplates: () =>
    apiFetch<{ templates: InvitationTemplate[] }>("/invitations/templates"),

  onboardingRegister: (payload: {
    requested_role: "manager" | "employee";
    full_name: string;
    work_email?: string;
    organization_id?: string;
    organization_name?: string;
    job_title?: string;
    department?: string;
    team_name?: string;
    team_size?: number | null;
    invite_code?: string;
  }) =>
    apiFetch<{
      status: "active" | "pending_approval";
      joined_via_invitation: boolean;
      user?: UserProfile;
      organization?: Organization | null;
      access_request?: AccessRequestItem;
      message: string;
    }>("/onboarding/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listAccessRequests: (status?: string) =>
    apiFetch<{ total_requests: number; access_requests: AccessRequestItem[] }>(
      `/admin/access-requests${status ? `?status=${encodeURIComponent(status)}` : ""}`
    ),
  approveAccessRequest: (
    requestId: string,
    payload: { role: "manager" | "employee"; team_ids?: string[] }
  ) =>
    apiFetch<{ access_request: AccessRequestItem; user: UserProfile }>(
      `/admin/access-requests/${encodeURIComponent(requestId)}/approve`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  rejectAccessRequest: (requestId: string, reason = "") =>
    apiFetch<{ access_request: AccessRequestItem }>(
      `/admin/access-requests/${encodeURIComponent(requestId)}/reject`,
      { method: "POST", body: JSON.stringify({ reason }) }
    ),

  listInvitations: () =>
    apiFetch<{ total_invitations: number; invitations: InvitationItem[] }>("/admin/invitations"),
  createInvitation: (payload: {
    role: "manager" | "employee";
    email?: string;
    team_id?: string;
    max_uses?: number;
    expires_in_days?: number;
  }) =>
    apiFetch<{ invitation: InvitationItem }>("/admin/invitations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  revokeInvitation: (invitationId: string) =>
    apiFetch<{ invitation_id: string; status: string }>(
      `/admin/invitations/${encodeURIComponent(invitationId)}`,
      { method: "DELETE" }
    ),

  // Team creation with Manager assignment & Gmail employee invitations
  createTeamWithInvites: (payload: {
    team_name: string;
    description?: string;
    manager_id?: string | null;
    reporting_manager_id?: string | null;
    spoc_id?: string | null;
    spoc_designation?: string;
    employee_emails: string[];
    template_id?: InvitationTemplateId;
    expires_in_days?: number;
  }) =>
    apiFetch<{
      team: Team;
      manager: UserProfile | null;
      template_id: InvitationTemplateId;
      invitations: InvitationItem[];
      gmail_send_connected: boolean;
      emails_sent_count: number;
      emails_failed_count: number;
      emails_skipped_count: number;
      emails_pending_gmail_count: number;
    }>("/admin/teams/create-with-invites", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateTeam: (
    teamId: string,
    payload: {
      team_name?: string;
      description?: string;
      manager_id?: string | null;
      reporting_manager_id?: string | null;
      spoc_id?: string | null;
      spoc_designation?: string;
    }
  ) =>
    apiFetch<{ team: Team }>(`/admin/teams/${encodeURIComponent(teamId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listTeamSummaries: () =>
    apiFetch<{ total_teams: number; teams: TeamOverviewItem[] }>("/admin/teams/summaries"),

  getTeamSummary: (teamId: string) =>
    apiFetch<{ team: TeamOverviewItem }>(`/admin/teams/${encodeURIComponent(teamId)}/summary`),

  addTeamInvitations: (
    teamId: string,
    employee_emails: string[],
    template_id: InvitationTemplateId = "professional",
    expires_in_days = 7
  ) =>
    apiFetch<{
      invitations: InvitationItem[];
      emails_sent_count: number;
      emails_failed_count: number;
      emails_skipped_count: number;
      emails_pending_gmail_count: number;
    }>(`/admin/teams/${encodeURIComponent(teamId)}/invitations`, {
      method: "POST",
      body: JSON.stringify({ employee_emails, template_id, expires_in_days }),
    }),

  listTeamInvitations: (status?: string, teamId?: string) => {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (teamId) params.set("team_id", teamId);
    const qs = params.toString();
    return apiFetch<{ total_invitations: number; invitations: InvitationItem[] }>(
      `/admin/invitations/team${qs ? `?${qs}` : ""}`
    );
  },

  resendTeamInvitation: (invitationId: string, templateId?: InvitationTemplateId) =>
    apiFetch<{ invitation: InvitationItem }>(
      `/admin/invitations/${encodeURIComponent(invitationId)}/resend`,
      {
        method: "POST",
        body: JSON.stringify(templateId ? { template_id: templateId } : {}),
      }
    ),

  revokeTeamInvitation: (invitationId: string) =>
    apiFetch<{ invitation_id: string; status: string }>(
      `/admin/invitations/${encodeURIComponent(invitationId)}/revoke`,
      { method: "POST" }
    ),

  previewInvitation: (token: string) =>
    apiFetch<InvitationPreview>(`/invitations/preview?token=${encodeURIComponent(token)}`),

  acceptInvitation: (token: string) =>
    apiFetch<{
      status: string;
      user: UserProfile;
      organization: Organization | null;
      team: Team;
    }>("/invitations/accept", { method: "POST", body: JSON.stringify({ token }) }),

  getMyTeamOverview: () =>
    apiFetch<{ organization: Organization | null; total_teams: number; teams: TeamOverviewItem[] }>(
      "/teams/my-overview"
    ),

  // Notifications & Web Push
  listNotifications: () =>
    apiFetch<{ unread_count: number; notifications: NotificationItem[] }>("/notifications"),
  markNotificationRead: (notificationId: string) =>
    apiFetch<{ notification_id: string; read_status: boolean }>(
      `/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: "POST" }
    ),
  markAllNotificationsRead: () =>
    apiFetch<{ status: string }>("/notifications/read-all", { method: "POST" }),
  syncMeetingNotifications: () =>
    apiFetch<{ synced: boolean; checked_events?: number; created_count: number; reason?: string }>(
      "/notifications/sync-meetings",
      { method: "POST" }
    ),
  getPushPublicKey: () =>
    apiFetch<{ configured: boolean; public_key: string | null }>("/push/public-key"),
  subscribePush: (endpoint: string, keys: Record<string, string>) =>
    apiFetch<{ status: string }>("/push/subscribe", {
      method: "POST",
      body: JSON.stringify({ endpoint, keys }),
    }),

  getAdminDashboard: (filters?: {
    manager_id?: string;
    team_id?: string;
    status?: string;
    date?: string;
  }) => {
    const params = new URLSearchParams();
    if (filters?.manager_id) params.set("manager_id", filters.manager_id);
    if (filters?.team_id) params.set("team_id", filters.team_id);
    if (filters?.status) params.set("status", filters.status);
    if (filters?.date) params.set("date", filters.date);
    const qs = params.toString();
    return apiFetch<AdminDashboardData>(`/dashboard/admin${qs ? `?${qs}` : ""}`);
  },
  getManagerDashboard: () => apiFetch<ManagerDashboardData>("/dashboard/manager"),
  getEmployeeDashboard: () => apiFetch<EmployeeDashboardData>("/dashboard/employee"),

  updateOrganization: (organization_name: string, timezone = "Asia/Kolkata") =>
    apiFetch<{ organization: Organization }>("/organizations", {
      method: "POST",
      body: JSON.stringify({ organization_name, timezone }),
    }),

  listTeams: () => apiFetch<{ total_teams: number; teams: Team[] }>("/teams"),
  getTeam: (teamId: string) => apiFetch<{ team: Team }>(`/teams/${encodeURIComponent(teamId)}`),
  createTeam: (team_name: string, description = "") =>
    apiFetch<{ team: Team }>("/teams", {
      method: "POST",
      body: JSON.stringify({ team_name, description }),
    }),
  assignManager: (teamId: string, user_id: string) =>
    apiFetch<{ team: Team }>(`/teams/${encodeURIComponent(teamId)}/managers`, {
      method: "POST",
      body: JSON.stringify({ user_id }),
    }),
  removeManager: (teamId: string, userId: string) =>
    apiFetch<{ team: Team }>(
      `/teams/${encodeURIComponent(teamId)}/managers/${encodeURIComponent(userId)}`,
      { method: "DELETE" }
    ),
  assignEmployee: (teamId: string, user_id: string) =>
    apiFetch<{ team: Team }>(`/teams/${encodeURIComponent(teamId)}/employees`, {
      method: "POST",
      body: JSON.stringify({ user_id }),
    }),
  removeEmployee: (teamId: string, userId: string) =>
    apiFetch<{ team: Team }>(
      `/teams/${encodeURIComponent(teamId)}/employees/${encodeURIComponent(userId)}`,
      { method: "DELETE" }
    ),
  assignMeetingToTeam: (teamId: string, meeting_key: string, owner_user_id?: string) =>
    apiFetch<{ status: string }>(`/teams/${encodeURIComponent(teamId)}/meetings`, {
      method: "POST",
      body: JSON.stringify({ meeting_key, owner_user_id }),
    }),

  listUsers: (role?: Role) =>
    apiFetch<{ total_users: number; users: UserProfile[] }>(
      `/users${role ? `?role=${role}` : ""}`
    ),
  inviteUser: (payload: {
    google_email: string;
    name: string;
    role: Role;
    team_ids?: string[];
  }) =>
    apiFetch<{ user: UserProfile }>("/users/invite", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateUserRole: (userId: string, role: Role) =>
    apiFetch<{ user: UserProfile }>(`/users/${encodeURIComponent(userId)}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role }),
    }),

  getMeetingReport: (conferenceRecordId: string, ownerUserId?: string) => {
    const qs = ownerUserId ? `?owner_user_id=${encodeURIComponent(ownerUserId)}` : "";
    return apiFetch<MeetingReport>(
      `/meetings/${encodeURIComponent(conferenceRecordId)}/report${qs}`
    );
  },

  // Live Meeting Transcription & AI Meeting Intelligence
  startTranscription: (
    meetingId: string,
    payload: {
      meeting_title: string;
      meeting_link?: string | null;
      team_id?: string | null;
      owner_user_id?: string | null;
    }
  ) =>
    apiFetch<{ session: import("./types").TranscriptionSession; ws_path: string }>(
      `/meetings/${encodeURIComponent(meetingId)}/transcription/start`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  stopTranscription: (
    meetingId: string,
    payload: { session_id: string; duration_ms: number; generate_intelligence?: boolean }
  ) =>
    apiFetch<{
      status: string;
      session: import("./types").TranscriptionSession | null;
      intelligence_generated: boolean;
    }>(`/meetings/${encodeURIComponent(meetingId)}/transcription/stop`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMeetingTranscript: (meetingId: string, query?: string) => {
    const qs = query?.trim() ? `?q=${encodeURIComponent(query.trim())}` : "";
    return apiFetch<{
      meeting_id: string;
      session: import("./types").TranscriptionSession | null;
      source?: string;
      total_segments: number;
      segments: (import("./types").TranscriptSegment & { speaker_display_name?: string })[];
      speakers?: Array<{ speaker_id: string; display_name?: string }>;
    }>(`/meetings/${encodeURIComponent(meetingId)}/transcript${qs}`);
  },

  renameMeetingSpeaker: (meetingId: string, speakerId: string, displayName: string) =>
    apiFetch<{ speaker: { speaker_id: string; display_name: string } }>(
      `/meetings/${encodeURIComponent(meetingId)}/speakers/${encodeURIComponent(speakerId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ display_name: displayName }),
      }
    ),

  getMeetingSummary: (meetingId: string) =>
    apiFetch<{
      meeting_id: string;
      available: boolean;
      summary: import("./types").MeetingSummaryData | null;
    }>(`/meetings/${encodeURIComponent(meetingId)}/summary`),

  regenerateMeetingSummary: (meetingId: string) =>
    apiFetch<{
      meeting_id: string;
      summary: import("./types").MeetingSummaryData;
      action_items: import("./types").ActionItem[];
    }>(`/meetings/${encodeURIComponent(meetingId)}/summary/regenerate`, {
      method: "POST",
    }),

  getMeetingActionItems: (meetingId: string) =>
    apiFetch<{
      meeting_id: string;
      total: number;
      action_items: import("./types").ActionItem[];
    }>(`/meetings/${encodeURIComponent(meetingId)}/action-items`),

  updateActionItemStatus: (
    meetingId: string,
    actionItemId: string,
    status: import("./types").ActionItemStatus
  ) =>
    apiFetch<{ action_item: import("./types").ActionItem }>(
      `/meetings/${encodeURIComponent(meetingId)}/action-items/${encodeURIComponent(actionItemId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }
    ),

  recordParticipantActivityEvent: (
    meetingId: string,
    payload: {
      event_type:
        | "mic_on"
        | "mic_off"
        | "camera_on"
        | "camera_off"
        | "screen_share_on"
        | "screen_share_off"
        | "speech_on"
        | "speech_off"
        | "participant_joined"
        | "participant_left"
        | "heartbeat"
        | "capture_lost";
      timestamp?: string;
      participant_session_id?: string;
      participant_name?: string;
      provider_participant_id?: string;
      previous_state?: string;
      new_state?: string;
      source?: string;
      user_agent?: string;
      client_hints?: Record<string, unknown>;
      video_track_settings?: Record<string, unknown>;
    }
  ) =>
    apiFetch<{ status: string; device_category: string; device_confidence?: string }>(
      `/meetings/${encodeURIComponent(meetingId)}/analytics/events`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  autoMapSpeakers: (meetingId: string) =>
    apiFetch<{ meeting_id: string; mapped_count: number; mappings: Record<string, { speaker_id: string; display_name: string; confidence: string }> }>(
      `/meetings/${encodeURIComponent(meetingId)}/speakers/auto-map`,
      { method: "POST" }
    ),

  getParticipantAnalytics: (meetingId: string) =>
    apiFetch<import("./types").ParticipantAnalyticsResponse>(
      `/meetings/${encodeURIComponent(meetingId)}/analytics/participants`
    ),

  syncMeetingParticipants: (meetingId: string) =>
    apiFetch<import("./types").ParticipantAnalyticsResponse>(
      `/meetings/${encodeURIComponent(meetingId)}/analytics/sync-participants`,
      { method: "POST" }
    ),

  getAdminHealth: () =>
    apiFetch<{
      organization_id: string;
      status: "healthy" | "degraded";
      failed_ingest_count: number;
      failed_summary_count: number;
      failed_ingest_jobs: Array<{ job_id?: string; meeting_id?: string; error?: string; updated_at?: string }>;
      failed_summaries: Array<{ meeting_id?: string; error?: string; generated_at?: string; model?: string }>;
    }>("/admin/health"),

  reconcileIngest: () =>
    apiFetch<{ checked: number; synced: number; failed: number }>("/admin/ingest/reconcile", {
      method: "POST",
    }),
};

export function getTranscriptionWsUrl(wsPath: string): string {
  const base = API_BASE.replace(/^http/, "ws");
  return `${base}${wsPath}`;
}

export function roleHomePath(role: Role): string {
  if (role === "admin") return "/dashboard/admin";
  if (role === "manager") return "/dashboard/manager";
  return "/dashboard/employee";
}

export function formatSecondsClock(seconds: number | null | undefined): string {
  if (seconds == null || seconds < 0) return "--:--:--";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  return [h, m, s].map((v) => String(v).padStart(2, "0")).join(":");
}

export function getGreeting(): string {
  const istHour = Number(
    new Intl.DateTimeFormat("en-US", {
      hour: "numeric",
      hour12: false,
      timeZone: "Asia/Kolkata",
    }).format(new Date())
  );
  if (istHour < 12) return "Good morning";
  if (istHour < 17) return "Good afternoon";
  return "Good evening";
}

export function formatTodayIst(): string {
  return new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    timeZone: "Asia/Kolkata",
  }).format(new Date());
}
