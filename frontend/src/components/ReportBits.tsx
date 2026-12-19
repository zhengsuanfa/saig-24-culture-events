import type { Report } from '../api/types';
import { fmtPercent } from '../lib/format';
import { soundIcon } from '../lib/sound';
import { Icon } from './Icon';
import { Progress } from './ui';

export function Donut({ rate, size = 66 }: { rate: number | null; size?: number }) {
  const r = 25;
  const c = 2 * Math.PI * r;
  const pct = rate === null ? 0 : Math.max(0, Math.min(1, rate <= 1 ? rate : rate / 100));
  return (
    <svg className="donut" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r={r} fill="none" stroke="#e3f1ec" strokeWidth="9" />
      {rate !== null ? (
        <circle cx="32" cy="32" r={r} fill="none" stroke="#127a68" strokeWidth="9" strokeDasharray={`${c * pct} ${c}`} strokeLinecap="butt" transform="rotate(-90 32 32)" />
      ) : null}
    </svg>
  );
}

/** Five headline numbers of a report. All values come from the API. */
export function ReportStats({ stats }: { stats: Report['stats'] }) {
  return (
    <section className="card report-stats" aria-label="到场统计">
      <div className="rstat">
        <Icon name="clipboardList" size={44} strokeWidth={1.4} />
        <div>
          <div className="rstat__label">报名</div>
          <div className="rstat__value">
            <span data-testid="report-registered">{stats.registered}</span>
            <small>人</small>
          </div>
          <div className="rstat__note">
            名额 {stats.capacity} · 余 {stats.remaining}
            {stats.cancelled ? ` · 取消 ${stats.cancelled}` : ''}
          </div>
        </div>
      </div>
      <div className="rstat">
        <Icon name="calendarCheck" size={44} strokeWidth={1.4} />
        <div>
          <div className="rstat__label">签到</div>
          <div className="rstat__value">
            <span data-testid="report-arrived">{stats.arrived}</span>
            <small>人</small>
          </div>
        </div>
      </div>
      <div className="rstat">
        <Icon name="userMinus" size={44} strokeWidth={1.4} />
        <div>
          <div className="rstat__label">未到</div>
          <div className="rstat__value">
            <span data-testid="report-absent">{stats.absent}</span>
            <small>人</small>
          </div>
        </div>
      </div>
      <div className="rstat">
        <Donut rate={stats.attendance_rate} />
        <div>
          <div className="rstat__label">到场率</div>
          <div className="rstat__value" data-testid="report-rate">
            {fmtPercent(stats.attendance_rate)}
          </div>
          {stats.attendance_rate === null ? <div className="rstat__note">暂无报名，无法计算</div> : null}
        </div>
      </div>
      <div className="rstat">
        <Icon name="send" size={44} strokeWidth={1.4} />
        <div>
          <div className="rstat__label">行前提醒送达</div>
          <div className="rstat__value">
            <span data-testid="report-reminded">{stats.reminders.reminder.delivered}</span>
            <small>人</small>
          </div>
          <div className="rstat__note">
            目标 {stats.reminders.reminder.targets}
            {stats.reminders.reminder.accepted ? ` · 提供商接受 ${stats.reminders.reminder.accepted}` : ''}
            {stats.reminders.reminder.failed ? ` · 失败 ${stats.reminders.reminder.failed}` : ''}
          </div>
        </div>
      </div>
    </section>
  );
}

export function SoundBars({ sounds }: { sounds: Report['stats']['sounds'] }) {
  const max = Math.max(1, ...sounds.by_category.map((c) => c.count));
  if (!sounds.by_category.length) return <p className="muted">还没有声音归档。</p>;
  return (
    <div className="archive-bars">
      {sounds.by_category.map((c) => (
        <div key={c.category} className="sound-row" data-testid={`report-sound-${c.category}`}>
          <Icon name={soundIcon(c.category)} size={24} />
          <span className="truncate" title={c.category}>
            {c.category}
          </span>
          <span>{c.count} 段</span>
          <Progress value={c.count} max={max} label={`${c.category} ${c.count} 段`} />
        </div>
      ))}
    </div>
  );
}

/** Decorative waveform bars (no audio is implied). */
export function Wave({ n = 34 }: { n?: number }) {
  return (
    <div className="wave" aria-hidden="true">
      {Array.from({ length: n }, (_, i) => (
        <span key={i} style={{ height: `${8 + Math.round(Math.abs(Math.sin(i * 1.7) * 22 + Math.cos(i * 0.6) * 6))}px` }} />
      ))}
    </div>
  );
}
