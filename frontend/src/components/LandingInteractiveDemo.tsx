"use client";

import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { CheckSquare, FileText, Pause, Play, RotateCcw, Sparkles } from "lucide-react";

type DemoLang = "en" | "hi" | "hinglish";
type DemoTab = "transcript" | "summary" | "actions";

interface DemoTurn {
  id: string;
  time: string;
  speaker: "Speaker 1" | "Speaker 2" | "Speaker 3";
  badge: string;
  text: string;
}

const DEMO_SCRIPTS: Record<
  DemoLang,
  {
    label: string;
    turns: DemoTurn[];
    summary: string;
    decisions: string[];
    actions: { task: string; owner: string; deadline: string }[];
  }
> = {
  en: {
    label: "English",
    turns: [
      {
        id: "e1",
        time: "00:00:04",
        speaker: "Speaker 1",
        badge: "bg-blue-50 text-blue-700 border-blue-200",
        text: "Good morning team, let's review the Syntra demo readiness for tomorrow.",
      },
      {
        id: "e2",
        time: "00:00:11",
        speaker: "Speaker 2",
        badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
        text: "WeSpeaker diarization is live — Speaker 1, 2, and 3 stay consistent across turns.",
      },
      {
        id: "e3",
        time: "00:00:19",
        speaker: "Speaker 3",
        badge: "bg-amber-50 text-amber-800 border-amber-200",
        text: "Pressing OFF auto-saves the transcript and pushes the Gemini summary to Reports by Friday.",
      },
    ],
    summary:
      "The team verified end-to-end readiness for tomorrow's Syntra demonstration, confirming multi-speaker WeSpeaker diarization consistency and automatic Gemini report saving.",
    decisions: ["Use live multilingual transcription with automatic Reports sync for the demo."],
    actions: [
      { task: "Verify employee dashboard Reports visibility", owner: "Speaker 3", deadline: "Friday" },
      { task: "Run final 3-speaker audio check", owner: "Unassigned", deadline: "Not specified" },
    ],
  },
  hi: {
    label: "Hindi (हिन्दी)",
    turns: [
      {
        id: "h1",
        time: "00:00:04",
        speaker: "Speaker 1",
        badge: "bg-blue-50 text-blue-700 border-blue-200",
        text: "सुप्रभात टीम, चलिए कल के सिंट्रा डेमो की तैयारी की समीक्षा करते हैं।",
      },
      {
        id: "h2",
        time: "00:00:12",
        speaker: "Speaker 2",
        badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
        text: "स्पीकर डायराइज़ेशन और लाइव ट्रांसक्रिप्शन दोनों सही से काम कर रहे हैं।",
      },
      {
        id: "h3",
        time: "00:00:20",
        speaker: "Speaker 3",
        badge: "bg-amber-50 text-amber-800 border-amber-200",
        text: "मीटिंग बंद करते ही जेमिनी सारांश अपने आप रिपोर्ट्स में सेव हो जाता है।",
      },
    ],
    summary:
      "टीम ने कल के डेमो के लिए लाइव हिंदी ट्रांसक्रिप्शन, मल्टी-स्पीकर पहचान और स्वचालित जेमिनी रिपोर्ट सेविंग की पुष्टि की।",
    decisions: ["मीटिंग के बाद रिपोर्ट्स सेक्शन में स्वचालित सारांश उपयोग किया जाएगा।"],
    actions: [
      { task: "कर्मचारी डैशबोर्ड पर रिपोर्ट सत्यापित करें", owner: "Speaker 3", deadline: "Not specified" },
    ],
  },
  hinglish: {
    label: "Hinglish",
    turns: [
      {
        id: "hg1",
        time: "00:00:04",
        speaker: "Speaker 1",
        badge: "bg-blue-50 text-blue-700 border-blue-200",
        text: "Hello everyone, aaj humein Syntra ka live transcription flow test karna hai.",
      },
      {
        id: "hg2",
        time: "00:00:12",
        speaker: "Speaker 2",
        badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
        text: "Haan, backend WebSocket aur speaker diarization dono ready hain.",
      },
      {
        id: "hg3",
        time: "00:00:20",
        speaker: "Speaker 3",
        badge: "bg-amber-50 text-amber-800 border-amber-200",
        text: "Perfect, OFF press karte hi Gemini summary Reports tab mein aa jayegi.",
      },
    ],
    summary:
      "Team confirmed that Hinglish WebSocket streaming, speaker diarization, and automatic Gemini report generation are ready for testing.",
    decisions: ["Proceed with live Hinglish demo and automatic report persistence."],
    actions: [
      { task: "Test live Hinglish stream and verify Reports tab", owner: "Speaker 3", deadline: "Today" },
    ],
  },
};

export function LandingInteractiveDemo() {
  const [lang, setLang] = useState<DemoLang>("en");
  const [tab, setTab] = useState<DemoTab>("transcript");
  const [visibleCount, setVisibleCount] = useState(3);
  const [playing, setPlaying] = useState(true);

  const script = DEMO_SCRIPTS[lang];

  useEffect(() => {
    if (!playing || tab !== "transcript") return;
    const timer = setInterval(() => {
      setVisibleCount((prev) => (prev >= script.turns.length ? 1 : prev + 1));
    }, 2400);
    return () => clearInterval(timer);
  }, [playing, tab, script.turns.length]);

  const handleLangChange = (nextLang: DemoLang) => {
    setLang(nextLang);
    setVisibleCount(1);
    setPlaying(true);
    setTab("transcript");
  };

  return (
    <div className="syntra-card overflow-hidden shadow-[0_24px_60px_-20px_rgba(15,23,42,0.14)] border border-slate-200/90">
      {/* Top Toolbar */}
      <div className="px-5 py-3.5 bg-slate-50/90 border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="h-2.5 w-2.5 rounded-full bg-red-500 animate-pulse" />
          <span className="text-xs font-semibold text-slate-900">
            Interactive Pipeline Preview
          </span>
          <span className="hidden sm:inline-flex items-center gap-0.5 h-3 px-1">
            <span className="w-0.5 h-2 bg-blue-600 rounded-full animate-pulse" />
            <span className="w-0.5 h-3 bg-blue-600 rounded-full animate-pulse" />
            <span className="w-0.5 h-1.5 bg-blue-600 rounded-full animate-pulse" />
          </span>
        </div>

        {/* Language Pills */}
        <div className="flex items-center gap-1 bg-white p-1 rounded-xl border border-slate-200">
          {(["en", "hi", "hinglish"] as DemoLang[]).map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => handleLangChange(k)}
              className={`relative px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-colors ${
                lang === k ? "text-white" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {lang === k && (
                <motion.span
                  layoutId="demo-lang-pill"
                  className="absolute inset-0 rounded-lg bg-slate-900"
                  transition={{ type: "spring", stiffness: 420, damping: 32 }}
                />
              )}
              <span className="relative z-10">{DEMO_SCRIPTS[k].label}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Sub-tabs: Transcript / Gemini Summary / Action Items */}
      <div className="px-5 py-2.5 border-b border-slate-100 flex flex-wrap items-center justify-between gap-2 bg-white">
        <div className="flex items-center gap-1.5">
          {[
            { id: "transcript" as DemoTab, label: "Live Transcript", icon: <FileText className="w-3.5 h-3.5" /> },
            { id: "summary" as DemoTab, label: "Gemini Summary", icon: <Sparkles className="w-3.5 h-3.5" /> },
            { id: "actions" as DemoTab, label: "Action Items", icon: <CheckSquare className="w-3.5 h-3.5" /> },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`h-8 px-3 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 transition-colors ${
                tab === t.id
                  ? "bg-blue-50 text-blue-700"
                  : "text-slate-500 hover:text-slate-900 hover:bg-slate-50"
              }`}
            >
              {t.icon}
              {t.label}
            </button>
          ))}
        </div>

        {tab === "transcript" && (
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPlaying((p) => !p)}
              className="h-7 px-2.5 rounded-lg border border-slate-200 hover:bg-slate-50 text-[11px] font-medium text-slate-700 inline-flex items-center gap-1"
            >
              {playing ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}
              {playing ? "Pause" : "Play"}
            </button>
            <button
              type="button"
              onClick={() => {
                setVisibleCount(1);
                setPlaying(true);
              }}
              className="h-7 px-2 rounded-lg border border-slate-200 hover:bg-slate-50 text-slate-500 hover:text-slate-800"
              title="Replay"
            >
              <RotateCcw className="w-3 h-3" />
            </button>
          </div>
        )}
      </div>

      {/* Body */}
      <div className="p-5 min-h-[215px] bg-white">
        <AnimatePresence mode="wait">
          {tab === "transcript" && (
            <motion.div
              key={`tr-${lang}`}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2 }}
              className="space-y-3"
            >
              {script.turns.slice(0, visibleCount).map((turn) => (
                <motion.div
                  key={turn.id}
                  initial={{ opacity: 0, x: -10, scale: 0.98 }}
                  animate={{ opacity: 1, x: 0, scale: 1 }}
                  transition={{ duration: 0.28 }}
                  className="rounded-xl border border-slate-100 bg-slate-50/70 p-3 flex items-start gap-3 text-xs"
                >
                  <span className="font-mono text-[11px] text-slate-400 pt-0.5 shrink-0">
                    {turn.time}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-md border text-[11px] font-semibold shrink-0 ${turn.badge}`}
                  >
                    {turn.speaker}
                  </span>
                  <p className="text-slate-800 leading-relaxed">{turn.text}</p>
                </motion.div>
              ))}
            </motion.div>
          )}

          {tab === "summary" && (
            <motion.div
              key={`sum-${lang}`}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2 }}
              className="space-y-4 text-xs"
            >
              <div className="rounded-xl bg-blue-50/60 border border-blue-100 p-3.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-blue-700 mb-1">
                  Executive Summary (Gemini)
                </div>
                <p className="text-slate-800 leading-relaxed">{script.summary}</p>
              </div>
              <div className="rounded-xl border border-slate-200 p-3.5">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                  Decisions Taken
                </div>
                <ul className="list-disc pl-4 space-y-1 text-slate-700">
                  {script.decisions.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              </div>
            </motion.div>
          )}

          {tab === "actions" && (
            <motion.div
              key={`act-${lang}`}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.2 }}
              className="space-y-2.5 text-xs"
            >
              {script.actions.map((a, i) => (
                <div
                  key={i}
                  className="rounded-xl border border-slate-200 p-3 flex flex-wrap items-center justify-between gap-2"
                >
                  <span className="font-medium text-slate-900">{a.task}</span>
                  <div className="flex items-center gap-2 text-[11px]">
                    <span className="px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-medium">
                      {a.owner}
                    </span>
                    <span className="text-slate-400">{a.deadline}</span>
                  </div>
                </div>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

