"use client";

export function WorkspaceSkeleton({ label = "Loading workspace" }: { label?: string }) {
  return (
    <div
      className="relative min-h-screen flex bg-[#F5F6F8] text-slate-900 overflow-hidden"
      role="status"
      aria-live="polite"
      aria-label={label}
    >
      {/* Subtle softly blurred abstract depth shapes */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden"
      >
        <div className="syntra-blur-block-a absolute top-14 right-[18%] h-40 w-64 rounded-3xl bg-blue-200/35 blur-3xl" />
        <div className="syntra-blur-block-b absolute bottom-20 left-[24%] h-44 w-72 rounded-3xl bg-slate-300/40 blur-3xl" />
        <div className="syntra-blur-block-a absolute bottom-10 right-[10%] h-36 w-52 rounded-3xl bg-cyan-200/30 blur-3xl" />
      </div>

      {/* Sidebar skeleton */}
      <aside className="relative z-10 hidden sm:flex w-[248px] shrink-0 bg-white/90 backdrop-blur-sm border-r border-slate-200/80 flex-col p-4">
        <div className="h-8 w-28 rounded-xl syntra-skeleton mb-8" />
        <div className="h-9 w-full rounded-full syntra-skeleton mb-6" />
        <div className="space-y-2.5 flex-1">
          {[78, 66, 72, 60, 74, 68, 56].map((pct, i) => (
            <div key={i} className="h-9 rounded-xl px-3 flex items-center gap-3">
              <div className="h-4 w-4 rounded-md syntra-skeleton shrink-0" />
              <div
                className="h-3 rounded-full syntra-skeleton"
                style={{ width: `${pct}%` }}
              />
            </div>
          ))}
        </div>
        <div className="h-12 w-full rounded-xl syntra-skeleton mt-4" />
      </aside>

      {/* Main content skeleton */}
      <div className="relative z-10 flex-1 min-w-0 flex flex-col">
        {/* Top bar */}
        <div className="h-16 bg-white/80 backdrop-blur-sm border-b border-slate-200/70 px-6 flex items-center justify-between gap-4">
          <div className="h-4 w-44 rounded-full syntra-skeleton" />
          <div className="flex items-center gap-3">
            <div className="hidden md:block h-9 w-48 rounded-xl syntra-skeleton" />
            <div className="h-6 w-16 rounded-full syntra-skeleton" />
            <div className="h-8 w-8 rounded-full syntra-skeleton" />
          </div>
        </div>

        {/* Workspace body */}
        <div className="flex-1 p-6 lg:p-8 max-w-[1380px] w-full mx-auto space-y-6">
          <div className="space-y-2">
            <div className="h-9 w-72 max-w-[80%] rounded-xl syntra-skeleton" />
            <p className="text-xs text-slate-400 font-medium">{label}…</p>
          </div>

          {/* Bento cards */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="lg:col-span-8 grid grid-cols-2 sm:grid-cols-3 gap-4">
              {Array.from({ length: 6 }).map((_, i) => (
                <div
                  key={i}
                  className="bg-white/90 border border-slate-200/70 rounded-2xl p-5 space-y-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
                >
                  <div className="h-3 w-24 rounded-full syntra-skeleton" />
                  <div className="h-8 w-14 rounded-lg syntra-skeleton" />
                </div>
              ))}
            </div>

            <div className="lg:col-span-4 bg-white/90 border border-slate-200/70 rounded-2xl p-6 flex items-center justify-between gap-4 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
              <div className="space-y-3 flex-1">
                <div className="h-3 w-24 rounded-full syntra-skeleton" />
                <div className="h-5 w-16 rounded-md syntra-skeleton" />
                <div className="h-5 w-14 rounded-md syntra-skeleton" />
              </div>
              <div className="h-28 w-28 rounded-full syntra-skeleton shrink-0" />
            </div>
          </div>

          {/* List cards */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {Array.from({ length: 2 }).map((_, cardIdx) => (
              <div
                key={cardIdx}
                className="bg-white/90 border border-slate-200/70 rounded-2xl p-5 space-y-4 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
              >
                <div className="h-4 w-44 rounded-full syntra-skeleton" />
                {Array.from({ length: 3 }).map((__, rowIdx) => (
                  <div key={rowIdx} className="flex items-center gap-3 py-1">
                    <div className="h-9 w-9 rounded-xl syntra-skeleton shrink-0" />
                    <div className="flex-1 space-y-2">
                      <div className="h-3 w-3/5 rounded-full syntra-skeleton" />
                      <div className="h-2.5 w-2/5 rounded-full syntra-skeleton" />
                    </div>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
