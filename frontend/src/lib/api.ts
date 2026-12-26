import type {
  AccessRequestItem,
  AdminDashboardData,
  AuthMeResponse,
  EmployeeDashboardData,
  InvitationItem,
  ManagerDashboardData,
  MeetingReport,
  Organization,
  Role,
  Team,
  UserProfile,
} from "./types";

export const API_BASE =
  (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export function getGoogleLoginUrl(entry?: "admin"): string {
  return entry === "admin"
    ? `${API_BASE}/auth/admin/login`
    : `${API_BASE}/auth/google/login?next=frontend`;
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
      if (body?.detail) detail = String(body.detail);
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
      email_restricted?: boolean;
    }>(`/invitations/validate?code=${encodeURIComponent(code)}`),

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
};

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
