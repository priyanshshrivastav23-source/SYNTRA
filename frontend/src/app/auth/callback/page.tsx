"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, roleHomePath } from "@/lib/api";
import { SyntraMark } from "@/components/SyntraLogo";

function AuthCallbackInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const entry = searchParams.get("entry");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const me = await api.authMe();
        if (!active) return;

        if (entry === "admin") {
          if (me.registered && me.status === "active" && me.user?.role === "admin") {
            router.replace("/dashboard/admin");
            return;
          }
          if (!me.database_available) {
            router.replace("/onboarding");
            return;
          }
          setError(
            "This Google account does not have Admin privileges in Syntra. Admin accounts must be provisioned through the secure organization bootstrap process."
          );
          return;
        }

        if (me.registered && me.status === "active" && me.user) {
          router.replace(roleHomePath(me.user.role));
        } else {
          router.replace("/onboarding");
        }
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Unable to verify your Google session."
        );
      }
    })();
    return () => {
      active = false;
    };
  }, [router, entry]);

  return (
    <div className="min-h-screen syntra-dot-grid flex items-center justify-center p-6">
      <div className="syntra-card p-8 max-w-md w-full text-center">
        <div className="mx-auto mb-5 h-12 w-12 rounded-2xl bg-slate-50 border border-slate-200 flex items-center justify-center">
          <SyntraMark size={24} />
        </div>
        {error ? (
          <>
            <h1 className="text-lg font-semibold text-slate-900">
              {entry === "admin" ? "Admin access denied" : "Sign-in could not be completed"}
            </h1>
            <p className="text-sm text-slate-600 mt-2 leading-relaxed">{error}</p>
            <div className="mt-6 flex items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => router.replace(entry === "admin" ? "/admin/login" : "/login")}
                className="h-10 px-5 rounded-xl bg-slate-900 text-white text-sm font-medium hover:bg-slate-800 transition-colors"
              >
                Return to sign in
              </button>
              <button
                type="button"
                onClick={() => router.replace("/")}
                className="h-10 px-4 rounded-xl border border-slate-200 text-slate-700 text-sm font-medium hover:bg-slate-50 transition-colors"
              >
                Home
              </button>
            </div>
          </>
        ) : (
          <>
            <h1 className="text-lg font-semibold text-slate-900">
              Verifying your Syntra workspace…
            </h1>
            <p className="text-sm text-slate-500 mt-2">
              Checking your organizational role and Google permissions.
            </p>
            <div className="mt-6 h-1.5 w-40 mx-auto rounded-full bg-slate-100 overflow-hidden">
              <div className="h-full w-1/2 rounded-full bg-blue-600 animate-pulse" />
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export default function AuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen syntra-dot-grid flex items-center justify-center text-sm text-slate-500">
          Verifying session…
        </div>
      }
    >
      <AuthCallbackInner />
    </Suspense>
  );
}
