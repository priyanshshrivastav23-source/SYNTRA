"use client";

import { useRef, useState } from "react";
import { AlertCircle, Plus, X } from "lucide-react";

const STRICT_EMAIL_RE = /^[A-Za-z0-9](?:[A-Za-z0-9._%+\-]{0,62}[A-Za-z0-9])?@(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$/;

const AVATAR_COLORS = [
  "bg-blue-100 text-blue-700",
  "bg-cyan-100 text-cyan-700",
  "bg-amber-100 text-amber-700",
  "bg-emerald-100 text-emerald-700",
  "bg-indigo-100 text-indigo-700",
];

function getInitial(email: string): string {
  return (email.trim()[0] || "?").toUpperCase();
}

function getAvatarTone(email: string): string {
  let hash = 0;
  for (let i = 0; i < email.length; i += 1) {
    hash = (hash + email.charCodeAt(i)) % AVATAR_COLORS.length;
  }
  return AVATAR_COLORS[hash];
}

function validateEmailReason(raw: string): string | null {
  const value = raw.trim();
  if (!value) return "Email address is empty.";
  if (/\s/.test(value)) return "Email address cannot contain spaces.";
  if (!value.includes("@")) return "Invalid email address: missing '@' symbol.";
  const parts = value.split("@");
  if (parts.length !== 2) return "Invalid email address: contains multiple '@' symbols.";
  const [local, domain] = parts;
  if (!local) return "Invalid email address: missing username before '@'.";
  if (local.includes("..")) return "Invalid email address: consecutive dots are not allowed.";
  if (!domain || !domain.includes(".")) return "Invalid email address: missing domain extension (e.g. .com).";
  if (domain.includes("..")) return "Invalid email address: invalid domain format.";
  if (!STRICT_EMAIL_RE.test(value)) {
    return "Invalid email address. Please enter a valid email address before adding this recipient.";
  }
  return null;
}

interface InvalidChip {
  id: string;
  value: string;
  reason: string;
}

interface EmailChipInputProps {
  emails: string[];
  onChange: (emails: string[]) => void;
  onInvalidCountChange?: (count: number) => void;
  placeholder?: string;
}

export function EmailChipInput({
  emails,
  onChange,
  onInvalidCountChange,
  placeholder = "Type an email address and press Enter",
}: EmailChipInputProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState("");
  const [invalidChips, setInvalidChips] = useState<InvalidChip[]>([]);
  const [exitingKeys, setExitingKeys] = useState<Record<string, boolean>>({});
  const [inlineNote, setInlineNote] = useState<string | null>(null);

  function updateInvalid(nextInvalid: InvalidChip[]) {
    setInvalidChips(nextInvalid);
    onInvalidCountChange?.(nextInvalid.length);
  }

  function addCandidates(rawList: string[]) {
    const nextValid = [...emails];
    const nextInvalid = [...invalidChips];
    const duplicates: string[] = [];

    for (const raw of rawList) {
      const cleaned = raw.trim();
      if (!cleaned) continue;
      const lower = cleaned.toLowerCase();
      const reason = validateEmailReason(cleaned);

      if (reason) {
        if (!nextInvalid.some((c) => c.value.toLowerCase() === lower)) {
          nextInvalid.push({
            id: `inv_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
            value: cleaned,
            reason,
          });
        }
        continue;
      }

      if (nextValid.includes(lower)) {
        duplicates.push(lower);
        continue;
      }
      nextValid.push(lower);
    }

    if (nextValid.length !== emails.length) onChange(nextValid);
    if (nextInvalid.length !== invalidChips.length) updateInvalid(nextInvalid);

    if (duplicates.length > 0) {
      setInlineNote(`Duplicate skipped: ${duplicates.slice(0, 3).join(", ")}`);
    } else if (nextInvalid.length > invalidChips.length) {
      setInlineNote("Fix or remove highlighted invalid email(s) before submitting.");
    } else {
      setInlineNote(null);
    }
  }

  function commitDraft() {
    if (!draft.trim()) return;
    const parts = draft.split(/[\s,;]+/).filter(Boolean);
    addCandidates(parts);
    setDraft("");
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      commitDraft();
      return;
    }
    if (e.key === "Backspace" && !draft) {
      if (invalidChips.length > 0) {
        removeInvalidChip(invalidChips[invalidChips.length - 1].id);
      } else if (emails.length > 0) {
        removeValidEmail(emails[emails.length - 1]);
      }
    }
  }

  function handlePaste(e: React.ClipboardEvent<HTMLInputElement>) {
    const text = e.clipboardData.getData("text");
    if (!text) return;
    if (/[\s,;\n]/.test(text)) {
      e.preventDefault();
      addCandidates(text.split(/[\s,;\n]+/).filter(Boolean));
      setDraft("");
    }
  }

  function removeValidEmail(target: string) {
    setExitingKeys((prev) => ({ ...prev, [target]: true }));
    window.setTimeout(() => {
      onChange(emails.filter((item) => item !== target));
      setExitingKeys((prev) => {
        const copy = { ...prev };
        delete copy[target];
        return copy;
      });
      setInlineNote(null);
    }, 130);
  }

  function removeInvalidChip(id: string) {
    setExitingKeys((prev) => ({ ...prev, [id]: true }));
    window.setTimeout(() => {
      const next = invalidChips.filter((c) => c.id !== id);
      updateInvalid(next);
      setExitingKeys((prev) => {
        const copy = { ...prev };
        delete copy[id];
        return copy;
      });
      if (next.length === 0) setInlineNote(null);
    }, 130);
  }

  return (
    <div className="space-y-1.5">
      <div
        onClick={() => inputRef.current?.focus()}
        className={`min-h-[48px] w-full rounded-xl border bg-white px-2.5 py-2 flex flex-wrap items-center gap-2 cursor-text transition-colors ${
          invalidChips.length > 0
            ? "border-red-300 focus-within:border-red-500"
            : "border-slate-200 focus-within:border-blue-500"
        }`}
      >
        {emails.map((email) => (
          <span
            key={email}
            className={`inline-flex items-center gap-2 h-8 pl-1.5 pr-2 rounded-lg bg-slate-100 border border-slate-200/80 text-xs font-medium text-slate-800 max-w-full ${
              exitingKeys[email] ? "syntra-chip-exit" : "syntra-chip-enter"
            }`}
          >
            <span
              className={`h-5 w-5 rounded-full text-[10px] font-bold flex items-center justify-center shrink-0 ${getAvatarTone(
                email
              )}`}
            >
              {getInitial(email)}
            </span>
            <span className="truncate max-w-[220px]">{email}</span>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                removeValidEmail(email);
              }}
              className="h-4 w-4 rounded flex items-center justify-center text-slate-400 hover:text-slate-800 hover:bg-slate-200/80 transition-colors shrink-0"
              aria-label={`Remove ${email}`}
            >
              <X className="w-3 h-3" />
            </button>
          </span>
        ))}

        {invalidChips.map((chip) => (
          <span
            key={chip.id}
            title={chip.reason}
            className={`group relative inline-flex items-center gap-1.5 h-8 pl-2 pr-2 rounded-lg bg-red-50 border border-red-300 text-xs font-medium text-red-700 max-w-full ${
              exitingKeys[chip.id] ? "syntra-chip-exit" : "syntra-chip-enter"
            }`}
          >
            <AlertCircle className="w-3.5 h-3.5 text-red-500 shrink-0" />
            <span className="truncate max-w-[220px]">{chip.value}</span>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                removeInvalidChip(chip.id);
              }}
              className="h-4 w-4 rounded flex items-center justify-center text-red-400 hover:text-red-800 hover:bg-red-100 transition-colors shrink-0"
              aria-label={`Remove invalid email ${chip.value}`}
            >
              <X className="w-3 h-3" />
            </button>
            <span className="pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity absolute left-0 bottom-full mb-1.5 z-30 w-64 rounded-lg bg-slate-900 text-white text-[11px] font-normal px-2.5 py-1.5 shadow-lg">
              {chip.reason}
            </span>
          </span>
        ))}

        <div className="flex-1 min-w-[200px] flex items-center gap-2">
          <input
            ref={inputRef}
            type="text"
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              if (inlineNote && invalidChips.length === 0) setInlineNote(null);
            }}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            placeholder={
              emails.length === 0 && invalidChips.length === 0
                ? placeholder
                : "Add another email…"
            }
            className="flex-1 h-7 bg-transparent text-sm text-slate-900 placeholder:text-slate-400 outline-none"
            autoComplete="off"
          />
          {draft.trim() && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                commitDraft();
              }}
              className="h-7 px-2.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-[11px] font-semibold text-slate-700 inline-flex items-center gap-1 shrink-0 transition-colors"
            >
              <Plus className="w-3 h-3" />
              Add
            </button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        {inlineNote ? (
          <span className="text-red-600 font-medium">{inlineNote}</span>
        ) : (
          <span className="text-slate-400">
            Press Enter to add each email. Invalid emails appear in red and block submission.
          </span>
        )}
        <span className="text-slate-500 font-medium tabular-nums">
          {emails.length} valid{invalidChips.length > 0 ? ` · ${invalidChips.length} invalid` : ""}
        </span>
      </div>
    </div>
  );
}
