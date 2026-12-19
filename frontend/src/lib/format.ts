// Presentation-only formatting. No business rules live here.
import type { EventStatus, OutboxStatus } from '../api/types';

export const TZ = 'Asia/Shanghai';

type Parts = { y: string; m: string; d: string; H: string; M: string };

const fmtCache = new Map<string, Intl.DateTimeFormat>();
function parts(iso: string, tz = TZ): Parts | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  let f = fmtCache.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat('en-CA', {
      timeZone: tz,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    });
    fmtCache.set(tz, f);
  }
  const p: Record<string, string> = {};
  for (const x of f.formatToParts(date)) p[x.type] = x.value;
  return { y: p.year, m: p.month, d: p.day, H: p.hour === '24' ? '00' : p.hour, M: p.minute };
}

/** 2026.12.26 */
export function fmtDate(iso: string | null | undefined, tz = TZ): string {
  const p = iso ? parts(iso, tz) : null;
  return p ? `${p.y}.${p.m}.${p.d}` : '—';
}

/** 14:00 */
export function fmtTime(iso: string | null | undefined, tz = TZ): string {
  const p = iso ? parts(iso, tz) : null;
  return p ? `${p.H}:${p.M}` : '—';
}

/** 2026.12.26 14:00 */
export function fmtDateTime(iso: string | null | undefined, tz = TZ): string {
  const p = iso ? parts(iso, tz) : null;
  return p ? `${p.y}.${p.m}.${p.d} ${p.H}:${p.M}` : '—';
}

/** 12.23 16:30 */
export function fmtShort(iso: string | null | undefined, tz = TZ): string {
  const p = iso ? parts(iso, tz) : null;
  return p ? `${p.m}.${p.d} ${p.H}:${p.M}` : '—';
}

/** 2026.12.26 14:00–16:00 (same day) */
export function fmtRange(start: string, end: string, tz = TZ): string {
  const a = parts(start, tz);
  const b = parts(end, tz);
  if (!a || !b) return '—';
  if (a.y === b.y && a.m === b.m && a.d === b.d) return `${a.y}.${a.m}.${a.d} ${a.H}:${a.M}–${b.H}:${b.M}`;
  return `${a.y}.${a.m}.${a.d} ${a.H}:${a.M} – ${b.y}.${b.m}.${b.d} ${b.H}:${b.M}`;
}

/** Full timestamp with seconds, for evidence panes. */
export function fmtStamp(iso: string | null | undefined, tz = TZ): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  }).format(d);
}

/** Fee display: 0 → 免费, 2000 → ¥20 */
export function fmtFee(cents: number): string {
  if (!cents) return '免费';
  return `¥${fmtYuanNumber(cents)}`;
}

export function fmtYuanNumber(cents: number): string {
  const v = cents / 100;
  return Number.isInteger(v)
    ? v.toLocaleString('zh-CN')
    : v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** Budget display: ¥1,280 */
export function fmtYuan(cents: number): string {
  return `¥${fmtYuanNumber(cents)}`;
}

export function fmtBytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return '—';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

export function fmtMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—';
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
}

export function fmtPercent(rate: number | null | undefined): string {
  if (rate === null || rate === undefined) return '—';
  // API returns a 0–1 ratio; tolerate an already-multiplied percentage.
  const pct = rate <= 1 ? rate * 100 : rate;
  const r = Math.round(pct * 10) / 10;
  return `${Number.isInteger(r) ? r : r.toFixed(1)}%`;
}

export function shortHash(h: string | null | undefined, n = 12): string {
  return h ? `${h.slice(0, n)}…` : '—';
}

/** ISO → value for <input type="datetime-local"> in the event timezone. */
export function toInputValue(iso: string | null | undefined, tz = TZ): string {
  const p = iso ? parts(iso, tz) : null;
  return p ? `${p.y}-${p.m}-${p.d}T${p.H}:${p.M}` : '';
}

/** Offset string like +08:00 for a timezone at a given instant. */
function tzOffset(tz: string, at: Date): string {
  try {
    const f = new Intl.DateTimeFormat('en-US', { timeZone: tz, timeZoneName: 'longOffset' });
    const name = f.formatToParts(at).find((x) => x.type === 'timeZoneName')?.value || 'GMT+08:00';
    const m = /GMT([+-]\d{2}):?(\d{2})?/.exec(name);
    if (!m) return '+00:00';
    return `${m[1]}:${m[2] || '00'}`;
  } catch {
    return '+08:00';
  }
}

/** <input type="datetime-local"> value interpreted in tz → ISO-8601 with offset. */
export function fromInputValue(v: string, tz = TZ): string {
  if (!v) return '';
  const base = v.length === 16 ? `${v}:00` : v;
  const off = tzOffset(tz, new Date(`${base}Z`));
  return `${base}${off}`;
}

export const EVENT_STATUS: Record<EventStatus, { label: string; tone: 'teal' | 'orange' | 'gray' | 'red' | 'blue' }> = {
  draft: { label: '筹备中', tone: 'teal' },
  published: { label: '报名中', tone: 'blue' },
  closed: { label: '已截止', tone: 'orange' },
  ended: { label: '已结束', tone: 'orange' },
  cancelled: { label: '已取消', tone: 'gray' },
};

export const CLOSED_REASON: Record<string, string> = {
  full: '名额已满',
  deadline: '报名已截止',
  not_published: '活动尚未发布',
  ended: '活动已结束',
  cancelled: '活动已取消',
};

export const OUTBOX_STATUS: Record<OutboxStatus, { label: string; tone: string }> = {
  queued: { label: '已排队', tone: 'gray' },
  sending: { label: '发送中', tone: 'blue' },
  retry: { label: '重试中', tone: 'amber' },
  accepted: { label: '提供商已接受', tone: 'teal-light' },
  delivered: { label: '已送达', tone: 'teal' },
  failed: { label: '失败', tone: 'red' },
  dead: { label: '失败队列', tone: 'red' },
  superseded: { label: '已作废', tone: 'strike' },
  cancelled: { label: '已取消', tone: 'strike' },
  skipped: { label: '未开启提醒', tone: 'gray' },
};

export const KIND_LABEL: Record<string, string> = {
  confirmation: '报名成功通知',
  reminder: '行前提醒',
};

export function shortTitle(title: string): string {
  return (title || '').split(/[｜|]/)[0].trim() || title;
}

export function subtitleOf(title: string, subtitle?: string | null): string {
  if (subtitle) return subtitle;
  const parts2 = (title || '').split(/[｜|]/);
  return parts2.length > 1 ? parts2.slice(1).join(' ').trim() : '';
}
