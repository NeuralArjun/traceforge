/** A request trace forged into a "T": three hops joined by one line. */
export function Logo({ size = 28, withName = true }: { size?: number; withName?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <svg width={size} height={size} viewBox="0 0 32 32" role="img" aria-label="TraceForge">
        <rect width="32" height="32" rx="7" fill="#11151d" />
        <path d="M6 9h11l4 7h5M17 9v14h-6" fill="none" stroke="#f5a524" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="6" cy="9" r="2.8" fill="#f5a524" />
        <circle cx="26" cy="16" r="2.8" fill="#5eead4" />
        <circle cx="11" cy="23" r="2.8" fill="#f5a524" />
      </svg>
      {withName && <span className="text-[15px] font-semibold tracking-tight">Trace<span className="text-accent">Forge</span></span>}
    </span>
  );
}
