/** Eight checks in a grid and the one that isn't there. */
export function Mark({ size = 16 }: { size?: number }) {
  const dots: [number, number][] = [];
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) if (!(r === 1 && c === 2)) dots.push([c, r]);
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      {dots.map(([c, r]) => (
        <circle key={`${c}${r}`} cx={2.5 + c * 5.5} cy={2.5 + r * 5.5} r={1.55} fill="currentColor" />
      ))}
      <circle cx={13.5} cy={8} r={1.6} fill="none" stroke="var(--ember)" strokeWidth={1} />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="inline-flex items-center gap-2.5 text-ink">
      <Mark />
      <span className="text-[1.0625rem] font-[560] tracking-[-0.02em]" style={{ fontVariationSettings: '"wdth" 92' }}>
        Unbarked
      </span>
    </span>
  );
}
