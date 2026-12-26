"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { motion } from "framer-motion";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import {
  ArrowRight,
  CalendarDays,
  Check,
  Clock,
  Lock,
  ShieldCheck,
  Timer,
  Users,
  Video,
} from "lucide-react";
import { SyntraLogo, SyntraMark } from "@/components/SyntraLogo";

export default function LandingPage() {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const ctx = gsap.context(() => {
      gsap.to(".hero-float-left", {
        y: -18,
        rotation: -4,
        scrollTrigger: {
          trigger: ".hero-stage",
          start: "top top",
          end: "bottom top",
          scrub: 1.2,
        },
      });
      gsap.to(".hero-float-right", {
        y: 20,
        rotation: 5,
        scrollTrigger: {
          trigger: ".hero-stage",
          start: "top top",
          end: "bottom top",
          scrub: 1.2,
        },
      });
      gsap.to(".hero-float-bottom", {
        y: -24,
        scrollTrigger: {
          trigger: ".hero-stage",
          start: "top top",
          end: "bottom top",
          scrub: 1,
        },
      });
      gsap.to(".orbital-ring-outer", {
        rotation: 180,
        transformOrigin: "50% 50%",
        ease: "none",
        scrollTrigger: {
          trigger: "#architecture",
          start: "top bottom",
          end: "bottom top",
          scrub: 1.4,
        },
      });
      gsap.to(".orbital-ring-inner", {
        rotation: -140,
        transformOrigin: "50% 50%",
        ease: "none",
        scrollTrigger: {
          trigger: "#architecture",
          start: "top bottom",
          end: "bottom top",
          scrub: 1.4,
        },
      });
      gsap.from(".reveal-card", {
        y: 28,
        opacity: 0,
        scale: 0.97,
        duration: 0.65,
        stagger: 0.1,
        ease: "power2.out",
        scrollTrigger: {
          trigger: "#features",
          start: "top 80%",
          once: true,
        },
      });
    }, rootRef);

    return () => ctx.revert();
  }, []);

  return (
    <div ref={rootRef} className="min-h-screen bg-white text-slate-900 overflow-x-clip">
      {/* Top Navbar */}
      <header className="sticky top-0 z-40 h-16 bg-white/85 backdrop-blur-md border-b border-slate-100">
        <div className="max-w-[1280px] mx-auto h-full px-6 flex items-center justify-between">
          <Link href="/">
            <SyntraLogo size={24} />
          </Link>

          <nav className="hidden md:flex items-center gap-8 text-[13px] font-medium text-slate-600">
            <a href="#features" className="hover:text-slate-950 transition-colors">
              Features
            </a>
            <a href="#architecture" className="hover:text-slate-950 transition-colors">
              Architecture
            </a>
            <a href="#roles" className="hover:text-slate-950 transition-colors">
              Roles
            </a>
            <a href="#how-it-works" className="hover:text-slate-950 transition-colors">
              How it works
            </a>
          </nav>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="text-[13px] font-medium text-slate-700 hover:text-slate-950 px-3 py-1.5 transition-colors"
            >
              Sign in
            </Link>
            <Link
              href="/login"
              className="text-[13px] font-medium text-slate-900 bg-white border border-slate-200 hover:border-slate-300 hover:bg-slate-50 px-4 py-1.5 rounded-full shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-colors"
            >
              Get started
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Stage (dotted grid + floating corner cards inspired by reference) */}
      <section className="hero-stage syntra-dot-grid relative min-h-[82vh] flex items-center justify-center px-6 py-20 overflow-hidden border-b border-slate-100">
        {/* Top-left sticky note + checkmark badge */}
        <motion.div
          initial={{ opacity: 0, x: -30, rotate: -6 }}
          animate={{ opacity: 1, x: 0, rotate: -5 }}
          transition={{ duration: 0.7, ease: "easeOut" }}
          className="hero-float-left hidden lg:block absolute top-14 left-10 xl:left-16 w-[210px]"
        >
          <div className="syntra-sticky rounded-lg p-4 text-[13px] leading-snug text-amber-950 font-medium relative">
            <span className="absolute -top-2.5 left-1/2 -translate-x-1/2 h-4 w-4 rounded-full bg-red-500 shadow-md border border-red-600" />
            Track scheduled Calendar events against real Meet attendance — zero guesswork.
          </div>
          <div className="ml-8 -mt-5 relative z-10 h-14 w-14 rounded-2xl bg-white shadow-xl border border-slate-100 flex items-center justify-center">
            <span className="h-9 w-9 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-inner">
              <Check className="w-5 h-5 stroke-[2.5]" />
            </span>
          </div>
        </motion.div>

        {/* Top-right Reminders card + stopwatch badge */}
        <motion.div
          initial={{ opacity: 0, x: 30, rotate: 6 }}
          animate={{ opacity: 1, x: 0, rotate: 5 }}
          transition={{ duration: 0.7, delay: 0.08, ease: "easeOut" }}
          className="hero-float-right hidden lg:block absolute top-16 right-8 xl:right-16 w-[240px]"
        >
          <div className="absolute -left-10 top-6 h-14 w-14 rounded-2xl bg-white shadow-xl border border-slate-100 flex items-center justify-center -rotate-6 z-10">
            <Timer className="w-7 h-7 text-slate-800" />
          </div>
          <div className="syntra-paper-card p-4">
            <div className="flex items-center justify-between text-[11px] font-semibold text-slate-500 mb-3">
              <span>Live Schedule</span>
              <span className="text-blue-600">IST</span>
            </div>
            <div className="rounded-xl bg-slate-50 border border-slate-100 p-3">
              <div className="text-xs font-semibold text-slate-900">Google Calendar Sync</div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                Upcoming & tomorrow views
              </div>
              <div className="mt-2.5 inline-flex items-center gap-1.5 rounded-md bg-blue-50 text-blue-700 px-2 py-0.5 text-[10px] font-semibold">
                <Clock className="w-3 h-3" />
                Asia/Kolkata
              </div>
            </div>
          </div>
        </motion.div>

        {/* Bottom-left Meeting Timeline card */}
        <motion.div
          initial={{ opacity: 0, y: 36, rotate: -3 }}
          animate={{ opacity: 1, y: 0, rotate: -3 }}
          transition={{ duration: 0.75, delay: 0.14, ease: "easeOut" }}
          className="hero-float-bottom hidden lg:block absolute bottom-10 left-12 xl:left-24 w-[270px]"
        >
          <div className="syntra-paper-card p-4">
            <div className="text-xs font-semibold text-slate-900 mb-3">Session Attendance</div>
            <div className="space-y-2.5">
              <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                <div className="flex items-center justify-between text-[11px] font-medium text-slate-700">
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-cyan-500" />
                    Individual join/leave
                  </span>
                  <span className="text-slate-400">REST v2</span>
                </div>
                <div className="mt-2 h-1.5 rounded-full bg-slate-200 overflow-hidden">
                  <div className="h-full w-4/5 rounded-full bg-cyan-500" />
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                <div className="flex items-center justify-between text-[11px] font-medium text-slate-700">
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-emerald-500" />
                    Real duration sums
                  </span>
                  <span className="text-slate-400">UTC + IST</span>
                </div>
                <div className="mt-2 h-1.5 rounded-full bg-slate-200 overflow-hidden">
                  <div className="h-full w-full rounded-full bg-emerald-500" />
                </div>
              </div>
            </div>
          </div>
        </motion.div>

        {/* Bottom-right Integrations card */}
        <motion.div
          initial={{ opacity: 0, y: 36, rotate: 4 }}
          animate={{ opacity: 1, y: 0, rotate: 4 }}
          transition={{ duration: 0.75, delay: 0.2, ease: "easeOut" }}
          className="hero-float-bottom hidden lg:block absolute bottom-10 right-12 xl:right-24 w-[250px]"
        >
          <div className="syntra-paper-card p-4">
            <div className="text-xs font-semibold text-slate-900 mb-3">
              Connected APIs & RBAC
            </div>
            <div className="flex items-center justify-between gap-2">
              <div className="h-14 flex-1 rounded-2xl bg-slate-50 border border-slate-200/70 flex items-center justify-center shadow-sm">
                <CalendarDays className="w-6 h-6 text-blue-600" />
              </div>
              <div className="h-14 flex-1 rounded-2xl bg-slate-50 border border-slate-200/70 flex items-center justify-center shadow-sm">
                <Video className="w-6 h-6 text-emerald-600" />
              </div>
              <div className="h-14 flex-1 rounded-2xl bg-slate-50 border border-slate-200/70 flex items-center justify-center shadow-sm">
                <ShieldCheck className="w-6 h-6 text-amber-600" />
              </div>
            </div>
          </div>
        </motion.div>

        {/* Centered Hero Copy */}
        <div className="relative z-10 max-w-3xl mx-auto text-center">
          <motion.div
            initial={{ opacity: 0, scale: 0.85, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="mx-auto mb-8 h-16 w-16 rounded-2xl bg-white border border-slate-200/80 shadow-[0_14px_34px_-12px_rgba(15,23,42,0.18)] flex items-center justify-center"
          >
            <SyntraMark size={30} />
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.06 }}
            className="text-[44px] sm:text-[60px] lg:text-[68px] font-semibold tracking-[-0.035em] leading-[1.04]"
          >
            <span className="block text-slate-950">Syntra meets, tracks,</span>
            <span className="block text-slate-400">and understands</span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.14 }}
            className="mt-6 text-[16px] sm:text-[18px] text-slate-600 max-w-xl mx-auto leading-relaxed"
          >
            Enterprise meeting intelligence built on real Google Calendar events,
            Google Meet attendance sessions, and strict role-based access control.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: 0.22 }}
            className="mt-9 flex flex-wrap items-center justify-center gap-3"
          >
            <Link
              href="/login"
              className="inline-flex items-center gap-2 h-12 px-7 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-[14px] font-semibold shadow-[0_10px_24px_-8px_rgba(37,99,235,0.65)] transition-all hover:-translate-y-0.5"
            >
              Continue with Google
              <ArrowRight className="w-4 h-4" />
            </Link>
            <a
              href="#how-it-works"
              className="inline-flex items-center gap-2 h-12 px-6 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-800 text-[14px] font-medium transition-colors"
            >
              How it works
            </a>
          </motion.div>
        </div>
      </section>

      {/* Core Capabilities */}
      <section id="features" className="max-w-[1200px] mx-auto px-6 py-24">
        <div className="max-w-2xl mb-14">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-600 mb-3">
            Built on Real Google APIs
          </p>
          <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-950">
            Separate what was scheduled from what actually happened.
          </h2>
          <p className="mt-4 text-slate-600 leading-relaxed">
            Every view in Syntra connects directly to Google Calendar v3 and Google Meet
            REST API v2 — keeping organizational metadata cleanly isolated in MongoDB.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {[
            {
              icon: <CalendarDays className="w-5 h-5 text-blue-600" />,
              bg: "bg-blue-50",
              title: "Calendar Intelligence",
              desc: "View upcoming meetings, tomorrow's schedule in IST, organizers, invited attendees, and linked Google Meet rooms.",
            },
            {
              icon: <Video className="w-5 h-5 text-cyan-600" />,
              bg: "bg-cyan-50",
              title: "Actual Meet Sessions",
              desc: "Retrieve completed conference records, participant identities, and every individual join/leave session to compute real duration.",
            },
            {
              icon: <ShieldCheck className="w-5 h-5 text-amber-600" />,
              bg: "bg-amber-50",
              title: "Backend-Enforced RBAC",
              desc: "Authentication and authorization remain separate. Admins govern teams and roles; Managers and Employees only see permitted data.",
            },
          ].map((feat) => (
            <div key={feat.title} className="reveal-card syntra-card p-6 hover:shadow-md transition-shadow">
              <div className={`h-11 w-11 rounded-xl ${feat.bg} flex items-center justify-center mb-5`}>
                {feat.icon}
              </div>
              <h3 className="text-lg font-semibold text-slate-900">{feat.title}</h3>
              <p className="mt-2.5 text-sm text-slate-600 leading-relaxed">{feat.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Scroll-Driven Rotating Architecture Diagram */}
      <section
        id="architecture"
        className="bg-[#F5F6F8] border-y border-slate-200/70 py-24 px-6"
      >
        <div className="max-w-[1200px] mx-auto grid grid-cols-1 lg:grid-cols-2 gap-14 items-center">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-600 mb-3">
              Zero Duplication Architecture
            </p>
            <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-950">
              Your identity, your teams, your authorized meetings.
            </h2>
            <p className="mt-4 text-slate-600 leading-relaxed">
              Google OAuth verifies who is signing in and grants explicit read-only
              Calendar and Meet permissions. Syntra independently enforces organization
              isolation, manager-team assignments, and employee visibility on the backend.
            </p>
            <ul className="mt-7 space-y-3 text-sm text-slate-700">
              {[
                "Per-user isolated Google OAuth tokens — never exposed to the browser",
                "MongoDB stores only organizations, users, roles, teams, and team-meeting links",
                "No silent privilege escalation or auto-Admin first login",
              ].map((line) => (
                <li key={line} className="flex items-start gap-2.5">
                  <span className="mt-0.5 h-5 w-5 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center shrink-0">
                    <Check className="w-3 h-3 stroke-[2.5]" />
                  </span>
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="relative flex items-center justify-center h-[360px]">
            <svg
              viewBox="0 0 360 360"
              className="w-[340px] h-[340px]"
              aria-hidden="true"
            >
              <g className="orbital-ring-outer">
                <circle
                  cx="180"
                  cy="180"
                  r="148"
                  stroke="#CBD5E1"
                  strokeWidth="1.5"
                  strokeDasharray="6 8"
                  fill="none"
                />
                <circle cx="180" cy="32" r="7" fill="#2563EB" />
                <circle cx="328" cy="180" r="6" fill="#06B6D4" />
                <circle cx="180" cy="328" r="6" fill="#F59E0B" />
                <circle cx="32" cy="180" r="5" fill="#0F172A" />
              </g>
              <g className="orbital-ring-inner">
                <circle
                  cx="180"
                  cy="180"
                  r="98"
                  stroke="#94A3B8"
                  strokeWidth="1.5"
                  strokeDasharray="4 6"
                  fill="none"
                />
                <circle cx="180" cy="82" r="5" fill="#0F172A" />
                <circle cx="278" cy="180" r="5" fill="#2563EB" />
                <circle cx="82" cy="180" r="5" fill="#06B6D4" />
              </g>
            </svg>
            <div className="absolute h-24 w-24 rounded-3xl bg-white border border-slate-200 shadow-xl flex flex-col items-center justify-center gap-1">
              <SyntraMark size={28} />
              <span className="text-[10px] font-semibold tracking-wider uppercase text-slate-500">
                RBAC Core
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Three Distinct Role Dashboards */}
      <section id="roles" className="max-w-[1200px] mx-auto px-6 py-24">
        <div className="text-center max-w-2xl mx-auto mb-14">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-600 mb-3">
            Purpose-Built Workspaces
          </p>
          <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-950">
            Three roles. Three distinct dashboards.
          </h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {[
            {
              role: "Admin",
              accent: "border-t-blue-600",
              badge: "bg-blue-50 text-blue-700",
              items: [
                "Organization-wide metrics & teams",
                "Invite managers & employees",
                "Assign roles & team memberships",
                "Filter meetings across connected accounts",
              ],
            },
            {
              role: "Manager",
              accent: "border-t-amber-500",
              badge: "bg-amber-50 text-amber-700",
              items: [
                "View only assigned teams & members",
                "Assign calendar/Meet calls to teams",
                "Monitor team participant records",
                "Access team attendance reports",
              ],
            },
            {
              role: "Employee",
              accent: "border-t-cyan-500",
              badge: "bg-cyan-50 text-cyan-700",
              items: [
                "Next upcoming & tomorrow's meetings",
                "Last reliably attended conference",
                "Own session join/leave durations",
                "Assigned team meetings & reports",
              ],
            },
          ].map((card) => (
            <div
              key={card.role}
              className={`syntra-card p-7 border-t-4 ${card.accent} flex flex-col`}
            >
              <span
                className={`inline-flex self-start items-center px-3 py-1 rounded-full text-xs font-semibold ${card.badge}`}
              >
                {card.role}
              </span>
              <ul className="mt-6 space-y-3 text-sm text-slate-600 flex-1">
                {card.items.map((pt) => (
                  <li key={pt} className="flex items-start gap-2.5">
                    <Check className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      {/* How Syntra Works */}
      <section id="how-it-works" className="bg-slate-950 text-white py-24 px-6">
        <div className="max-w-[1200px] mx-auto">
          <div className="max-w-xl mb-14">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-400 mb-3">
              How It Works
            </p>
            <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight">
              From Google sign-in to session-level meeting clarity.
            </h2>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
            {[
              { step: "01", icon: <Lock className="w-5 h-5" />, title: "Bootstrap Admin", desc: "Initialize your organization and first Admin securely via CLI — never auto-assigned." },
              { step: "02", icon: <Users className="w-5 h-5" />, title: "Create Teams & Invite", desc: "Register managers and employees by Google email and map them to teams." },
              { step: "03", icon: <Video className="w-5 h-5" />, title: "Connect Google", desc: "Each member signs in via Google OAuth 2.0 with PKCE for read-only Calendar & Meet access." },
              { step: "04", icon: <Timer className="w-5 h-5" />, title: "Inspect Real Reports", desc: "Review scheduled vs. actual timing, participant IDs, and individual join/leave durations." },
            ].map((item) => (
              <div
                key={item.step}
                className="rounded-2xl border border-white/10 bg-white/5 p-6 backdrop-blur-sm"
              >
                <div className="flex items-center justify-between text-blue-400 mb-5">
                  <span className="text-xs font-mono font-semibold">{item.step}</span>
                  {item.icon}
                </div>
                <h3 className="text-base font-semibold">{item.title}</h3>
                <p className="mt-2 text-sm text-slate-400 leading-relaxed">{item.desc}</p>
              </div>
            ))}
          </div>

          <div className="mt-16 pt-10 border-t border-white/10 flex flex-wrap items-center justify-between gap-4">
            <SyntraLogo size={22} dark />
            <Link
              href="/login"
              className="inline-flex items-center gap-2 text-sm font-semibold text-white hover:text-blue-400 transition-colors"
            >
              Launch workspace <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
