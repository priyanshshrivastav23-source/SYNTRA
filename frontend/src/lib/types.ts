export type Role = "admin" | "manager" | "employee";

export interface GoogleConnectionStatus {
  connected: boolean;
  status: "connected" | "not_connected" | "reconnect_required";
  has_calendar_scope: boolean;
  has_meet_scope: boolean;
  has_gmail_send_scope?: boolean;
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

export type InvitationTemplateId =
  | "professional"
  | "friendly"
  | "short_direct"
  | "formal_corporate";

export interface InvitationTemplate {
  id: InvitationTemplateId;
  label: string;
  description: string;
  subject: string;
  greeting_named: string;
  greeting_generic: string;
  body: string;
}

export interface InvitationItem {
  invitation_id: string;
  organization_id: string;
  code: string | null;
  code_hint?: string | null;
  role: "manager" | "employee";
  email: string | null;
  team_id: string | null;
  team_name?: string | null;
  manager_name?: string | null;
  invited_by?: string | null;
  template_id?: InvitationTemplateId | null;
  max_uses: number;
  used_count: number;
  status: "active" | "pending" | "accepted" | "expired" | "revoked" | "skipped" | "already_member";
  email_status?: "sent" | "gmail_not_connected" | "failed" | null;
  email_error?: string | null;
  gmail_message_id?: string | null;
  delivery_attempts?: number;
  last_attempt_at?: string | null;
  email_sent?: boolean;
  needs_gmail_consent?: boolean;
  manual_invite_code?: string;
  manual_invite_url?: string;
  reason?: string;
  expires_at: string | null;
  accepted_at?: string | null;
  created_by: string | null;
  created_at: string | null;
}

export interface InvitationPreview {
  valid: boolean;
  status: "pending" | "active" | "accepted" | "expired" | "revoked" | "not_found";
  message: string | null;
  organization_name?: string | null;
  team_name?: string | null;
  manager_name?: string | null;
  role?: "manager" | "employee";
  invited_email?: string;
  expires_at?: string | null;
  expires_at_formatted?: string | null;
  signed_in_email?: string | null;
  account_mismatch?: boolean;
}

export interface TeamOverviewMember {
  user_id: string;
  name: string;
  google_email: string;
  picture: string | null;
  role: Role;
  status: string;
  designation?: string;
}

export interface AssignmentHistoryEntry {
  role_label: string;
  user_id: string;
  user_name: string;
  assigned_by: string;
  assigned_at: string;
}

export interface TeamInvitationStats {
  invited_total: number;
  accepted_count: number;
  pending_count: number;
  expired_count: number;
  revoked_count: number;
  failed_count: number;
  active_tracked_total: number;
  is_fully_onboarded: boolean;
}

export interface TeamOverviewItem {
  team_id: string;
  organization_id?: string;
  team_name: string;
  description: string;
  organization_name: string;
  created_at?: string | null;
  reporting_manager: TeamOverviewMember | null;
  spoc: TeamOverviewMember | null;
  spoc_designation?: string;
  managers: TeamOverviewMember[];
  employees: TeamOverviewMember[];
  active_members_count?: number;
  total_members: number;
  assignment_history?: AssignmentHistoryEntry[];
  invitation_stats?: TeamInvitationStats;
  invitations?: (InvitationItem & { employee_name?: string | null })[];
}

export interface NotificationItem {
  notification_id: string;
  type: string;
  title: string;
  message: string;
  related_meeting_id: string | null;
  read_status: boolean;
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
  participant_analytics?: ParticipantAnalyticsResponse;
}

export interface ParticipantActivityEvent {
  event_id: string;
  meeting_id: string;
  participant_id: string;
  participant_name?: string;
  participant_session_id?: string | null;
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
  event_value?: string;
  timestamp: string;
  source: string;
  confidence: string;
}

export interface ParticipantDeviceSession {
  meeting_id: string;
  participant_id: string;
  participant_name: string;
  user_type: string;
  participant_session_id: string;
  join_time: string | null;
  leave_time: string | null;
  device_category: string;
  device_source: string;
  detection_confidence: string;
  detection_status: string;
}

export interface ParticipantOnOffMetrics {
  on_duration_seconds: number | null;
  on_duration_formatted: string | null;
  off_duration_seconds: number | null;
  off_duration_formatted: string | null;
  on_count: number;
  off_count: number;
  current_state: string;
  data_completeness: string;
}

export interface ParticipantActivitySummary {
  meeting_id: string;
  participant_id: string;
  participant_name: string;
  user_type: string;
  identity_type?: string;
  data_source?: string;
  is_meet_participant?: boolean;
  device_category: string;
  experimental_device_estimation?: {
    participant_id: string;
    participant_name: string;
    device_type: "Laptop/Desktop" | "Mobile" | "Unknown";
    display_label: string;
    detection_method: string;
    tile_width: number;
    tile_height: number;
    tile_aspect_ratio: number;
    video_content_width: number;
    video_content_height: number;
    video_content_aspect_ratio: number;
    confidence: number;
    observed_at?: string;
    evidence_frames: number;
    is_estimated: boolean;
  } | null;
  device_sessions: ParticipantDeviceSession[];
  first_join_time: string | null;
  last_leave_time: string | null;
  attendance_duration_seconds: number | null;
  attendance_duration_formatted: string | null;
  mic: ParticipantOnOffMetrics;
  camera: ParticipantOnOffMetrics;
  screen_share?: ParticipantOnOffMetrics;
  captured_event_count?: number;
  data_completeness: string;
  activity_history: ParticipantActivityEvent[];
}

export interface SpeakerAnalyticsEntry {
  speaker_id: string;
  speaking_duration_seconds: number;
  speaking_duration_formatted: string | null;
  speaking_turn_count: number;
  total_words_spoken: number;
  is_estimated: boolean;
  estimation_source: string;
}

export interface ParticipantAnalyticsResponse {
  meeting_id: string;
  participant_sync_status?:
    | "SUCCESS"
    | "ZERO_PARTICIPANTS"
    | "NOT_YET_AVAILABLE"
    | "PERMISSION_DENIED"
    | "NO_MEET_LINK"
    | "LOCAL_ONLY"
    | "FAILED";
  participant_sync_error?: string | null;
  conference_record_id?: string | null;
  meeting_code?: string | null;
  participants: ParticipantActivitySummary[];
  local_observations?: ParticipantActivitySummary[];
  speaking_analytics: SpeakerAnalyticsEntry[];
  activity_timeline: ParticipantActivityEvent[];
  coverage?: {
    total_participants: number;
    mic_cam_captured_count: number;
    mic_cam_coverage_pct: number;
    device_verified_count: number;
    device_coverage_pct: number;
    capture_lost_count: number;
  };
  capability_notice: {
    join_leave_source: string;
    device_detection: string;
    mic_camera_tracking: string;
    speaking_duration: string;
  };
}

export type TranscriptionStatus =
  | "idle"
  | "requesting_permission"
  | "connecting"
  | "recording"
  | "transcribing"
  | "paused"
  | "reconnecting"
  | "finalizing"
  | "fetching_participants"
  | "generating_report"
  | "failed"
  | "completed";

export interface TranscriptionSession {
  session_id: string;
  meeting_id: string;
  organization_id: string;
  initiated_by: string;
  owner_user_id?: string | null;
  team_id?: string | null;
  meeting_title: string;
  meeting_link?: string | null;
  status: TranscriptionStatus;
  started_at: string;
  ended_at?: string | null;
  duration_ms: number;
  transcription_provider: string;
  detected_languages: string[];
  error?: string | null;
}

export interface TranscriptSegment {
  segment_id: string;
  session_id?: string;
  meeting_id: string;
  speaker_id: string;
  start_ms: number;
  end_ms: number;
  start_time: string;
  end_time: string;
  text: string;
  language: string;
  is_final: boolean;
}

export interface MeetingSummaryData {
  meeting_id: string;
  overview: {
    title?: string;
    date?: string;
    duration?: string;
    participants?: string[];
    purpose?: string;
  };
  executive_summary?: string;
  discussion_summary: string;
  key_topics: string[];
  decisions: string[];
  important_points: string[];
  ai_provider?: string;
  processing_status?: "completed" | "failed";
  error?: string | null;
  transcript_segment_count?: number;
  generated_at: string;
  model?: string;
}

export type ActionItemStatus = "Pending" | "In Progress" | "Completed";

export interface ActionItem {
  action_item_id: string;
  meeting_id: string;
  description: string;
  assigned_to: string;
  deadline: string;
  priority: "High" | "Medium" | "Low";
  status: ActionItemStatus;
  transcript_segment_id?: string | null;
  timestamp_label?: string;
  created_at: string;
}
