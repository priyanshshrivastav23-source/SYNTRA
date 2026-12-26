"use client";

import Link from "next/link";
import { motion } from "framer-motion";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { getGoogleLoginUrl } from "@/lib/api";
import { SyntraMark } from "@/components/SyntraLogo";

export default function AdminLoginPage() {
  return (
    <div className="min-h-screen syntra-login-mesh flex items-center justify-center p-4 sm:p-8">
      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4 }}
        className="w-full max-w-[460px] rounded-[28px] bg-[#0B0C10]/85 backdrop-blur-2xl border border-white/15 shadow-2xl p-8 sm:p-10 text-white"
      >
        <div className="flex items-center justify-between mb-8">
          <Link href="/" className="inline-flex items-center gap-2.5">
            <span className="h-9 w-9 rounded-xl bg-white/95 flex items-center justify-center">
              <SyntraMark size={20} />
            </span>
            <span className="text-lg font-semibold tracking-tight">Syntra</span>
          </Link>
          <span className="text-[10px] font-semibold uppercase tracking-widest px-2.5 py-1 rounded-full bg-blue-500/20 border border-blue-400/30 text-blue-300">
            Admin Portal
          </span>
        </div>

        <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight">
          Administrator sign in
        </h1>
        <p className="mt-2.5 text-sm text-white/70 leading-relaxed">
          Sign in with your bootstrapped organization Admin Google account.
          Syntra verifies your Admin role directly in MongoDB before granting
          access.
        </p>

        <a
          href={getGoogleLoginUrl("admin")}
          className="mt-7 w-full h-12 rounded-full bg-blue-600 hover:bg-blue-500 text-white font-semibold text-sm flex items-center justify-center gap-2.5 shadow-lg transition-colors"
        >
          <ShieldCheck className="w-4 h-4" />
          Continue with Admin Google Account
        </a>

        <div className="mt-6 rounded-2xl bg-white/5 border border-white/10 p-4 text-xs text-white/65 leading-relaxed">
          Public Admin self-registration is disabled. Initial Admin accounts are
          provisioned via <code className="text-white/90">bootstrap_admin.py</code>.
        </div>

        <div className="mt-7 flex items-center justify-between text-xs text-white/60">
          <Link href="/login" className="inline-flex items-center gap-1.5 hover:text-white transition-colors">
            <ArrowLeft className="w-3.5 h-3.5" /> Standard sign in
          </Link>
          <Link href="/" className="hover:text-white transition-colors">
            Home
          </Link>
        </div>
      </motion.div>
    </div>
  );
}
