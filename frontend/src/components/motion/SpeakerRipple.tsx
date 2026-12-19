import '../../styles/motion.css';

/**
 * CSS-only sound ripples drawn over the recorder speaker of the mobile street art.
 * No JS work, no canvas: three arcs fade in turn (opacity only). Still under
 * prefers-reduced-motion, hidden in print, never receives pointer events or focus.
 */
export function SpeakerRipple() {
  // Arcs centred on the left-middle of the box (= the speaker centre), opening to the right.
  const arcs = [18, 27, 36].map((r) => {
    const a = (38 * Math.PI) / 180;
    const x = (r * Math.cos(a)).toFixed(2);
    const y1 = (30 - r * Math.sin(a)).toFixed(2);
    const y2 = (30 + r * Math.sin(a)).toFixed(2);
    return `M${x} ${y1}A${r} ${r} 0 0 1 ${x} ${y2}`;
  });
  return (
    <svg className="m-ripple" viewBox="0 0 60 60" focusable="false" aria-hidden="true" data-testid="register-ripple">
      {arcs.map((d, i) => (
        <g key={d}>
          <path className={`m-ripple__shade r${i + 1}`} d={d} />
          <path className={`m-ripple__line r${i + 1}`} d={d} />
        </g>
      ))}
    </svg>
  );
}
