"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  LogOut,
  ShieldCheck,
  Users,
} from "lucide-react";
import { api, getGoogleLoginUrl, roleHomePath } from "@/lib/api";
import type { InvitationPreview } from "@/lib/types";
import { SyntraLogo } from "@/components/SyntraLogo";

function AcceptInvitationInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";

  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [accepting, setAccepting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const returnPath = `/invitations/accept?token=${encodeURIComponent(token)}`;
  const googleSignInUrl = getGoogleLoginUrl("invite", {
    selectAccount: true,
    returnTo: returnPath,
  });

  useEffect(() => {
    if (!token) {
      setLoading(false);
      setError("Invitation token is missing from the link.");
      return;
    }
    let active = true;
    (async () => {
      try {
        const res = await api.previewInvitation(token);
        if (active) setPreview(res);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Could not load invitation.");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [token]);

  async function handleAccept() {
    setAccepting(true);
    setError(null);
    try {
      const res = await api.acceptInvitation(token);
      router.replace(roleHomePath(res.user.role));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to accept invitation.");
    } finally {
      setAccepting(false);
    }
  }

  async function handleSwitchAccount() {
    try {
      await api.logout();
    } catch {
      // continue to account picker regardless
    }
    window.location.href = googleSignInUrl;
  }

  return (
    <div className="min-h-screen syntra-dot-grid flex flex-col items-center justify-center p-6">
      <div className="mb-8">
        <Link href="/">
          <SyntraLogo size={26} />
        </Link>
      </div>

      <div className="syntra-paper-card max-w-md w-full p-8">
        {loading ? (
          <div className="text-center py-8 text-sm text-slate-500">
            Validating invitation link…
          </div>
        ) : !preview || (!preview.valid && !error) ? (
          <div className="text-center space-y-4">
            <AlertTriangle className="w-9 h-9 text-amber-500 mx-auto" />
            <h1 className="text-xl font-semibold text-slate-900">
              {preview?.status === "accepted"
                ? "Invitation already used"
                : preview?.status === "expired"
                ? "Invitation expired"
                : preview?.status === "revoked"
                ? "Invitation revoked"
                : "Invalid invitation"}
            </h1>
            <p className="text-sm text-slate-600 leading-relaxed">
              {error || preview?.message || "Please contact your organization Admin for a new invitation link."}
            </p>
            <div className="flex justify-center gap-3 pt-2">
              <Link
                href="/login"
                className="h-10 px-5 rounded-xl bg-slate-900 text-white text-xs font-semibold inline-flex items-center"
              >
                Go to Sign in
              </Link>
              <Link
                href="/"
                className="h-10 px-4 rounded-xl border border-slate-200 text-xs font-medium inline-flex items-center"
              >
                Home
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-5">
            <div className="flex items-center gap-3">
              <span className="h-11 w-11 rounded-2xl bg-blue-50 text-blue-600 flex items-center justify-center shrink-0">
                <Users className="w-5 h-5" />
              </span>
              <div>
                <h1 className="text-xl font-semibold text-slate-900">
                  Team Invitation
                </h1>
                <p className="text-xs text-slate-500">
                  {preview.organization_name || "Syntra Organization"}
                </p>
              </div>
            </div>

            <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-4 text-xs space-y-2">
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Team</span>
                <span className="font-semibold text-slate-900">{preview.team_name || "—"}</span>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Manager</span>
                <span className="font-medium text-slate-900">
                  {preview.manager_name || "To be assigned"}
                </span>
              </div>
              <div className="flex justify-between gap-3">
                <span className="text-slate-500">Invited email</span>
                <span className="font-mono text-slate-900">{preview.invited_email}</span>
              </div>
              {preview.expires_at_formatted && (
                <div className="flex justify-between gap-3">
                  <span className="text-slate-500">Expires</span>
                  <span className="text-slate-700">{preview.expires_at_formatted}</span>
                </div>
              )}
            </div>

            {error && (
              <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-xs text-red-700">
                {error}
              </div>
            )}

            {!preview.signed_in_email ? (
              <div className="space-y-3">
                <div className="flex items-start gap-2 text-xs text-slate-600">
                  <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    Sign in with <strong>{preview.invited_email}</strong> to verify your identity and join the team.
                  </span>
                </div>
                <a
                  href={googleSignInUrl}
                  className="w-full h-11 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold inline-flex items-center justify-center transition-colors"
                >
                  Choose Google Account & Continue
                </a>
              </div>
            ) : preview.account_mismatch ? (
              <div className="space-y-3">
                <div className="rounded-xl bg-amber-50 border border-amber-200 p-4 text-xs text-amber-900 space-y-1">
                  <div className="font-semibold flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                    Google account mismatch
                  </div>
                  <p>
                    You are currently signed in as <strong>{preview.signed_in_email}</strong>,
                    but this invitation was sent to <strong>{preview.invited_email}</strong>.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleSwitchAccount}
                  className="w-full h-11 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                >
                  <LogOut className="w-4 h-4" />
                  Switch Google Account
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3.5 py-2.5 text-xs text-emerald-800 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                  <span>
                    Verified as <strong>{preview.signed_in_email}</strong>
                  </span>
                </div>
                <button
                  type="button"
                  disabled={accepting}
                  onClick={handleAccept}
                  className="w-full h-11 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-sm font-semibold transition-colors"
                >
                  {accepting ? "Joining team…" : `Accept & Join ${preview.team_name || "Team"}`}
                </button>
                <button
                  type="button"
                  onClick={handleSwitchAccount}
                  className="w-full h-9 text-xs font-medium text-slate-500 hover:text-slate-800"
                >
                  Use a different Google account
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default function AcceptInvitationPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen syntra-dot-grid flex items-center justify-center text-sm text-slate-500">
          Loading invitation…
        </div>
      }
    >
      <AcceptInvitationInner />
    </Suspense>
  );
}
