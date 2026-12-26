export function SyntraMark({ size = 28 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-label="Syntra"
      className="shrink-0"
    >
      <circle cx="9.5" cy="9.5" r="5" fill="#2563EB" />
      <circle cx="22.5" cy="9.5" r="5" fill="#0F172A" />
      <circle cx="9.5" cy="22.5" r="5" fill="#0F172A" />
      <circle cx="22.5" cy="22.5" r="5" fill="#0F172A" />
    </svg>
  );
}

export function SyntraLogo({
  size = 24,
  dark = false,
}: {
  size?: number;
  dark?: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <SyntraMark size={size} />
      <span
        className={`text-[18px] font-semibold tracking-tight ${
          dark ? "text-white" : "text-slate-900"
        }`}
      >
        Syntra
      </span>
    </span>
  );
}
