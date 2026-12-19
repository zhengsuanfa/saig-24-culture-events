import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { ApiError, auth } from '../api/client';
import { Icon } from './Icon';

type Kind = 'ok' | 'err' | 'warn' | 'info';
type ToastT = { id: number; kind: Kind; text: string; requestId?: string };
type Ctx = {
  push: (kind: Kind, text: string, requestId?: string) => void;
  ok: (text: string) => void;
  err: (e: unknown, prefix?: string) => void;
};

const ToastCtx = createContext<Ctx | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastT[]>([]);
  const seq = useRef(0);
  const navigate = useNavigate();
  const location = useLocation();
  const locRef = useRef(location);
  locRef.current = location;

  const remove = useCallback((id: number) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const push = useCallback(
    (kind: Kind, text: string, requestId?: string) => {
      const id = ++seq.current;
      setItems((xs) => [...xs.slice(-3), { id, kind, text, requestId }]);
      setTimeout(() => remove(id), kind === 'err' ? 9000 : 4500);
    },
    [remove],
  );
  const ctx = useMemo<Ctx>(
    () => ({
      push,
      ok: (text) => push('ok', text),
      err: (e, prefix) => {
        if (e instanceof ApiError) {
          if (e.status === 401) {
            auth.clear();
            const l = locRef.current;
            navigate(`/login?next=${encodeURIComponent(l.pathname + l.search)}`, { replace: true });
            return;
          }
          if (e.code === 'CANCELLED') {
            push('warn', `${prefix ? prefix + '：' : ''}已取消`);
            return;
          }
          const head = e.status === 403 ? '无权限' : e.code === 'NETWORK' ? '网络异常' : e.code === 'TIMEOUT' ? '请求超时' : '';
          push('err', `${prefix ? prefix + '：' : ''}${head ? head + ' · ' : ''}${e.message}${e.code && !['NETWORK', 'TIMEOUT'].includes(e.code) ? `（${e.code}）` : ''}`, e.requestId);
        } else {
          push('err', `${prefix ? prefix + '：' : ''}${e instanceof Error ? e.message : String(e)}`);
        }
      },
    }),
    [push, navigate],
  );
  return (
    <ToastCtx.Provider value={ctx}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast toast--${t.kind}`}>
            <Icon name={t.kind === 'ok' ? 'checkCircle' : t.kind === 'err' ? 'alert' : 'info'} size={18} />
            <div>
              <div>{t.text}</div>
              {t.requestId ? <div className="rid">requestId: {t.requestId}</div> : null}
            </div>
            <button type="button" className="icon-btn" aria-label="关闭提示" onClick={() => remove(t.id)}>
              <Icon name="x" size={16} />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast(): Ctx {
  const c = useContext(ToastCtx);
  if (!c) throw new Error('ToastProvider missing');
  return c;
}
