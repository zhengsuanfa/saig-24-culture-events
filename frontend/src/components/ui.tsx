import { useEffect, useId, useRef, useState } from 'react';
import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { ApiError } from '../api/client';
import type { OutboxStatus } from '../api/types';
import { useAuthRedirect } from '../lib/hooks';
import { OUTBOX_STATUS } from '../lib/format';
import { Icon } from './Icon';
import type { IconName } from './Icon';

type Variant = 'primary' | 'outline' | 'soft' | 'ghost' | 'danger' | 'danger-outline';
type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: 'sm' | 'md' | 'lg';
  icon?: IconName;
  iconRight?: IconName;
  busy?: boolean;
  block?: boolean;
};

export function Button({ variant = 'outline', size = 'md', icon, iconRight, busy, block, className, children, disabled, type, ...rest }: BtnProps) {
  const cls = ['btn', `btn--${variant}`, size !== 'md' ? `btn--${size}` : '', block ? 'btn--block' : '', className || ''].filter(Boolean).join(' ');
  const iconSize = size === 'lg' ? 22 : size === 'sm' ? 16 : 18;
  return (
    <button type={type || 'button'} className={cls} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy ? <span className="spinner" aria-hidden="true" /> : icon ? <Icon name={icon} size={iconSize} /> : null}
      {children}
      {iconRight && !busy ? <Icon name={iconRight} size={iconSize} /> : null}
    </button>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="row" role="status">
      <span className="spinner" aria-hidden="true" />
      {label ? <span>{label}</span> : <span className="sr-only">加载中</span>}
    </span>
  );
}

export function Loading({ label = '加载中…' }: { label?: string }) {
  return (
    <div className="loading-block" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      {label}
    </div>
  );
}

export function Skeleton({ h = 16, w = '100%', style }: { h?: number; w?: number | string; style?: CSSProperties }) {
  return <div className="skeleton" style={{ height: h, width: w, ...style }} aria-hidden="true" />;
}

const TONE_CLASS: Record<string, string> = { teal: '', orange: 'pill--orange', gray: 'pill--gray', red: 'pill--red', blue: 'pill--blue' };
export function Pill({ tone = 'teal', children, testId }: { tone?: string; children: ReactNode; testId?: string }) {
  return (
    <span className={`pill ${TONE_CLASS[tone] || ''}`} data-testid={testId}>
      {children}
    </span>
  );
}

export function Tag({ tone, children, title }: { tone?: 'teal' | 'orange' | 'red' | 'amber' | 'blue'; children: ReactNode; title?: string }) {
  return (
    <span className={`tag ${tone ? `tag--${tone}` : ''}`} title={title}>
      {children}
    </span>
  );
}

export function OutboxChip({ status, prefix }: { status: OutboxStatus | null | undefined; prefix?: string }) {
  if (!status) return <span className="chip">{prefix ? `${prefix}：` : ''}—</span>;
  const meta = OUTBOX_STATUS[status] || { label: status, tone: 'gray' };
  return (
    <span className={`chip chip--${meta.tone}`} title={`${prefix ? prefix + '：' : ''}${meta.label}（${status}）`}>
      <span className="chip__dot" aria-hidden="true" />
      {prefix ? <span className="muted">{prefix}</span> : null}
      {meta.label}
    </span>
  );
}

const AVATAR_COLORS = ['#127a68', '#cf5a20', '#2f6b9a', '#8a6a2f', '#0b5a4c', '#9b4d6a', '#4b7a3a'];
export function Avatar({ name, size = 34 }: { name: string; size?: number }) {
  const ch = (name || '?').trim().charAt(0) || '?';
  let h = 0;
  for (const c of name || '') h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return (
    <span className="avatar" style={{ width: size, height: size, fontSize: Math.round(size * 0.46), background: AVATAR_COLORS[h % AVATAR_COLORS.length] }} aria-hidden="true">
      {ch}
    </span>
  );
}

export function Progress({ value, max, label }: { value: number; max: number; label?: string }) {
  const pct = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-label={label}>
      <div className="progress__bar" style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled, testId }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean; testId?: string }) {
  return (
    <span className="toggle">
      <input type="checkbox" role="switch" checked={checked} aria-checked={checked} aria-label={label} disabled={disabled} onChange={(e) => onChange(e.target.checked)} data-testid={testId} />
      <span className="toggle__track" />
      <span className="toggle__thumb" />
    </span>
  );
}

export function Empty({ icon = 'inbox', title, children, action }: { icon?: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty__icon">
        <Icon name={icon} size={26} />
      </div>
      <div className="empty__title">{title}</div>
      {children ? <div>{children}</div> : null}
      {action}
    </div>
  );
}

/** Error banner for an ApiError. 401 redirects to /login automatically. */
export function ErrorBanner({ error, onRetry, title, compact }: { error: ApiError | null | undefined; onRetry?: () => void; title?: string; compact?: boolean }) {
  const redirect = useAuthRedirect();
  useEffect(() => {
    if (error && error.status === 401) redirect(error);
  }, [error, redirect]);
  if (!error) return null;
  let head = title || '操作失败';
  let body = error.message;
  if (error.code === 'NETWORK') {
    head = '网络异常';
    // the local address is compiled out of the public static demo build (it has no backend at all)
    body = `无法连接后端服务${import.meta.env.VITE_STATIC_DEMO === '1' ? '' : '（127.0.0.1:8124）'}。请确认后端已启动，然后重试。`;
  } else if (error.code === 'TIMEOUT') {
    head = '请求超时';
    body = '服务响应超时，可以重试；已提交的写操作有幂等保护，不会重复执行。';
  } else if (error.status === 403) {
    head = '无权限';
    body = error.message || '当前账号无权访问该资源（每个活动的数据只对其组织者开放）。';
  } else if (error.status === 404) {
    head = '未找到';
  } else if (error.status === 429) {
    head = '请求太频繁';
  } else if (error.status === 401) {
    head = '登录已失效';
    body = '正在跳转到登录页…';
  }
  return (
    <div className="banner banner--error" role="alert">
      <Icon name="alert" size={20} />
      <div className="banner__body">
        <div className="banner__title">
          {head}
          {error.code && !['NETWORK', 'TIMEOUT'].includes(error.code) ? <span className="rid"> · {error.code}</span> : null}
        </div>
        {!compact || body !== head ? <div>{body}</div> : null}
        {error.requestId ? <div className="rid">requestId: {error.requestId}</div> : null}
        {onRetry ? (
          <div className="banner__actions">
            <Button size="sm" icon="refresh" onClick={onRetry}>
              重试
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** Full-area state for failed page loads, including 403/404 pages. */
export function LoadFailed({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  if (error.status === 403 || error.status === 404) {
    return (
      <div className="state-page">
        <div className="card" style={{ maxWidth: 520, width: '100%' }}>
          <Empty icon={error.status === 403 ? 'lock' : 'search'} title={error.status === 403 ? '无权访问此活动' : '活动不存在或已删除'} action={<Link className="btn btn--outline" to="/">返回我的活动</Link>}>
            <p>{error.status === 403 ? '每个活动的报名数据只对其所属组织者开放，系统已拒绝本次读取。' : error.message}</p>
            {error.requestId ? <p className="rid mt-8">requestId: {error.requestId}</p> : null}
          </Empty>
        </div>
      </div>
    );
  }
  return (
    <div style={{ padding: 16 }}>
      <ErrorBanner error={error} onRetry={onRetry} title="加载失败" />
    </div>
  );
}

/** Native <dialog> modal: Esc closes, focus is trapped by the browser. */
export function Modal({ open, onClose, title, children, footer, wide, testId, drawer }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean; testId?: string; drawer?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className={drawer ? 'drawer' : `modal ${wide ? 'modal--wide' : ''}`}
      aria-labelledby={titleId}
      data-testid={testId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      {open ? (
        <div className="modal__inner">
          <div className="modal__head">
            <div className="modal__title" id={titleId}>
              {title}
            </div>
            <button type="button" className="icon-btn" onClick={onClose} aria-label="关闭">
              <Icon name="x" size={20} />
            </button>
          </div>
          <div className="modal__body">{children}</div>
          {footer ? <div className="modal__foot">{footer}</div> : null}
        </div>
      ) : null}
    </dialog>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  title,
  children,
  confirmText = '确认',
  danger,
  onConfirm,
  testId,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  confirmText?: string;
  danger?: boolean;
  onConfirm: () => Promise<void> | void;
  testId?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  useEffect(() => {
    if (open) setErr(null);
  }, [open]);
  return (
    <Modal
      open={open}
      onClose={() => !busy && onClose()}
      title={title}
      testId={testId}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            取消
          </Button>
          <Button
            variant={danger ? 'danger' : 'primary'}
            busy={busy}
            data-testid={testId ? `${testId}-confirm` : undefined}
            onClick={async () => {
              setBusy(true);
              setErr(null);
              try {
                await onConfirm();
                onClose();
              } catch (e) {
                setErr(e as ApiError);
              } finally {
                setBusy(false);
              }
            }}
          >
            {confirmText}
          </Button>
        </>
      }
    >
      <div className="stack">
        <div>{children}</div>
        <ErrorBanner error={err} />
      </div>
    </Modal>
  );
}

/** Small popover menu with outside-click / Esc closing. */
export function Menu({ trigger, children, align = 'right', up }: { trigger: (p: { open: boolean; toggle: () => void; id: string }) => ReactNode; children: (close: () => void) => ReactNode; align?: 'left' | 'right'; up?: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);
  return (
    <div className="menu-wrap" ref={ref}>
      {trigger({ open, toggle: () => setOpen((o) => !o), id })}
      {open ? (
        <div className="menu" id={id} role="menu" style={{ [align]: 0, ...(up ? { bottom: 'calc(100% + 6px)' } : { top: 'calc(100% + 6px)' }) }}>
          {children(() => setOpen(false))}
        </div>
      ) : null}
    </div>
  );
}

export function FileMeta({ info, expected }: { info: { filename: string; size: number; sha256: string } | null; expected?: string }) {
  if (!info) return null;
  const match = expected && info.sha256 ? expected === info.sha256 : null;
  return (
    <div className="file-meta" role="status" aria-live="polite">
      <div>
        已下载 <b>{info.filename}</b> · {info.size.toLocaleString('zh-CN')} 字节
      </div>
      <div className="mono">sha256 {info.sha256 || '（响应未带哈希头）'}</div>
      {match !== null ? <div style={{ color: match ? 'var(--teal-600)' : 'var(--red)' }}>{match ? '✓ 与服务端登记的哈希一致' : '✗ 与服务端登记的哈希不一致'}</div> : null}
    </div>
  );
}
