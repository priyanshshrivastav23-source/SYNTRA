export type Role = "admin" | "manager" | "employee";

export interface GoogleConnectionStatus {
  connected: boolean;
  status: "connected" | "not_connected" | "reconnect_required";
  has_calendar_scope: boolean;
  has_meet_scope: boolean;
  needs_reconnect: boolean;
}

export interface Organization {
  organization_id: string;
  organization_name: string;
  timezone: string;
  created_at: string | null;
}

export interface UserProfile {
  user_id: string;
  google_email: string;
  name: string;
  picture: string | null;
  google_sub: string | null;
  organization_id: string;
  role: Role;
  team_ids: string[];
  status: "active" | "invited" | "disabled";
  created_at: string | null;
  google_connection?: GoogleConnectionStatus;
}

export interface Team {
  team_id: string;
  organization_id: string;
  team_name: string;
  description: string;
  manager_ids: string[];
  employee_ids: string[];
  created_at: string | null;
  managers?: UserProfile[];
  employees?: UserProfile[];
  assigned_meeting_keys?: string[];
}

export interface AccessRequestItem {
  request_id: string;
  organization_id: string | null;
  organization_name: string;
  work_email: string;
  full_name: string;
  requested_role: "manager" | "employee";
  job_title: string;
  department: string;
  team_name: string;
  team_size: number | null;
  invite_code_used: string | null;
  approved_role?: "manager" | "employee" | null;
  status: "pending" | "approved" | "rejected";
  rejection_reason: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string | null;
}

export interface InvitationItem {
  invitation_id: string;
  organization_id: string;
  code: string;
  role: "manager" | "employee";
  email: string | null;
  team_id: string | null;
  max_uses: number;
  used_count: number;
  status: "active" | "accepted" | "revoked";
  expires_at: string | null;
  created_by: string | null;
  created_at: string | null;
}

export interface AuthMeResponse {
  authenticated: boolean;
  registered: boolean;
  database_available: boolean;
  status:
    | "active"
    | "pending_approval"
    | "rejected"
    | "pending_role_assignment"
    | "disabled"
    | "database_not_configured"
    | "database_unavailable";
  google_profile: {
    google_email: string;
    name: string;
    picture: string | null;
    google_sub: string | null;
  };
  google_connection: GoogleConnectionStatus;
  user: UserProfile | null;
  organization: Organization | null;
  teams: Team[];
  permissions: string[];
  access_request?: AccessRequestItem | null;
  message?: string;
}

export interface MeetingOwner {
  user_id: string;
  name: string | null;
  google_email: string;
  role?: string;
}

export interface MeetingItem {
  source: "calendar" | "meet";
  status: "upcoming" | "completed";
  meeting_id?: string | null;
  conference_record_id?: string | null;
  meeting_code?: string | null;
  meeting_uri?: string | null;
  meeting_link?: string | null;
  is_google_meet?: boolean;
  title: string;
  calendar_matched?: boolean;
  date: string | null;
  timezone: string;
  scheduled_start_time?: string | null;
  scheduled_start_time_formatted?: string | null;
  scheduled_end_time?: string | null;
  scheduled_end_time_formatted?: string | null;
  actual_start_time?: string | null;
  actual_start_time_formatted?: string | null;
  actual_end_time?: string | null;
  actual_end_time_formatted?: string | null;
  duration_seconds?: number | null;
  duration_formatted?: string | null;
  is_all_day?: boolean;
  organizer?: { email?: string; displayName?: string };
  invited_attendees_count?: number;
  participant_count?: number | null;
  report_available?: boolean;
  attended_by_current_user?: boolean | null;
  owner?: MeetingOwner | null;
  team_id: string | null;
  team_name: string | null;
  assignment_status: "assigned" | "unassigned";
}

export interface EmployeeDashboardData {
  role: Role;
  user: UserProfile;
  organization: Organization | null;
  teams: Team[];
  google_connection: GoogleConnectionStatus;
  google_error: string | null;
  summary: {
    upcoming_count: number;
    tomorrow_count: number;
    completed_count: number;
    assigned_teams_count: number;
  };
  next_upcoming_meeting: MeetingItem | null;
  upcoming_meetings: MeetingItem[];
  tomorrow_meetings: MeetingItem[];
  last_attended_meeting: MeetingItem | null;
  last_attended_note: string | null;
  completed_meetings: MeetingItem[];
}

export interface ManagerDashboardData {
  role: "manager";
  user: UserProfile;
  organization: Organization | null;
  teams: Team[];
  team_members: UserProfile[];
  google_connection: GoogleConnectionStatus;
  google_error: string | null;
  summary: {
    assigned_teams_count: number;
    team_members_count: number;
    upcoming_count: number;
    completed_count: number;
    reports_available_count: number;
  };
  upcoming_meetings: MeetingItem[];
  completed_meetings: MeetingItem[];
}

export interface AccountConnectionEntry {
  user_id: string;
  name: string | null;
  google_email: string;
  role: Role;
  google_connection: GoogleConnectionStatus;
  error: string | null;
}

export interface AdminDashboardData {
  role: "admin";
  user: UserProfile;
  organization: Organization | null;
  summary: {
    total_admins: number;
    total_managers: number;
    total_teams: number;
    total_employees: number;
    pending_access_requests_count?: number;
    active_invitations_count?: number;
    upcoming_count: number;
    completed_count: number;
    connected_accounts_count: number;
  };
  managers: UserProfile[];
  employees: UserProfile[];
  teams: Team[];
  account_statuses: AccountConnectionEntry[];
  upcoming_meetings: MeetingItem[];
  completed_meetings: MeetingItem[];
}

export interface ParticipantSession {
  session_id: string | null;
  join_time: string | null;
  join_time_formatted: string | null;
  leave_time: string | null;
  leave_time_formatted: string | null;
  duration_seconds: number | null;
  duration_formatted: string | null;
}

export interface ReportParticipant {
  participant_id: string | null;
  name: string | null;
  resource_name: string | null;
  user_type: "signedin" | "anonymous" | "phone" | "unknown";
  identifier: string | null;
  first_join_time: string | null;
  first_join_time_formatted: string | null;
  last_leave_time: string | null;
  last_leave_time_formatted: string | null;
  is_current_user?: boolean;
  total_attendance_duration: {
    duration_seconds: number | null;
    duration_formatted: string | null;
  };
  total_sessions: number;
  sessions: ParticipantSession[];
}

export interface MeetingReport {
  meeting: {
    conference_record_id: string;
    space: string | null;
    meeting_code: string | null;
    meeting_uri: string | null;
    calendar_matched: boolean;
    title: string;
    date: string | null;
    timezone: string;
    team_id?: string | null;
    organizer: { email?: string; displayName?: string };
    scheduled_timing: {
      scheduled_start_time?: string;
      scheduled_start_time_formatted?: string | null;
      scheduled_end_time?: string;
      scheduled_end_time_formatted?: string | null;
      scheduled_start_date?: string;
      scheduled_end_date?: string;
    };
    actual_timing: {
      actual_start_time: string | null;
      actual_start_time_formatted: string | null;
      actual_end_time: string | null;
      actual_end_time_formatted: string | null;
    };
    duration: {
      duration_seconds: number | null;
      duration_formatted: string | null;
    };
  };
  invited_attendees: {
    name: string | null;
    email: string | null;
    status: string | null;
  }[];
  participants_summary: {
    total_participants: number;
  };
  participants: ReportParticipant[];
}
