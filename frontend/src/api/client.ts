// Single configurable API client. The UI never re-implements business rules;
// every number shown comes from these calls.
import type {
  Archive, Checkin, Clock, DemoSession, DemoState, EventInput, EventT, Job, JudgeCase, JudgeRun, LlmPing, LlmStatus,
  MailboxMessage, MaterialsResponse, Me, NotificationsResponse, Outbox, Page, Plan, PlanResponse,
  PublicEvent, Ready, RegistrationAdmin, RegistrationInput, RegistrationReceipt, Report, Revision, ScanResult,
} from './types';

export const API_BASE: string = (import.meta.env.VITE_API_BASE as string | undefined) || '/api/v1';
const DEFAULT_TIMEOUT = 20000;

/*
 * Static demo build (VITE_STATIC_DEMO=1, used only for the public Netlify copy): no backend at all.
 * GET requests are answered from /demo/index.json + /demo/api/* — snapshots exported by
 * scripts/static-demo/export.mjs from a real local run. Every write is refused with STATIC_DEMO and a
 * "run it locally" message; nothing pretends to succeed and nothing is sent anywhere. The default
 * build (and every test) never takes this path.
 */
export const STATIC_DEMO: boolean = import.meta.env.VITE_STATIC_DEMO === '1';
export const STATIC_DEMO_NOTE = '线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）';
type StaticEntry = { file: string; type: string; disposition?: string; sha256?: string };
let staticIndex: Promise<Record<string, StaticEntry>> | null = null;
/** Same rule as the exporter: the snapshot file name of an API path. */
export const staticFile = (path: string) => 'api/' + path.replace(/^\//, '').replace(/[^A-Za-z0-9._-]/g, '_');
function staticKey(method: string, path: string) {
  const [p, qs] = path.split('?');
  return `${method} ${p}${qs ? '?' + qs.split('&').sort().join('&') : ''}`;
}
function staticUnavailable(method: string, path: string) {
  const what = /mailbox/.test(path) ? '本地信箱'
    : /\/clock/.test(path) ? '演示时钟'
    : /\/registrations$/.test(path) && method === 'POST' ? '报名'
    : /\/(plan|copy|materials)$/.test(path) && method === 'POST' ? '生成（模型与渲染）'
    : /\/judge\/runs/.test(path) ? '用例实测'
    : method === 'GET' ? '这份数据' : '此操作';
  return new ApiError(0, 'STATIC_DEMO', `线上为静态演示版，${what}不可用，请本地运行（见 README）`, '');
}
async function staticLookup(method: string, path: string): Promise<StaticEntry> {
  staticIndex ??= fetch('/demo/index.json').then((r) => {
    if (!r.ok) throw new ApiError(r.status, 'STATIC_DEMO', '演示数据加载失败', '');
    return r.json().then((j) => j.entries as Record<string, StaticEntry>);
  });
  const idx = await staticIndex;
  const e = idx[staticKey(method, path)] || (method === 'GET' ? idx[staticKey('GET', path.split('?')[0])] : undefined);
  if (!e) throw staticUnavailable(method, path);
  return e;
}
async function staticFetch(method: string, path: string): Promise<{ res: Response; entry: StaticEntry }> {
  const entry = await staticLookup(method, path);
  const res = await fetch('/demo/' + entry.file);
  if (!res.ok) throw new ApiError(res.status, 'STATIC_DEMO', '演示数据加载失败', '');
  return { res, entry };
}

export class ApiError extends Error {
  status: number;
  code: string;
  requestId: string;
  details: unknown;
  constructor(status: number, code: string, message: string, requestId: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

const TOKEN_KEY = 'saig24.token';
export const auth = {
  get: (): string | null => (STATIC_DEMO ? 'static-demo' : localStorage.getItem(TOKEN_KEY)),
  set: (t: string) => { if (!STATIC_DEMO) localStorage.setItem(TOKEN_KEY, t); },
  clear: () => { if (!STATIC_DEMO) localStorage.removeItem(TOKEN_KEY); },
};

type Opts = { method?: string; body?: unknown; form?: FormData; headers?: Record<string, string>; signal?: AbortSignal; timeout?: number; anonymous?: boolean };

export async function request<T>(path: string, opts: Opts = {}): Promise<T> {
  if (STATIC_DEMO) {
    const { res, entry } = await staticFetch(opts.method || (opts.body !== undefined || opts.form ? 'POST' : 'GET'), path);
    return (entry.type.includes('application/json') ? await res.json() : await res.text()) as T;
  }
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(new DOMException('timeout', 'TimeoutError')), opts.timeout ?? DEFAULT_TIMEOUT);
  const onAbort = () => ctl.abort(opts.signal?.reason);
  opts.signal?.addEventListener('abort', onAbort);
  const headers: Record<string, string> = { Accept: 'application/json', ...(opts.headers || {}) };
  const token = auth.get();
  if (token && !opts.anonymous) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(API_BASE + path, { method: opts.method || (body ? 'POST' : 'GET'), headers, body, signal: ctl.signal });
  } catch (e) {
    const timedOut = ctl.signal.reason instanceof DOMException && ctl.signal.reason.name === 'TimeoutError';
    if (opts.signal?.aborted) throw new ApiError(0, 'CANCELLED', '已取消', '');
    throw new ApiError(0, timedOut ? 'TIMEOUT' : 'NETWORK', timedOut ? '请求超时，请重试' : '网络连接失败，请检查后端是否启动', '');
  } finally {
    clearTimeout(timer);
    opts.signal?.removeEventListener('abort', onAbort);
  }
  const rid = res.headers.get('X-Request-ID') || '';
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get('Content-Type') || '';
  const data = ct.includes('application/json') ? await res.json() : await res.text();
  if (!res.ok) {
    const err = (data && (data as any).error) || {};
    throw new ApiError(res.status, err.code || `HTTP_${res.status}`, err.message || String(data).slice(0, 200), err.requestId || rid, err.details);
  }
  return data as T;
}

/** Download an authenticated binary and trigger a browser save. Returns sha256 header. */
export async function download(path: string, fallbackName: string): Promise<{ filename: string; sha256: string; size: number }> {
  const headers: Record<string, string> = {};
  const token = auth.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  let res: Response;
  if (STATIC_DEMO) {
    const got = await staticFetch('GET', path);
    const h = new Headers({ 'Content-Type': got.entry.type });
    if (got.entry.disposition) h.set('Content-Disposition', got.entry.disposition);
    if (got.entry.sha256) h.set('X-Content-SHA256', got.entry.sha256);
    res = new Response(await got.res.blob(), { status: 200, headers: h });
  } else res = await fetch(API_BASE + path, { headers });
  if (!res.ok) {
    let msg = `下载失败 (${res.status})`;
    try { msg = (await res.json()).error.message; } catch { /* binary */ }
    throw new ApiError(res.status, 'DOWNLOAD_FAILED', msg, res.headers.get('X-Request-ID') || '');
  }
  const blob = await res.blob();
  const cd = res.headers.get('Content-Disposition') || '';
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd) || /filename="?([^";]+)"?/.exec(cd);
  const filename = m ? decodeURIComponent(m[1]) : fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return { filename, sha256: res.headers.get('X-Content-SHA256') || '', size: blob.size };
}

/** Fetch an authenticated binary as an object URL (for <img> previews). */
export async function blobUrl(path: string): Promise<string> {
  if (STATIC_DEMO) return URL.createObjectURL(await (await staticFetch('GET', path)).res.blob());
  const headers: Record<string, string> = {};
  const token = auth.get();
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(API_BASE + path, { headers });
  if (!res.ok) throw new ApiError(res.status, 'FETCH_FAILED', `加载失败 (${res.status})`, res.headers.get('X-Request-ID') || '');
  return URL.createObjectURL(await res.blob());
}

export function newIdempotencyKey(): string {
  return (crypto as any).randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export async function waitJob(id: string, onProgress?: (j: Job) => void, signal?: AbortSignal, timeoutMs = 60000): Promise<Job> {
  const t0 = Date.now();
  for (;;) {
    if (signal?.aborted) throw new ApiError(0, 'CANCELLED', '已取消', '');
    const j = await request<Job>(`/jobs/${id}`, { signal });
    onProgress?.(j);
    if (j.status === 'succeeded') return j;
    if (j.status === 'failed' || j.status === 'cancelled') throw new ApiError(500, j.error?.code || 'JOB_FAILED', j.error?.message || '任务失败', '');
    if (Date.now() - t0 > timeoutMs) throw new ApiError(0, 'TIMEOUT', '任务超时，可稍后在任务状态中查看', '');
    await new Promise((r) => setTimeout(r, 500));
  }
}

const q = (o: Record<string, string | number | undefined | null>) => {
  const s = Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&');
  return s ? `?${s}` : '';
};

export const api = {
  health: () => request<{ status: string; version: string; env: string }>('/health', { anonymous: true }),
  ready: () => request<Ready>('/ready', { anonymous: true }),

  login: (username: string, password: string) => request<Me>('/auth/login', { body: { username, password }, anonymous: true }),
  me: () => request<Me>('/auth/me'),

  listEvents: () => request<EventT[]>('/events'),
  createEvent: (input: EventInput) => request<EventT>('/events', { body: input }),
  getEvent: (id: string) => request<EventT>(`/events/${id}`),
  updateEvent: (id: string, patch: Partial<EventInput> & { reminders_enabled?: boolean }) => request<EventT>(`/events/${id}`, { method: 'PATCH', body: patch }),
  duplicateEvent: (id: string) => request<EventT>(`/events/${id}/duplicate`, { method: 'POST' }),
  publish: (id: string) => request<{ event: EventT; superseded: number; scheduled: number; materials_job: Job | null }>(`/events/${id}/publish`, { method: 'POST' }),

  getPlan: (id: string) => request<PlanResponse>(`/events/${id}/plan`),
  generatePlan: (id: string, engine: 'rules' | 'llm', instructions = '', fallbackRules = false) =>
    request<Job>(`/events/${id}/plan`, { body: { engine, instructions, fallback_rules: fallbackRules } }),
  savePlan: (id: string, plan: Plan, note = '') => request<Revision>(`/events/${id}/plan`, { method: 'PUT', body: { plan, note } }),
  restoreRevision: (id: string, no: number) => request<Revision>(`/events/${id}/plan/revisions/${no}/restore`, { method: 'POST' }),
  togglePrep: (id: string, prepId: string, done: boolean) => request<Revision>(`/events/${id}/plan/prep/${prepId}`, { method: 'PATCH', body: { done } }),
  exportPlanPdf: (id: string) => request<Job>(`/events/${id}/plan/pdf`, { method: 'POST' }),

  getMaterials: (id: string) => request<MaterialsResponse>(`/events/${id}/materials`),
  generateMaterials: (id: string) => request<Job>(`/events/${id}/materials`, { method: 'POST' }),
  generateCopy: (id: string, instructions = '') => request<Job>(`/events/${id}/copy`, { body: { engine: 'llm', instructions } }),
  llmStatus: () => request<LlmStatus>('/llm/status', { anonymous: true }),
  /** Real round trip browser → own backend → model gateway ("只回复 SAIG OK"). */
  llmPing: () => request<LlmPing>('/llm/ping', { method: 'POST', timeout: 45000 }),
  saveCopy: (id: string, channel: 'wechat' | 'moments', text: string) => request<MaterialsResponse>(`/events/${id}/materials/copy`, { method: 'PUT', body: { channel, text } }),

  listRegistrations: (id: string, p: { q?: string; status?: string; page?: number; page_size?: number } = {}) =>
    request<Page<RegistrationAdmin>>(`/events/${id}/registrations${q(p)}`),
  cancelRegistration: (id: string, rid: string) => request<RegistrationAdmin>(`/events/${id}/registrations/${rid}/cancel`, { method: 'POST' }),
  deleteRegistration: (id: string, rid: string) => request<{ deleted: boolean }>(`/events/${id}/registrations/${rid}`, { method: 'DELETE' }),
  exportUrl: (id: string, reason: string) => `/events/${id}/export${q({ format: 'csv', reason })}`,
  purge: (id: string) => request<{ purged: number; retention_until: string }>(`/events/${id}/purge`, { method: 'POST' }),
  audit: (id: string) => request<{ items: { at: string; actor: string; action: string; detail: string; request_id: string }[] }>(`/events/${id}/audit`),

  checkin: (id: string, key: { registration_id?: string; receipt_code?: string }) => request<Checkin>(`/events/${id}/checkins`, { body: key }),
  listCheckins: (id: string) => request<{ items: Checkin[] }>(`/events/${id}/checkins`),
  undoCheckin: (id: string, rid: string) => request<{ removed: boolean }>(`/events/${id}/checkins/${rid}`, { method: 'DELETE' }),
  listArchives: (id: string) => request<{ items: Archive[]; by_category: { category: string; count: number }[] }>(`/events/${id}/archives`),
  uploadArchive: (id: string, category: string, file: File) => {
    const form = new FormData();
    form.append('category', category);
    form.append('file', file);
    return request<Archive>(`/events/${id}/archives`, { form, timeout: 60000 });
  },

  notifications: (id: string, p: { kind?: string; status?: string; page?: number } = {}) => request<NotificationsResponse>(`/events/${id}/notifications${q(p)}`),
  /** Provider receipt timeline for one outbox row (added by frontend; backend route exists). */
  receipts: (id: string, nid: string) =>
    request<{ items: { kind: string; provider: string; provider_ref: string | null; detail: string; at: string }[] }>(`/events/${id}/notifications/${nid}/receipts`),
  retryNotification: (id: string, nid: string) => request<Outbox>(`/events/${id}/notifications/${nid}/retry`, { method: 'POST' }),
  setReminders: (id: string, enabled: boolean) => request<EventT>(`/events/${id}`, { method: 'PATCH', body: { reminders_enabled: enabled } }),

  report: (id: string) => request<Report>(`/events/${id}/report`),
  saveReport: (id: string, body: { review_text: string; next_actions: { text: string; owner: string; done: boolean }[] }) =>
    request<Report>(`/events/${id}/report`, { method: 'PUT', body }),
  reportPdf: (id: string) => request<Job>(`/events/${id}/report/pdf`, { method: 'POST' }),
  /** Model-written review + suggestions from aggregate numbers only (async job). */
  generateSummary: (id: string, instructions = '') => request<Job>(`/events/${id}/report/generate`, { body: { instructions } }),

  clock: () => request<Clock>('/clock'),
  job: (jid: string) => request<Job>(`/jobs/${jid}`),

  // public (no token)
  publicEvent: (slug: string) => request<PublicEvent>(`/public/events/${slug}`, { anonymous: true }),
  register: (slug: string, input: RegistrationInput, idempotencyKey: string, signal?: AbortSignal) =>
    request<RegistrationReceipt>(`/public/events/${slug}/registrations`, { body: input, headers: { 'Idempotency-Key': idempotencyKey }, anonymous: true, signal }),
  publicCancel: (slug: string, cancel_token: string) => request<{ status: string; remaining: number }>(`/public/events/${slug}/cancel`, { body: { cancel_token }, anonymous: true }),
  publicReceipt: (slug: string, cancel_token: string) => request<RegistrationReceipt>(`/public/events/${slug}/receipt`, { body: { cancel_token }, anonymous: true }),
  publicSummary: (slug: string) => request<Report>(`/public/events/${slug}/summary`, { anonymous: true }),
  publicSummaryPdfUrl: (slug: string) => (STATIC_DEMO ? '/demo/' + staticFile(`/public/events/${slug}/summary.pdf`) : `${API_BASE}/public/events/${slug}/summary.pdf`),
  publicPosterUrl: (slug: string) => (STATIC_DEMO ? '/demo/' + staticFile(`/public/events/${slug}/poster.png`) : `${API_BASE}/public/events/${slug}/poster.png`),

  // judge / demo (isolated demo spaces only)
  kitUrl: STATIC_DEMO ? '/demo/' + staticFile('/kit.zip') : `${API_BASE}/kit.zip`,
  judgeCases: () => request<{ cases: JudgeCase[]; scores: [string, number][]; redline: string[] }>('/judge/cases', { anonymous: true }),
  createDemo: () => request<DemoSession>('/demo/sessions', { method: 'POST', anonymous: true, timeout: 60000 }),
  demoState: (demoId: string) => request<DemoState>(`/demo/sessions/${demoId}`),
  resetDemo: (demoId: string) => request<DemoSession>(`/demo/sessions/${demoId}/reset`, { body: { confirm: true }, timeout: 60000 }),
  advanceClock: (demoId: string, body: { preset?: 'reminder' | 'event_end' | 'retention' | 'start'; to?: string }) =>
    request<Clock>(`/demo/sessions/${demoId}/clock`, { body }),
  mailbox: (demoId: string) => request<{ items: MailboxMessage[]; note: string }>(`/demo/sessions/${demoId}/mailbox`),
  scan: (demoId: string) => request<ScanResult>(`/demo/sessions/${demoId}/scan`, { method: 'POST' }),
  injectFault: (demoId: string, failures = 2) => request<{ recipient_masked: string; failures: number }>(`/demo/sessions/${demoId}/fault`, { body: { failures } }),
  checkinFixture: (demoId: string) => request<{ checked_in: number; archives: number }>(`/demo/sessions/${demoId}/fixture-checkins`, { method: 'POST', timeout: 60000 }),
  runCases: (demoId: string, caseIds: string[]) => request<JudgeRun>('/judge/runs', { body: { demo_id: demoId, case_ids: caseIds } }),
  getRun: (runId: string) => request<JudgeRun>(`/judge/runs/${runId}`),
  runExportUrl: (runId: string, format: 'json' | 'csv' | 'html') => `${API_BASE}/judge/runs/${runId}/export?format=${format}`,
  importMaterial: (demoId: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return request<{ kind: string; rows: number; accepted: boolean; message: string }>(`/demo/sessions/${demoId}/materials`, { form });
  },
};
