interface RingItem {
  label: string;
  value: number;
  total: number;
  color: string;
}

export function ActivityRing({ items }: { items: RingItem[] }) {
  const radii = [54, 42, 30];
  const center = 68;

  return (
    <div className="flex items-center gap-6">
      <div className="space-y-3 min-w-[116px]">
        {items.map((item) => (
          <div key={item.label} className="flex items-start gap-2.5">
            <span
              className="mt-1 h-4 w-1 rounded-full shrink-0"
              style={{ backgroundColor: item.color }}
            />
            <div>
              <div className="text-[11px] font-medium text-slate-500">
                {item.label}
              </div>
              <div className="text-xl font-semibold text-slate-900 leading-tight tabular-nums">
                {item.value}
                <span className="text-sm font-normal text-slate-400">
                  /{item.total}
                </span>
              </div>
            </div>
          </div>
        ))}
      </div>

      <svg
        width="136"
        height="136"
        viewBox="0 0 136 136"
        className="shrink-0 -rotate-90"
        aria-hidden="true"
      >
        {items.slice(0, 3).map((item, idx) => {
          const r = radii[idx];
          const circ = 2 * Math.PI * r;
          const ratio =
            item.total > 0 ? Math.min(1, Math.max(0, item.value / item.total)) : 0;
          const dashOffset = circ * (1 - ratio);
          return (
            <g key={item.label}>
              <circle
                cx={center}
                cy={center}
                r={r}
                stroke="#EEF0F4"
                strokeWidth="7"
                fill="none"
              />
              {ratio > 0 && (
                <circle
                  cx={center}
                  cy={center}
                  r={r}
                  stroke={item.color}
                  strokeWidth="7"
                  strokeLinecap="round"
                  fill="none"
                  strokeDasharray={circ}
                  strokeDashoffset={dashOffset}
                  className="transition-all duration-700 ease-out"
                />
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
