"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ArrowLeft, Building2, CheckCircle2, KeyRound, ShieldCheck } from "lucide-react";
import { api, getGoogleLoginUrl, roleHomePath } from "@/lib/api";
import { SyntraLogo } from "@/components/SyntraLogo";

function JoinOrganizationInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialTab = searchParams.get("tab") === "invite" ? "invite" : "request";
  const initialRole = searchParams.get("role") === "manager" ? "manager" : "employee";

  const [tab, setTab] = useState<"invite" | "request">(initialTab);
  const [orgs, setOrgs] = useState<{ organization_id: string; organization_name: string }[]>([]);
  const [signedInEmail, setSignedInEmail] = useState<string | null>(null);

  // Common fields
  const [fullName, setFullName] = useState("");
  const [workEmail, setWorkEmail] = useState("");

  // Invite tab
  const [inviteCode, setInviteCode] = useState("");
  const [invitePreview, setInvitePreview] = useState<{
    valid: boolean;
    message: string;
    accountMismatch?: boolean;
  } | null>(null);

  // Request tab
  const [organizationId, setOrganizationId] = useState("");
  const [requestedRole, setRequestedRole] = useState<"employee" | "manager">(initialRole);
  const [jobTitle, setJobTitle] = useState("");
  const [department, setDepartment] = useState("");
  const [teamName, setTeamName] = useState("");
  const [teamSize, setTeamSize] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const res = await api.listPublicOrganizations();
        setOrgs(res.organizations);
        if (res.organizations.length === 1) {
          setOrganizationId(res.organizations[0].organization_id);
        }
      } catch {
        // handled cleanly on submit
      }

      try {
        const me = await api.authMe();
        if (me.registered && me.status === "active" && me.user) {
          router.replace(roleHomePath(me.user.role));
          return;
        }
        setSignedInEmail(me.google_profile.google_email);
        setWorkEmail(me.google_profile.google_email);
        if (me.google_profile.name) setFullName(me.google_profile.name);
        if (me.status === "pending_approval") {
          router.replace("/onboarding");
        }
      } catch {
        // Not signed in yet
      }
    })();
  }, [router]);

  async function handleValidateInvite() {
    if (!inviteCode.trim()) return;
    setInvitePreview(null);
    try {
      const res = await api.validateInvitation(inviteCode.trim());
      if (res.valid) {
        setInvitePreview({
          valid: true,
          message: `Valid ${res.role} invite for ${res.organization_name || "organization"}${
            res.team_name ? ` · Team: ${res.team_name}` : ""
          }`,
        });
      } else {
        setInvitePreview({
          valid: false,
          message: res.reason || "Invalid invitation code.",
          accountMismatch: Boolean(res.account_mismatch),
        });
      }
    } catch (err) {
      setInvitePreview({
        valid: false,
        message: err instanceof Error ? err.message : "Could not validate code.",
      });
    }
  }

  async function handleInviteSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!signedInEmail) {
      setError("Please sign in with Google first to redeem an invitation code.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.onboardingRegister({
        requested_role: "employee", // ignored by server; invite record defines actual role
        full_name: fullName.trim() || signedInEmail.split("@")[0],
        invite_code: inviteCode.trim(),
      });
      if (res.status === "active" && res.user) {
        router.replace(roleHomePath(res.user.role));
        return;
      }
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not redeem invitation code.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRequestSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!organizationId) {
      setError("Please select an organization.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.onboardingRegister({
        requested_role: requestedRole,
        full_name: fullName.trim(),
        work_email: workEmail.trim() || undefined,
        organization_id: organizationId,
        job_title: requestedRole === "manager" ? jobTitle.trim() : "",
        department: requestedRole === "manager" ? department.trim() : "",
        team_name: teamName.trim(),
        team_size: requestedRole === "manager" && teamSize.trim() ? Number(teamSize) : null,
      });
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit request.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen syntra-dot-grid py-12 px-4 sm:px-6">
      <div className="max-w-lg mx-auto">
        <div className="flex items-center justify-between mb-8">
          <Link href="/">
            <SyntraLogo size={24} />
          </Link>
          <Link
            href="/login"
            className="text-xs font-medium text-slate-600 hover:text-slate-900 inline-flex items-center gap-1.5"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> Back to sign in
          </Link>
        </div>

        <div className="syntra-paper-card p-7 sm:p-9">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-950">
            Join an organization
          </h1>
          <p className="mt-1.5 text-sm text-slate-500">
            Enter an invitation code or request access for Admin review.
          </p>

          {success ? (
            <div className="mt-6 rounded-2xl bg-emerald-50 border border-emerald-200 p-6 text-center">
              <CheckCircle2 className="w-8 h-8 text-emerald-600 mx-auto mb-2" />
              <h2 className="text-base font-semibold text-emerald-950">
                Access request submitted
              </h2>
              <p className="text-sm text-emerald-800 mt-1">{success}</p>
              <div className="mt-5 flex flex-wrap justify-center gap-3">
                <Link
                  href="/onboarding"
                  className="h-9 px-4 rounded-xl bg-slate-900 text-white text-xs font-semibold inline-flex items-center"
                >
                  View request status
                </Link>
                <Link
                  href="/"
                  className="h-9 px-4 rounded-xl border border-slate-200 bg-white text-xs font-medium inline-flex items-center"
                >
                  Home
                </Link>
              </div>
            </div>
          ) : (
            <>
              {/* Clean two-tab switch */}
              <div className="mt-6 p-1 rounded-xl bg-slate-100 grid grid-cols-2 gap-1 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => {
                    setTab("request");
                    setError(null);
                  }}
                  className={`h-9 rounded-lg inline-flex items-center justify-center gap-1.5 transition-colors ${
                    tab === "request"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  <Building2 className="w-3.5 h-3.5" />
                  Request access
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setTab("invite");
                    setError(null);
                  }}
                  className={`h-9 rounded-lg inline-flex items-center justify-center gap-1.5 transition-colors ${
                    tab === "invite"
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-500 hover:text-slate-800"
                  }`}
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  Use invite code
                </button>
              </div>

              {error && (
                <div className="mt-4 rounded-xl bg-red-50 border border-red-200 px-4 py-2.5 text-xs text-red-700">
                  {error}
                </div>
              )}

              {tab === "invite" ? (
                <form onSubmit={handleInviteSubmit} className="mt-5 space-y-4">
                  {!signedInEmail && (
                    <div className="rounded-xl bg-blue-50 border border-blue-200/80 p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs text-blue-900">
                      <span>Sign in with Google first to redeem your code.</span>
                      <a
                        href={getGoogleLoginUrl()}
                        className="font-semibold underline hover:text-blue-700"
                      >
                        Continue with Google
                      </a>
                    </div>
                  )}

                  <div>
                    <label className="text-xs font-medium text-slate-700">
                      Invitation Code *
                    </label>
                    <div className="mt-1 flex gap-2">
                      <input
                        type="text"
                        required
                        value={inviteCode}
                        onChange={(e) => setInviteCode(e.target.value.toUpperCase())}
                        placeholder="SYN-XXXXXX"
                        className="flex-1 h-10 px-3 rounded-xl border border-slate-200 text-sm font-mono uppercase focus:border-blue-500 outline-none"
                      />
                      <button
                        type="button"
                        onClick={handleValidateInvite}
                        className="h-10 px-4 rounded-xl border border-slate-200 hover:bg-slate-50 text-xs font-medium text-slate-700"
                      >
                        Check
                      </button>
                    </div>
                    {invitePreview && (
                      <div className="mt-1.5 space-y-2">
                        <p
                          className={`text-xs ${
                            invitePreview.valid ? "text-emerald-700" : "text-red-600"
                          }`}
                        >
                          {invitePreview.message}
                        </p>
                        {invitePreview.accountMismatch && (
                          <button
                            type="button"
                            onClick={async () => {
                              try {
                                await api.logout();
                              } catch {
                                // ignore
                              }
                              window.location.href = getGoogleLoginUrl("invite", {
                                selectAccount: true,
                                returnTo: "/join?tab=invite",
                              });
                            }}
                            className="h-8 px-3 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
                          >
                            Switch Google Account
                          </button>
                        )}
                      </div>
                    )}
                  </div>

                  <div>
                    <label className="text-xs font-medium text-slate-700">Full Name *</label>
                    <input
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Your full name"
                      className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm focus:border-blue-500 outline-none"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={submitting || !signedInEmail}
                    className="w-full h-11 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold transition-colors"
                  >
                    {submitting ? "Joining…" : "Join organization"}
                  </button>
                </form>
              ) : (
                <form onSubmit={handleRequestSubmit} className="mt-5 space-y-4">
                  <div>
                    <label className="text-xs font-medium text-slate-700">Organization *</label>
                    <select
                      required
                      value={organizationId}
                      onChange={(e) => setOrganizationId(e.target.value)}
                      className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 bg-white text-sm focus:border-blue-500 outline-none"
                    >
                      <option value="">Select an organization…</option>
                      {orgs.map((org) => (
                        <option key={org.organization_id} value={org.organization_id}>
                          {org.organization_name}
                        </option>
                      ))}
                    </select>
                    {orgs.length === 0 && (
                      <p className="mt-1 text-[11px] text-amber-700">
                        No organizations are currently available. Ensure the backend database is connected.
                      </p>
                    )}
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="text-xs font-medium text-slate-700">Full Name *</label>
                      <input
                        type="text"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Your full name"
                        className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm focus:border-blue-500 outline-none"
                      />
                    </div>
                    <div>
                      <label className="text-xs font-medium text-slate-700">Google Email *</label>
                      <input
                        type="email"
                        required
                        readOnly={Boolean(signedInEmail)}
                        value={workEmail}
                        onChange={(e) => setWorkEmail(e.target.value)}
                        placeholder="you@company.com"
                        className={`mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm outline-none ${
                          signedInEmail ? "bg-slate-50 text-slate-500" : "focus:border-blue-500"
                        }`}
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="text-xs font-medium text-slate-700">
                        Access Requested *
                      </label>
                      <select
                        value={requestedRole}
                        onChange={(e) =>
                          setRequestedRole(e.target.value as "employee" | "manager")
                        }
                        className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 bg-white text-sm focus:border-blue-500 outline-none"
                      >
                        <option value="employee">Employee</option>
                        <option value="manager">Manager</option>
                      </select>
                    </div>
                    <div>
                      <label className="text-xs font-medium text-slate-700">
                        Team Name (optional)
                      </label>
                      <input
                        type="text"
                        value={teamName}
                        onChange={(e) => setTeamName(e.target.value)}
                        placeholder="e.g. Product"
                        className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm focus:border-blue-500 outline-none"
                      />
                    </div>
                  </div>

                  {requestedRole === "manager" && (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
                      <div>
                        <label className="text-xs font-medium text-slate-700">Job Title</label>
                        <input
                          type="text"
                          value={jobTitle}
                          onChange={(e) => setJobTitle(e.target.value)}
                          placeholder="Manager"
                          className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm focus:border-blue-500 outline-none"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-medium text-slate-700">Department</label>
                        <input
                          type="text"
                          value={department}
                          onChange={(e) => setDepartment(e.target.value)}
                          placeholder="Engineering"
                          className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm focus:border-blue-500 outline-none"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-medium text-slate-700">Team Size</label>
                        <input
                          type="number"
                          min={0}
                          max={10000}
                          value={teamSize}
                          onChange={(e) => setTeamSize(e.target.value)}
                          placeholder="8"
                          className="mt-1 w-full h-10 px-3 rounded-xl border border-slate-200 text-sm focus:border-blue-500 outline-none"
                        />
                      </div>
                    </div>
                  )}

                  <div className="flex items-center gap-2 text-[11px] text-slate-500 pt-1">
                    <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>
                      Your selection is only a request. An Admin approves your final role and team.
                    </span>
                  </div>

                  <button
                    type="submit"
                    disabled={submitting || orgs.length === 0}
                    className="w-full h-11 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-sm font-semibold transition-colors"
                  >
                    {submitting ? "Submitting…" : "Submit access request"}
                  </button>
                </form>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function JoinOrganizationPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen syntra-dot-grid flex items-center justify-center text-sm text-slate-500">
          Loading…
        </div>
      }
    >
      <JoinOrganizationInner />
    </Suspense>
  );
}
