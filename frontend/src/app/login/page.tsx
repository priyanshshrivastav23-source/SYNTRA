"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import { ArrowRight, ShieldCheck, Video } from "lucide-react";
import { getGoogleLoginUrl } from "@/lib/api";
import { SyntraMark } from "@/components/SyntraLogo";

export default function LoginPage() {
  return (
    <div className="min-h-screen syntra-login-mesh flex items-center justify-center p-4 sm:p-8">
      <motion.div
        initial={{ opacity: 0, y: 18, scale: 0.985 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.45, ease: "easeOut" }}
        className="w-full max-w-[960px] rounded-[28px] bg-black/25 backdrop-blur-2xl border border-white/15 shadow-2xl overflow-hidden grid grid-cols-1 lg:grid-cols-2"
      >
        {/* Left Auth Panel — Simple Sign In */}
        <div className="p-8 sm:p-11 flex flex-col justify-between text-white">
          <Link href="/" className="inline-flex items-center gap-2.5 self-start">
            <span className="h-9 w-9 rounded-xl bg-white/95 flex items-center justify-center shadow-sm">
              <SyntraMark size={20} />
            </span>
            <span className="text-lg font-semibold tracking-tight">Syntra</span>
          </Link>

          <div className="my-12">
            <h1 className="text-3xl sm:text-4xl font-semibold tracking-tight">
              Sign in
            </h1>
            <p className="mt-2.5 text-sm text-white/75 leading-relaxed max-w-sm">
              Continue with Google. Syntra automatically loads your assigned workspace.
            </p>

            <div className="mt-7 space-y-4 max-w-sm">
              <a
                href={getGoogleLoginUrl()}
                className="w-full h-12 rounded-full bg-[#FFA894] hover:bg-[#ff9880] text-slate-950 font-semibold text-sm flex items-center justify-center gap-3 shadow-lg transition-all hover:-translate-y-0.5"
              >
                <svg className="w-5 h-5" viewBox="0 0 24 24" aria-hidden="true">
                  <path
                    fill="#1F2937"
                    d="M21.35 11.1h-9.18v2.92h5.27c-.23 1.24-.93 2.29-1.98 2.99v2.48h3.2c1.87-1.72 2.95-4.26 2.95-7.28 0-.38-.04-.75-.1-1.11z"
                  />
                  <path
                    fill="#1F2937"
                    d="M12.17 21c2.67 0 4.91-.88 6.55-2.39l-3.2-2.48c-.89.6-2.02.95-3.35.95-2.58 0-4.76-1.74-5.54-4.08H3.33v2.56A9.83 9.83 0 0 0 12.17 21z"
                  />
                  <path
                    fill="#1F2937"
                    d="M6.63 13a5.9 5.9 0 0 1 0-3.78V6.66H3.33a9.83 9.83 0 0 0 0 8.9l3.3-2.56z"
                  />
                  <path
                    fill="#1F2937"
                    d="M12.17 5.14c1.45 0 2.75.5 3.78 1.48l2.83-2.83C17.07 2.2 14.84 1.22 12.17 1.22A9.83 9.83 0 0 0 3.33 6.66l3.3 2.56c.78-2.34 2.96-4.08 5.54-4.08z"
                  />
                </svg>
                Continue with Google
              </a>

              <div className="pt-4 border-t border-white/10 text-xs text-white/75 flex items-center justify-between gap-2">
                <span>New to Syntra?</span>
                <Link
                  href="/join"
                  className="font-semibold text-white hover:text-[#FFA894] transition-colors inline-flex items-center gap-1"
                >
                  Join an organization <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          </div>

          <div className="text-xs text-white/55 flex items-center justify-between">
            <Link href="/" className="hover:text-white transition-colors">
              Back to home
            </Link>
            <Link href="/admin/login" className="hover:text-white transition-colors">
              Admin Portal
            </Link>
          </div>
        </div>

        {/* Right Branding Panel */}
        <div className="p-4 sm:p-6 flex flex-col">
          <div className="relative flex-1 rounded-[24px] bg-[#0B0C10] text-white p-9 sm:p-11 flex flex-col justify-between overflow-hidden min-h-[360px]">
            <div className="pointer-events-none absolute -right-16 -top-16 w-72 h-72 flex items-center justify-center">
              <motion.div
                animate={{ scale: [1, 1.08, 1], opacity: [0.22, 0.4, 0.22] }}
                transition={{ duration: 6, repeat: Infinity, ease: "easeInOut" }}
                className="absolute inset-0 rounded-full border border-blue-400/35"
              />
              <motion.div
                animate={{ scale: [1.04, 0.96, 1.04], opacity: [0.25, 0.45, 0.25] }}
                transition={{ duration: 5, repeat: Infinity, ease: "easeInOut" }}
                className="absolute inset-10 rounded-full border border-rose-400/30"
              />
              <div className="h-14 w-14 rounded-2xl bg-white/10 border border-white/15 backdrop-blur-md flex items-center justify-center">
                <Video className="w-6 h-6 text-[#FFA894]" />
              </div>
            </div>

            <div className="relative z-10 mt-auto pt-24">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-[#FFA894]">
                <ShieldCheck className="w-3.5 h-3.5" />
                Meeting Intelligence
              </span>
              <h2 className="mt-3 text-3xl font-semibold tracking-tight leading-tight max-w-xs">
                Clarity across every team call.
              </h2>
              <p className="mt-3 text-sm text-white/65 leading-relaxed max-w-xs">
                Real Google Calendar schedules and Meet attendance sessions,
                secured by organization-level RBAC.
              </p>
            </div>
          </div>
        </div>
      </motion.div>
    </div>
  );
}
