import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiError, auth } from '../api/client';

export function toApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e;
  const msg = e instanceof Error ? e.message : String(e);
  return new ApiError(0, 'CLIENT_ERROR', msg || '未知错误', '');
}

export type LoadState<T> = {
  data: T | undefined;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
  setData: (d: T | ((prev: T | undefined) => T)) => void;
};

/** Load data with loading/error/retry state. Stale responses are discarded. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]): LoadState<T> {
  const [data, setDataState] = useState<T | undefined>(undefined);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    fnRef
      .current()
      .then((d) => {
        if (!alive) return;
        setDataState(d);
        setLoading(false);
      })
      .catch((e) => {
        if (!alive) return;
        setError(toApiError(e));
        setLoading(false);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const setData = useCallback((d: T | ((prev: T | undefined) => T)) => {
    setDataState((prev) => (typeof d === 'function' ? (d as (p: T | undefined) => T)(prev) : d));
  }, []);
  return { data, error, loading, reload, setData };
}

/** Redirect to /login on 401, preserving the current location. */
export function useAuthRedirect() {
  const navigate = useNavigate();
  const location = useLocation();
  return useCallback(
    (e: ApiError) => {
      if (e.status === 401) {
        auth.clear();
        navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`, { replace: true });
        return true;
      }
      return false;
    },
    [navigate, location.pathname, location.search],
  );
}

/** Map FastAPI-style 422 details (array of {loc,msg} or {field: msg}) to field → message. */
export function fieldErrors(details: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!details) return out;
  const list = Array.isArray(details)
    ? details
    : typeof details === 'object' && details !== null && Array.isArray((details as any).errors)
      ? (details as any).errors
      : typeof details === 'object' && details !== null && Array.isArray((details as any).fields)
        ? (details as any).fields
        : null;
  if (list) {
    for (const it of list) {
      if (!it || typeof it !== 'object') continue;
      const loc = (it as any).loc ?? (it as any).field ?? (it as any).path;
      const msg = (it as any).msg ?? (it as any).message ?? '格式不正确';
      let key = '';
      if (Array.isArray(loc)) key = String([...loc].reverse().find((x) => typeof x === 'string' && x !== 'body') ?? '');
      else if (typeof loc === 'string') key = loc.split('.').pop() || loc;
      if (key && !out[key]) out[key] = String(msg);
      else if (!key) out._ = String(msg);
    }
    return out;
  }
  if (typeof details === 'object' && details !== null) {
    for (const [k, v] of Object.entries(details as Record<string, unknown>)) {
      if (typeof v === 'string') out[k] = v;
      else if (Array.isArray(v) && typeof v[0] === 'string') out[k] = v[0];
    }
  }
  return out;
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

export function useInterval(fn: () => void, ms: number | null) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (ms === null) return;
    const t = setInterval(() => ref.current(), ms);
    return () => clearInterval(t);
  }, [ms]);
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** Strip API_BASE from an absolute API path so it can be passed to download()/blobUrl(). */
export function apiPath(url: string, base: string): string {
  if (url.startsWith(base)) return url.slice(base.length);
  try {
    const u = new URL(url, window.location.origin);
    if (u.origin === window.location.origin && u.pathname.startsWith(base)) return u.pathname.slice(base.length) + u.search;
  } catch {
    /* not a URL */
  }
  return url;
}
