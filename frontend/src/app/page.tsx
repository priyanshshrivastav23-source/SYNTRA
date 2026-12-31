"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useScroll, useSpring } from "framer-motion";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import {
  ArrowRight,
  CalendarDays,
  Check,
  Clock,
  Lock,
  Mail,
  Mic,
  ShieldCheck,
  Sparkles,
  Timer,
  Users,
  Video,
} from "lucide-react";
import { LandingInteractiveDemo } from "@/components/LandingInteractiveDemo";
import { SyntraLogo, SyntraMark } from "@/components/SyntraLogo";

export default function LandingPage() {
  const rootRef = useRef<HTMLDivElement>(null);
  const [pointer, setPointer] = useState({ x: 0, y: 0 });
  const [activeRole, setActiveRole] = useState<"admin" | "manager" | "employee">("employee");
  const { scrollYProgress } = useScroll();
  const scaleX = useSpring(scrollYProgress, { stiffness: 180, damping: 28, restDelta: 0.001 });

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
    }, rootRef);

    return () => ctx.revert();
  }, []);

  return (
    <div ref={rootRef} className="min-h-screen bg-white text-slate-900 overflow-x-clip">
      {/* Scroll Progress Bar */}
      <motion.div
        style={{ scaleX }}
        className="fixed top-0 left-0 right-0 h-[2.5px] bg-gradient-to-r from-blue-600 via-cyan-500 to-blue-600 origin-left z-50"
      />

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

      {/* Hero Stage (dotted grid + subtle ambient glow + floating corner cards) */}
      <section
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const nx = (e.clientX - rect.left) / rect.width - 0.5;
          const ny = (e.clientY - rect.top) / rect.height - 0.5;
          setPointer({ x: nx, y: ny });
        }}
        onMouseLeave={() => setPointer({ x: 0, y: 0 })}
        className="hero-stage syntra-dot-grid relative min-h-[82vh] flex items-center justify-center px-6 py-24 overflow-hidden border-b border-slate-200/80"
      >
        {/* Soft ambient radial depth behind hero */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_65%_55%_at_50%_45%,rgba(37,99,235,0.07),transparent_70%),radial-gradient(circle_at_15%_20%,rgba(6,182,212,0.05),transparent_40%),radial-gradient(circle_at_85%_80%,rgba(245,158,11,0.05),transparent_40%)]"
        />
        {/* Top-left sticky note + checkmark badge */}
        <motion.div
          initial={{ opacity: 0, x: -30, rotate: -6 }}
          animate={{ opacity: 1, x: pointer.x * -18, y: pointer.y * -14, rotate: -5 }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}
          className="hero-float-left hidden lg:block absolute top-14 left-10 xl:left-16 w-[210px]"
        >
          <div className="syntra-sticky rounded-lg p-4 text-[13px] leading-snug text-amber-950 font-medium relative">
            <span className="absolute -top-2.5 left-1/2 -translate-x-1/2 h-4 w-4 rounded-full bg-red-500 shadow-md border border-red-600" />
            Live English, Hindi &amp; Hinglish transcripts with Speaker 1, 2, 3 diarization — auto-saved.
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
          animate={{ opacity: 1, x: pointer.x * 20, y: pointer.y * -14, rotate: 5 }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}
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
          animate={{ opacity: 1, x: pointer.x * -14, y: pointer.y * 16, rotate: -3 }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}
          className="hero-float-bottom hidden lg:block absolute bottom-10 left-12 xl:left-24 w-[270px]"
        >
          <div className="syntra-paper-card p-4">
            <div className="text-xs font-semibold text-slate-900 mb-3">Live Diarization &amp; AI</div>
            <div className="space-y-2.5">
              <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                <div className="flex items-center justify-between text-[11px] font-medium text-slate-700">
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-cyan-500" />
                    Speaker 1 · 2 · 3
                  </span>
                  <span className="text-slate-400">ONNX</span>
                </div>
                <div className="mt-2 h-1.5 rounded-full bg-slate-200 overflow-hidden">
                  <div className="h-full w-4/5 rounded-full bg-cyan-500" />
                </div>
              </div>
              <div className="rounded-xl bg-slate-50 border border-slate-100 p-2.5">
                <div className="flex items-center justify-between text-[11px] font-medium text-slate-700">
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-emerald-500" />
                    Gemini Summary &amp; Tasks
                  </span>
                  <span className="text-slate-400">Auto-saved</span>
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
          animate={{ opacity: 1, x: pointer.x * 16, y: pointer.y * 16, rotate: 4 }}
          transition={{ type: "spring", stiffness: 120, damping: 20 }}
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
            Enterprise meeting intelligence combining real Google Calendar &amp; Meet
            sessions, live multilingual transcription with neural speaker diarization,
            and Gemini AI summaries.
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
              href="#live-demo"
              className="inline-flex items-center gap-2 h-12 px-6 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-slate-800 text-[14px] font-medium transition-colors"
            >
              Try live preview
            </a>
          </motion.div>
        </div>
      </section>

      {/* Interactive Live Transcription & AI Summary Preview */}
      <section
        id="live-demo"
        className="relative overflow-hidden bg-gradient-to-b from-[#F4F6F9] via-[#F7F8FA] to-[#F1F4F8] border-b border-slate-200/70 py-20 lg:py-24 px-6"
      >
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 -left-24 h-72 w-72 rounded-full bg-blue-500/[0.05] blur-3xl"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 -right-24 h-72 w-72 rounded-full bg-cyan-500/[0.06] blur-3xl"
        />
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.55, ease: "easeOut" }}
          className="relative max-w-[1160px] mx-auto grid grid-cols-1 lg:grid-cols-12 gap-10 items-center"
        >
          <div className="lg:col-span-5">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white border border-slate-200/80 shadow-xs text-[11px] font-semibold uppercase tracking-[0.14em] text-blue-600 mb-4">
              Interactive Experience
            </span>
            <h2 className="text-3xl font-semibold tracking-tight text-slate-950">
              See how Syntra listens, separates speakers, and summarizes.
            </h2>
            <p className="mt-3.5 text-sm text-slate-600 leading-relaxed">
              Switch between English, Hindi, and Hinglish to preview real-time speaker
              turns (Speaker 1, Speaker 2, Speaker 3), Gemini executive summaries,
              and extracted action items.
            </p>
            <div className="mt-6 grid grid-cols-3 gap-2.5">
              {[
                { label: "Languages", value: "EN · HI · Mix" },
                { label: "Diarization", value: "WeSpeaker" },
                { label: "Reports", value: "Auto-Saved" },
              ].map((stat) => (
                <div
                  key={stat.label}
                  className="rounded-xl bg-white/85 border border-slate-200/80 px-3 py-2.5 shadow-xs"
                >
                  <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                    {stat.label}
                  </div>
                  <div className="text-xs font-semibold text-slate-900 mt-0.5">
                    {stat.value}
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div className="lg:col-span-7">
            <LandingInteractiveDemo />
          </div>
        </motion.div>
      </section>

      {/* Core Capabilities */}
      <section
        id="features"
        className="relative bg-gradient-to-b from-white via-[#F9FAFC] to-[#F3F5F9] border-b border-slate-200/70 py-24 px-6"
      >
        <div className="max-w-[1200px] mx-auto">
          <div className="max-w-2xl mb-14">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-600 mb-3">
              Full-Stack Meeting Intelligence
            </p>
            <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-950">
              From live speech to structured organizational insights.
            </h2>
            <p className="mt-4 text-slate-600 leading-relaxed">
              Every workspace in Syntra connects directly to Google Calendar, Google Meet,
              Gemini Live streaming, and local neural speaker diarization — secured by
              backend-enforced RBAC.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {[
              {
                icon: <Mic className="w-5 h-5 text-blue-600" />,
                bg: "bg-blue-50 border border-blue-100",
                cardBg: "from-white to-blue-50/25",
                title: "Live Multilingual Transcription",
                desc: "Stream real-time English, Hindi, and Hinglish speech over WebSockets with explicit user consent and a compact floating transcript bar.",
              },
              {
                icon: <Users className="w-5 h-5 text-cyan-600" />,
                bg: "bg-cyan-50 border border-cyan-100",
                cardBg: "from-white to-cyan-50/25",
                title: "Neural Speaker Diarization",
                desc: "WeSpeaker ResNet34 voice embeddings consistently separate Speaker 1, Speaker 2, and Speaker 3 across turns and reconnects.",
              },
              {
                icon: <Sparkles className="w-5 h-5 text-purple-600" />,
                bg: "bg-purple-50 border border-purple-100",
                cardBg: "from-white to-purple-50/25",
                title: "Gemini AI Summaries & Tasks",
                desc: "Pressing OFF auto-saves the timestamped transcript and generates executive summaries, decisions, and action items in Reports.",
              },
              {
                icon: <CalendarDays className="w-5 h-5 text-emerald-600" />,
                bg: "bg-emerald-50 border border-emerald-100",
                cardBg: "from-white to-emerald-50/25",
                title: "Calendar & Meet Sessions",
                desc: "Compare scheduled Calendar events against actual Google Meet conference records, participant IDs, and individual join/leave durations.",
              },
              {
                icon: <Mail className="w-5 h-5 text-rose-600" />,
                bg: "bg-rose-50 border border-rose-100",
                cardBg: "from-white to-rose-50/25",
                title: "Gmail Team Invitations",
                desc: "Onboard teams with cryptographic single-use invite codes, four personalized email templates, and real-time acceptance tracking.",
              },
              {
                icon: <ShieldCheck className="w-5 h-5 text-amber-600" />,
                bg: "bg-amber-50 border border-amber-100",
                cardBg: "from-white to-amber-50/25",
                title: "Reporting Manager & RBAC",
                desc: "Dedicated Reporting Manager and SPOC assignments with strict backend organization and team-level isolation.",
              },
            ].map((feat, idx) => (
              <motion.div
                key={feat.title}
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.15 }}
                whileHover={{ y: -5 }}
                transition={{
                  opacity: { duration: 0.45, delay: idx * 0.06 },
                  y: { type: "spring", stiffness: 320, damping: 24 },
                }}
                className={`rounded-2xl bg-gradient-to-br ${feat.cardBg} border border-slate-200/80 hover:border-slate-300 p-6 shadow-[0_4px_20px_-12px_rgba(15,23,42,0.1)] hover:shadow-[0_18px_36px_-14px_rgba(15,23,42,0.16)] transition-shadow`}
              >
                <div className={`h-11 w-11 rounded-xl ${feat.bg} flex items-center justify-center mb-5`}>
                  {feat.icon}
                </div>
                <h3 className="text-lg font-semibold text-slate-900">{feat.title}</h3>
                <p className="mt-2.5 text-sm text-slate-600 leading-relaxed">{feat.desc}</p>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Scroll-Driven Rotating Architecture Diagram */}
      <section
        id="architecture"
        className="relative overflow-hidden bg-gradient-to-br from-[#EEF2F7] via-[#F5F7FA] to-[#ECEFF5] border-b border-slate-200/80 py-24 px-6"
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
              Google OAuth verifies identity and grants explicit Calendar, Meet, and Gmail
              permissions. Live audio streams through Gemini Live and local WeSpeaker
              ONNX embeddings, while MongoDB persists transcripts, summaries, and RBAC.
            </p>
            <ul className="mt-7 space-y-3 text-sm text-slate-700">
              {[
                "Per-user isolated Google OAuth tokens & backend-only Gemini API keys",
                "Local WeSpeaker ResNet34 speaker centroids persisted per meeting for reconnects",
                "Zero silent privilege escalation or unverified auto-Admin logins",
              ].map((line) => (
                <li
                  key={line}
                  className="flex items-start gap-3 rounded-xl bg-white/80 backdrop-blur-sm border border-slate-200/80 px-4 py-3 shadow-xs"
                >
                  <span className="mt-0.5 h-5 w-5 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center shrink-0">
                    <Check className="w-3 h-3 stroke-[2.5]" />
                  </span>
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="relative flex items-center justify-center h-[360px]">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute h-72 w-72 rounded-full bg-[radial-gradient(circle,rgba(37,99,235,0.10),transparent_70%)]"
            />
            <svg
              viewBox="0 0 360 360"
              className="relative w-[340px] h-[340px]"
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
            <div className="absolute h-24 w-24 rounded-3xl bg-white border border-slate-200/90 shadow-[0_20px_40px_-15px_rgba(15,23,42,0.22)] flex flex-col items-center justify-center gap-1">
              <SyntraMark size={28} />
              <span className="text-[10px] font-semibold tracking-wider uppercase text-slate-500">
                RBAC Core
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Three Distinct Role Dashboards */}
      <section
        id="roles"
        className="relative bg-gradient-to-b from-[#F8F9FB] via-white to-[#F4F6F9] border-b border-slate-200/70 py-24 px-6"
      >
        <div className="max-w-[1200px] mx-auto">
          <div className="text-center max-w-2xl mx-auto mb-12">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-blue-600 mb-3">
              Purpose-Built Workspaces
            </p>
            <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-950">
              Three roles. Three distinct dashboards.
            </h2>
            <div className="mt-6 inline-flex items-center gap-1 p-1 rounded-2xl bg-slate-100/90 border border-slate-200/80 shadow-xs">
              {(["admin", "manager", "employee"] as const).map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setActiveRole(r)}
                  className={`relative px-4 py-1.5 rounded-xl text-xs font-semibold capitalize transition-colors ${
                    activeRole === r ? "text-white" : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {activeRole === r && (
                    <motion.span
                      layoutId="landing-role-pill"
                      className="absolute inset-0 rounded-xl bg-slate-900"
                      transition={{ type: "spring", stiffness: 420, damping: 32 }}
                    />
                  )}
                  <span className="relative z-10">{r}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {[
              {
                id: "admin" as const,
                role: "Admin",
                accent: "border-t-blue-600",
                cardBg: "from-white to-blue-50/35",
                badge: "bg-blue-50 text-blue-700 border border-blue-100",
                items: [
                  "Create teams & send Gmail invitations",
                  "Assign & reassign Reporting Managers & SPOCs",
                  "Track accepted vs. pending onboarding",
                  "Organization-wide meetings & AI reports",
                ],
              },
              {
                id: "manager" as const,
                role: "Manager",
                accent: "border-t-amber-500",
                cardBg: "from-white to-amber-50/35",
                badge: "bg-amber-50 text-amber-700 border border-amber-100",
                items: [
                  "View only assigned teams & active members",
                  "Add new employees to assigned teams",
                  "Monitor team attendance & participant sessions",
                  "Access team transcripts & Gemini reports",
                ],
              },
              {
                id: "employee" as const,
                role: "Employee",
                accent: "border-t-cyan-500",
                cardBg: "from-white to-cyan-50/35",
                badge: "bg-cyan-50 text-cyan-700 border border-cyan-100",
                items: [
                  "Join meetings with live multilingual transcription",
                  "Floating Live Transcript bar with Speaker 1, 2, 3",
                  "Auto-saved transcripts, summaries & action items",
                  "Team roster with Reporting Manager & SPOC",
                ],
              },
            ].map((card) => {
              const selected = activeRole === card.id;
              return (
                <motion.div
                  key={card.role}
                  onClick={() => setActiveRole(card.id)}
                  animate={{
                    scale: selected ? 1.02 : 0.99,
                    opacity: selected ? 1 : 0.82,
                  }}
                  whileHover={{ y: -4 }}
                  transition={{ type: "spring", stiffness: 260, damping: 24 }}
                  className={`cursor-pointer rounded-2xl bg-gradient-to-br ${card.cardBg} border border-slate-200/80 p-7 border-t-4 ${card.accent} flex flex-col shadow-[0_6px_24px_-12px_rgba(15,23,42,0.1)] transition-shadow ${
                    selected ? "ring-2 ring-slate-900/10 shadow-[0_20px_40px_-16px_rgba(15,23,42,0.18)]" : ""
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span
                      className={`inline-flex self-start items-center px-3 py-1 rounded-full text-xs font-semibold ${card.badge}`}
                    >
                      {card.role}
                    </span>
                    <AnimatePresence>
                      {selected && (
                        <motion.span
                          initial={{ opacity: 0, scale: 0.8 }}
                          animate={{ opacity: 1, scale: 1 }}
                          exit={{ opacity: 0, scale: 0.8 }}
                          className="text-[10px] font-semibold uppercase tracking-wider text-blue-600"
                        >
                          Active View
                        </motion.span>
                      )}
                    </AnimatePresence>
                  </div>
                  <ul className="mt-6 space-y-3 text-sm text-slate-600 flex-1">
                    {card.items.map((pt) => (
                      <li key={pt} className="flex items-start gap-2.5">
                        <Check className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
                        <span>{pt}</span>
                      </li>
                    ))}
                  </ul>
                </motion.div>
              );
            })}
          </div>
        </div>
      </section>

      {/* How Syntra Works / Closing Section */}
      <section
        id="how-it-works"
        className="relative overflow-hidden bg-gradient-to-br from-slate-950 via-[#0F172A] to-[#111C33] text-white py-24 px-6"
      >
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 right-10 h-80 w-80 rounded-full bg-blue-600/15 blur-3xl"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -bottom-24 left-10 h-80 w-80 rounded-full bg-cyan-500/10 blur-3xl"
        />
        <div className="relative max-w-[1200px] mx-auto">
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
              { step: "01", icon: <Lock className="w-5 h-5" />, title: "Create Teams & Invite", desc: "Admin sets up teams, assigns Reporting Managers & SPOCs, and sends personalized Gmail invite codes." },
              { step: "02", icon: <Video className="w-5 h-5" />, title: "Connect Google", desc: "Members sign in via Google OAuth 2.0 PKCE with account selection for Calendar & Meet access." },
              { step: "03", icon: <Mic className="w-5 h-5" />, title: "Join & Transcribe Live", desc: "Grant mic/tab audio consent to stream multilingual speech with real-time Speaker 1, 2, 3 diarization." },
              { step: "04", icon: <Sparkles className="w-5 h-5" />, title: "Auto-Saved AI Reports", desc: "Press OFF to finalize the timestamped transcript and generate Gemini summaries and action items in Reports." },
            ].map((item) => (
              <motion.div
                key={item.step}
                whileHover={{ y: -4 }}
                transition={{ type: "spring", stiffness: 300, damping: 24 }}
                className="rounded-2xl border border-white/10 hover:border-white/20 bg-white/[0.04] hover:bg-white/[0.07] p-6 backdrop-blur-sm transition-colors"
              >
                <div className="flex items-center justify-between text-blue-400 mb-5">
                  <span className="text-xs font-mono font-semibold">{item.step}</span>
                  {item.icon}
                </div>
                <h3 className="text-base font-semibold">{item.title}</h3>
                <p className="mt-2 text-sm text-slate-400 leading-relaxed">{item.desc}</p>
              </motion.div>
            ))}
          </div>

          <div className="mt-16 pt-10 border-t border-white/10 flex flex-wrap items-center justify-between gap-4">
            <SyntraLogo size={22} dark />
            <Link
              href="/login"
              className="inline-flex items-center gap-2 h-11 px-5 rounded-xl bg-white/10 hover:bg-blue-600 border border-white/15 hover:border-blue-500 text-sm font-semibold text-white transition-all hover:-translate-y-0.5"
            >
              Launch workspace <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
