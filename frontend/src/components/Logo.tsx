/** 墨以文化 mark: teal vinyl disc with a sound waveform running into it. */
export function LogoMark({ size = 56 }: { size?: number }) {
  return (
    <svg width={size * 1.25} height={size} viewBox="0 0 70 56" aria-hidden="true" focusable="false">
      <path
        d="M1 31h6l2-5 2.5 9 3-17 3 22 3-14 2 8 2.5-5H30"
        fill="none"
        stroke="#127a68"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="44" cy="28" r="25" fill="#127a68" />
      <circle cx="44" cy="28" r="20.5" fill="none" stroke="#0b5a4c" strokeWidth="1.3" />
      <circle cx="44" cy="28" r="16.5" fill="none" stroke="#1f9a82" strokeWidth="1" />
      <circle cx="44" cy="28" r="13" fill="none" stroke="#0b5a4c" strokeWidth="1" />
      <path d="M30 18a17 17 0 0 1 10-6" fill="none" stroke="#7cc4b3" strokeWidth="2" strokeLinecap="round" />
      <circle cx="44" cy="28" r="8" fill="#f3e2cc" />
      <circle cx="44" cy="28" r="5" fill="none" stroke="#127a68" strokeWidth="1.2" />
      <circle cx="44" cy="28" r="1.8" fill="#127a68" />
    </svg>
  );
}

export function Logo({ size = 44, text = '墨以文化', sub }: { size?: number; text?: string; sub?: string }) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      <span className="logo__text">
        <span className="logo__name" style={{ fontSize: Math.round(size * 0.62) }}>
          {text}
        </span>
        {sub ? <span className="logo__sub">{sub}</span> : null}
      </span>
    </span>
  );
}

/** Hand-drawn orange underline stroke used under hero titles. */
export function Brush({ width = 150, className }: { width?: number; className?: string }) {
  return (
    <svg className={className} width={width} height={14} viewBox="0 0 150 14" aria-hidden="true" focusable="false" preserveAspectRatio="none">
      <path d="M2 10C30 4 70 2 148 6" fill="none" stroke="#e8692c" strokeWidth="3.2" strokeLinecap="round" />
    </svg>
  );
}
