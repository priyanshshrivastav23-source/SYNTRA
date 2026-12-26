"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  Clock,
  Database,
  LogOut,
  RefreshCw,
} from "lucide-react";
import { api, roleHomePath } from "@/lib/api";
import type { AuthMeResponse } from "@/lib/types";
import { SyntraLogo } from "@/components/SyntraLogo";

export default function OnboardingPage() {
  const router = useRouter();
  const [me, setMe] = useState<AuthMeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadStatus() {
    setLoading(true);
    setError(null);
    try {
      const data = await api.authMe();
      if (data.registered && data.status === "active" && data.user) {
        router.replace(roleHomePath(data.user.role));
        return;
      }
      setMe(data);
    } catch {
      router.replace("/login");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadStatus();
  }, []);

  async function handleSignOut() {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    router.replace("/login");
  }

  const isDbIssue =
    me?.status === "database_not_configured" || me?.status === "database_unavailable";
  const isPendingApproval = me?.status === "pending_approval";
  const isRejected = me?.status === "rejected";
  const isUnregistered = me?.status === "pending_role_assignment";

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
            Checking your account status…
          </div>
        ) : error ? (
          <div className="text-sm text-red-600">{error}</div>
        ) : me ? (
          <>
            <div className="flex items-center gap-3 mb-5">
              <span
                className={`h-11 w-11 rounded-2xl flex items-center justify-center shrink-0 ${
                  isDbIssue
                    ? "bg-amber-50 text-amber-600"
                    : me.status === "disabled" || isRejected
                    ? "bg-red-50 text-red-600"
                    : "bg-blue-50 text-blue-600"
                }`}
              >
                {isDbIssue ? (
                  <Database className="w-5 h-5" />
                ) : me.status === "disabled" || isRejected ? (
                  <AlertCircle className="w-5 h-5" />
                ) : (
                  <Clock className="w-5 h-5" />
                )}
              </span>
              <div>
                <h1 className="text-xl font-semibold text-slate-900">
                  {isDbIssue
                    ? "Database unavailable"
                    : isPendingApproval
                    ? "Pending approval"
                    : isRejected
                    ? "Request declined"
                    : me.status === "disabled"
                    ? "Account disabled"
                    : "Join an organization"}
                </h1>
                <p className="text-xs text-slate-500 mt-0.5">
                  {me.google_profile.google_email}
                </p>
              </div>
            </div>

            <p className="text-sm text-slate-600 leading-relaxed">
              {me.message ||
                "Your Google account is verified. Join an organization to access Syntra."}
            </p>

            {isPendingApproval && me.access_request && (
              <div className="mt-5 rounded-xl bg-slate-50 border border-slate-200/80 p-4 text-xs text-slate-600 space-y-1.5">
                <div className="flex justify-between">
                  <span className="text-slate-400">Organization</span>
                  <span className="font-medium text-slate-900">
                    {me.access_request.organization_name}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Requested role</span>
                  <span className="font-medium text-slate-900 capitalize">
                    {me.access_request.requested_role}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-400">Status</span>
                  <span className="font-semibold text-amber-700">Pending</span>
                </div>
              </div>
            )}

            {(isUnregistered || isRejected) && (
              <Link
                href="/join"
                className="mt-6 w-full h-11 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
              >
                {isRejected ? "Submit a new request" : "Join an organization"}
                <ArrowRight className="w-4 h-4" />
              </Link>
            )}

            <div className="mt-5 flex items-center gap-3">
              <button
                type="button"
                onClick={loadStatus}
                className="flex-1 h-10 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 text-sm font-medium inline-flex items-center justify-center gap-2 transition-colors"
              >
                <RefreshCw className="w-4 h-4" />
                Refresh status
              </button>
              <button
                type="button"
                onClick={handleSignOut}
                className="h-10 px-4 rounded-xl border border-slate-200 hover:bg-slate-50 text-slate-700 text-sm font-medium inline-flex items-center gap-2 transition-colors"
              >
                <LogOut className="w-4 h-4" />
                Sign out
              </button>
            </div>
          </>
        ) : null}
      </div>
    </div>
  );
}
