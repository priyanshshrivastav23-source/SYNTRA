"use client";

import Link from "next/link";
import { CalendarDays, ExternalLink, FileText, Users, Video } from "lucide-react";
import { useState } from "react";
import type { MeetingItem } from "@/lib/types";
import { useLiveTranscription } from "./LiveTranscriptionContext";
import { MeetingConsentModal } from "./MeetingConsentModal";

interface MeetingListCardProps {
  title: string;
  items: MeetingItem[];
  emptyMessage: string;
  showOwner?: boolean;
  showTeamBadge?: boolean;
  onAssignTeam?: (meeting: MeetingItem) => void;
}

export function MeetingListCard({
  title,
  items,
  emptyMessage,
  showOwner = false,
  showTeamBadge = false,
  onAssignTeam,
}: MeetingListCardProps) {
  const [consentMeeting, setConsentMeeting] = useState<MeetingItem | null>(null);
  const { startMeetingTranscription } = useLiveTranscription();

  return (
    <div className="syntra-card p-5">
      {consentMeeting && (
        <MeetingConsentModal
          meeting={consentMeeting}
          onClose={() => setConsentMeeting(null)}
          onJoinWithTranscription={(opts) =>
            startMeetingTranscription(consentMeeting, opts)
          }
          onJoinWithoutTranscription={() => {
            if (consentMeeting.meeting_link) {
              window.open(consentMeeting.meeting_link, "_blank", "noopener,noreferrer");
            }
          }}
        />
      )}
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-[15px] font-semibold text-slate-900">{title}</h2>
        <span className="text-xs font-medium text-slate-400 tabular-nums">
          {items.length}
        </span>
      </div>

      {items.length === 0 ? (
        <div className="rounded-xl bg-slate-50 border border-dashed border-slate-200 py-10 px-4 text-center">
          <p className="text-sm text-slate-500">{emptyMessage}</p>
        </div>
      ) : (
        <div className="divide-y divide-slate-100">
          {items.map((item, idx) => {
            const key =
              item.conference_record_id || item.meeting_id || `${item.title}-${idx}`;
            const timeText =
              item.status === "completed"
                ? item.actual_start_time_formatted || item.date || "Time unavailable"
                : item.scheduled_start_time_formatted ||
                  item.date ||
                  "Time unavailable";
            const ownerQs = item.owner?.user_id
              ? `?owner_user_id=${encodeURIComponent(item.owner.user_id)}`
              : "";

            return (
              <div
                key={key}
                className="py-3.5 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="flex items-start gap-3 min-w-0 flex-1">
                  <span
                    className={`mt-0.5 h-9 w-9 rounded-xl flex items-center justify-center shrink-0 ${
                      item.status === "completed"
                        ? "bg-emerald-50 text-emerald-600"
                        : "bg-blue-50 text-blue-600"
                    }`}
                  >
                    {item.status === "completed" ? (
                      <Video className="w-4 h-4" />
                    ) : (
                      <CalendarDays className="w-4 h-4" />
                    )}
                  </span>

                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[13px] font-semibold text-slate-900 truncate">
                        {item.title}
                      </span>
                      {showTeamBadge && (
                        <span
                          className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                            item.team_name
                              ? "bg-slate-100 text-slate-700"
                              : "bg-amber-50 text-amber-700"
                          }`}
                        >
                          {item.team_name || "Unassigned"}
                        </span>
                      )}
                      {item.status === "completed" &&
                        item.attended_by_current_user && (
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700">
                            Attended
                          </span>
                        )}
                    </div>

                    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                      <span>{timeText}</span>
                      {item.duration_formatted && (
                        <span>· {item.duration_formatted}</span>
                      )}
                      {typeof item.participant_count === "number" && (
                        <span className="inline-flex items-center gap-1">
                          · <Users className="w-3 h-3" /> {item.participant_count}
                        </span>
                      )}
                      {showOwner && item.owner?.name && (
                        <span>· Owner: {item.owner.name}</span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {onAssignTeam && (
                    <button
                      type="button"
                      onClick={() => onAssignTeam(item)}
                      className="h-8 px-3 rounded-lg border border-slate-200 hover:bg-slate-50 text-xs font-medium text-slate-700 transition-colors"
                    >
                      Assign team
                    </button>
                  )}

                  {item.status === "upcoming" && item.meeting_link && (
                    <button
                      type="button"
                      onClick={() => setConsentMeeting(item)}
                      className="h-8 px-3 rounded-lg bg-blue-50 hover:bg-blue-100 text-blue-700 text-xs font-semibold inline-flex items-center gap-1.5 transition-colors"
                    >
                      Join <ExternalLink className="w-3 h-3" />
                    </button>
                  )}

                  {item.status === "completed" && item.conference_record_id && (
                    <Link
                      href={`/meetings/${encodeURIComponent(
                        item.conference_record_id
                      )}${ownerQs}`}
                      className="h-8 px-3 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-medium inline-flex items-center gap-1.5 transition-colors"
                    >
                      <FileText className="w-3 h-3" />
                      Report
                    </Link>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
