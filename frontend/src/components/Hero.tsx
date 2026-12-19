import type { ReactNode } from 'react';
import { Brush } from './Logo';
import { SoundWaveMotion } from './motion/SoundWaveMotion';
import { Pill } from './ui';

/** Paper banner with live title text on the left, a decorative illustration faded in on the right and a decorative live sound-wave band along its bottom-right edge (never under the text column). */
export function Hero({ art, status, title, subtitle, meta, actions, compact }: { art: string; status?: { label: string; tone: string; testId?: string }; title: string; subtitle?: string; meta?: ReactNode; actions?: ReactNode; compact?: boolean }) {
  return (
    <section className="hero" style={compact ? { minHeight: 226 } : undefined} aria-label="活动概要">
      <img className="hero__art" src={art} alt="" />
      <SoundWaveMotion />
      <div className="hero__text">
        {status ? (
          <Pill tone={status.tone} testId={status.testId}>
            {status.label}
          </Pill>
        ) : null}
        <h1 className="hero__title" title={title}>
          {title}
        </h1>
        {subtitle ? <div className="hero__sub">{subtitle}</div> : null}
        <Brush width={130} />
        {meta ? <div className="hero__meta">{meta}</div> : null}
        {actions ? <div className="hero__actions">{actions}</div> : null}
      </div>
    </section>
  );
}
