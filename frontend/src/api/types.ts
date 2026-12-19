// API contract for SAIG #24 「听见黎黄陂路」. Mirrors backend/app/schemas.py.
// All timestamps are ISO-8601 strings with offset. Money is integer cents (分).

export type ErrorBody = {
  error: { code: string; message: string; requestId: string; details?: unknown };
};

export type SpaceKind = 'org' | 'demo';

export type Me = {
  token: string;
  user: { id: string; name: string; role: 'owner' | 'demo' };
  space: { id: string; kind: SpaceKind; name: string };
};

export type ReadyCheck = { status: 'ok' | 'unconfigured' | 'error' | 'sandbox' | 'local' | 'stale'; detail: string; label?: string };
export type LlmUsage = { calls: number; prompt_tokens: number; completion_tokens: number };
/** Model gateway status (no secrets): 真实可用 / 未配置 / 上游故障. */
export type Engines = { default: 'rules' | 'llm'; demo: 'rules' | 'llm'; judge_plan: 'rules' | 'llm'; auto_copy: boolean };
export type LlmStatus = ReadyCheck & {
  /** which engine each flow uses (auto = the model when configured; rules only as a labelled fallback) */
  engines?: Engines;
  provider?: string;
  model?: string | null;
  vision_model?: string | null;
  usage_24h?: LlmUsage;
  last_call?: { outcome: string; http_status: number | null; purpose: string; at: string; request_id: string; latency_ms: number } | null;
};
/** Trace of one model generation (initial call + repairs); stored on the revision / copy. */
export type LlmTrace = {
  provider: string;
  model: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  request_ids: string[];
  upstream_request_ids: string[];
  latency_ms: number;
  repairs: { round: number; errors: string[] }[];
  fallback_from?: string;
  fallback_reason?: { code: string; message: string };
};
export type LlmPing = { prompt: string; reply: string; ok: boolean; provider: string; model: string; request_id: string; upstream_request_id: string; latency_ms: number; attempts: number; usage: { prompt_tokens: number; completion_tokens: number } };
export type Ready = {
  ready: boolean;
  env: string;
  version: string;
  checks: {
    database: ReadyCheck;
    migrations: ReadyCheck;
    worker: ReadyCheck;
    mailbox: ReadyCheck; // local SMTP sink (本地收件器)
    llm: LlmStatus;
    sms: ReadyCheck; // always sandbox unless authorised
    fonts: ReadyCheck;
    storage: ReadyCheck;
  };
};

export type EventStatus = 'draft' | 'published' | 'closed' | 'ended' | 'cancelled';

export type EventInput = {
  title: string;
  subtitle?: string;
  theme: string; // free text brief, e.g. 街巷声音采集
  start_at: string;
  end_at: string;
  timezone?: string; // default Asia/Shanghai
  checkin_time?: string; // "13:40"
  location: string;
  meet_point?: string;
  fee_cents: number;
  capacity: number;
  budget_cents: number;
  equipment: Record<string, number>; // {"录音笔": 6}
  owners: string[]; // ["林青", "陈禾"]
  registration_deadline?: string | null;
  retention_days?: number;
  archive_categories?: string[];
};

export type EventT = EventInput & {
  id: string;
  slug: string;
  status: EventStatus;
  timezone: string;
  subtitle: string;
  meet_point: string;
  checkin_time: string;
  registration_deadline: string;
  retention_days: number;
  reminders_enabled: boolean;
  archive_categories: string[]; // check-in archive kinds for this event (from its material or set by the organiser)
  schedule_version: number; // bumps when time/place changes are published
  published_version: number | null;
  needs_republish: boolean; // draft differs from what the public sees
  pending_changes: string[]; // field names changed since publish
  seats_taken: number;
  remaining: number;
  register_url: string; // absolute public URL (QR target)
  reminder_due_at: string; // day before 14:00 Asia/Shanghai
  created_at: string;
  updated_at: string;
};

export type TimelineItem = { time: string; title: string; owner: string; detail: string };
export type PrepItem = { id: string; title: string; owner: string; due: string; done: boolean };
export type EquipmentItem = { name: string; qty: number; unit: string; owner: string; note: string };
export type BudgetItem = { name: string; qty: number; unit_cents: number; subtotal_cents: number; note: string };
export type RoleItem = { role: string; owner: string; duty: string };
export type PlanCheck = { rule: string; ok: boolean; detail: string };

export type Plan = {
  summary: string;
  objectives: string[];
  groups: { count: number; size: number; note: string };
  roles: RoleItem[];
  timeline: TimelineItem[];
  prep: PrepItem[];
  equipment: EquipmentItem[];
  budget: { limit_cents: number; total_cents: number; items: BudgetItem[] };
  rain_plan: string[];
  safety_plan: string[];
  checks: PlanCheck[]; // filled by server-side validator
};

export type RevisionSource = 'rules' | 'llm' | 'manual';
export type Revision = {
  id: string;
  no: number;
  source: RevisionSource;
  engine_label: string; // e.g. "规则引擎（离线）" / "大模型 · <model>" / "人工编辑"
  model: string | null;
  note: string;
  created_at: string;
  plan: Plan;
  validation: { ok: boolean; errors: string[]; warnings: string[] };
  /** model call trace for 模型生成 / 降级 revisions (requestIds, tokens, repairs) */
  llm?: LlmTrace | null;
};
export type RevisionMeta = Omit<Revision, 'plan' | 'validation' | 'llm'> & { ok: boolean };

export type PlanResponse = {
  revision: Revision | null;
  revisions: RevisionMeta[];
  /** default: which engine the dialog preselects (ENGINE_DEFAULT; auto = the model when configured) */
  engines: { rules: ReadyCheck; llm: LlmStatus; default?: 'rules' | 'llm' };
};

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
export type Job = {
  id: string;
  kind: string;
  status: JobStatus;
  progress: number;
  result: any;
  error: { code: string; message: string } | null;
  created_at: string;
  finished_at: string | null;
};

export type MaterialKind = 'poster_png' | 'poster_pdf' | 'qr_png' | 'report_pdf' | 'plan_pdf';
export type Material = {
  id: string;
  kind: MaterialKind;
  filename: string;
  mime: string;
  size: number;
  sha256: string;
  schedule_version: number;
  stale: boolean; // generated for an older schedule_version / unpublished data
  created_at: string;
  download_url: string; // relative to API base, needs bearer token
  /** poster: who wrote the banner line / chose the art (model or rules template) */
  meta?: { poster_copy?: { source: 'llm' | 'rules'; label: string; art: string } } & Record<string, unknown>;
};
export type MaterialsResponse = {
  items: Material[];
  copy: { wechat: string; moments: string; source: string; engine?: 'rules' | 'llm' | 'manual'; edited: boolean; llm?: LlmTrace | null };
  /** latest model copy job (queued automatically on publish when the model is the engine) */
  copy_job?: { id: string; status: string; error: { code: string; message: string } | null; created_at: string; auto?: string | null } | null;
  /** latest poster/QR (re)generation job — a failure here is shown instead of an endless "regenerating" */
  last_job?: { id: string; status: string; error: { code: string; message: string } | null; created_at: string } | null;
  stale: boolean;
  register_url: string;
};

export type PublicEvent = {
  slug: string;
  title: string;
  subtitle: string;
  start_at: string;
  end_at: string;
  timezone: string;
  checkin_time: string;
  location: string;
  meet_point: string;
  fee_cents: number;
  capacity: number;
  remaining: number;
  status: EventStatus;
  registration_open: boolean;
  closed_reason: string | null; // 'full' | 'deadline' | 'not_published' | 'ended' | 'cancelled'
  registration_deadline: string;
  consent_text: string;
  consent_version: string;
  reminder_text: string;
  schedule_version: number;
  poster_url: string | null; // public PNG
};

export type RegistrationInput = { alias: string; contact: string; consent: boolean; remind: boolean };
export type RegistrationReceipt = {
  receipt_code: string;
  status: 'active' | 'cancelled';
  alias: string;
  contact_masked: string;
  created_at: string;
  remaining: number;
  cancel_token: string; // only returned once, at creation
  confirmation: { status: string; channel: string; sandbox: boolean };
  event: Pick<PublicEvent, 'title' | 'start_at' | 'end_at' | 'location' | 'checkin_time'>;
};

export type OutboxStatus =
  | 'queued' | 'sending' | 'retry' | 'accepted' | 'delivered' | 'failed' | 'dead' | 'superseded' | 'cancelled' | 'skipped';
export type NotificationKind = 'confirmation' | 'reminder';

export type RegistrationAdmin = {
  id: string;
  alias: string;
  contact_masked: string;
  contact_type: 'phone' | 'email';
  status: 'active' | 'cancelled';
  remind_opt_in: boolean;
  created_at: string;
  checked_in_at: string | null;
  receipt_code: string;
  confirmation_status: OutboxStatus | null;
  reminder_status: OutboxStatus | null;
};
export type Page<T> = { items: T[]; total: number; page: number; page_size: number };

export type Outbox = {
  id: string;
  kind: NotificationKind;
  schedule_version: number;
  registration_id: string;
  registration_alias: string;
  recipient_masked: string;
  channel: 'email' | 'sms';
  provider: string; // 'local-smtp-sink' | 'sms-sandbox' | 'smtp'
  sandbox: boolean; // true = local sink / sandbox, NOT a real phone/inbox
  status: OutboxStatus;
  due_at: string;
  attempts: number;
  next_attempt_at: string | null;
  last_error: string | null;
  message_id: string;
  provider_message_id: string | null;
  accepted_at: string | null;
  delivered_at: string | null;
  created_at: string;
  body_preview: string;
};
export type KindStats = {
  total: number; queued: number; retry: number; accepted: number; delivered: number; failed: number;
  dead: number; superseded: number; cancelled: number; skipped: number; unique_targets: number;
};
export type NotificationsResponse = {
  items: Outbox[];
  total: number;
  stats: { confirmation: KindStats; reminder: KindStats };
  reminder_due_at: string;
  reminders_enabled: boolean;
  reminder_preview: string;
  now: string; // clock of this space
};

export type Checkin = { registration_id: string; alias: string; checked_in_at: string; method: string; created: boolean };
export type Archive = { id: string; category: string; filename: string; size: number; sha256: string; duration_ms: number | null; created_at: string };

export type Suggestion = { text: string; basis: string };
export type NextAction = { text: string; owner: string; done: boolean };
export type Report = {
  event: Pick<EventT, 'id' | 'slug' | 'title' | 'subtitle' | 'start_at' | 'end_at' | 'location' | 'capacity' | 'status'>;
  stats: {
    capacity: number;
    registered: number;
    remaining: number;
    arrived: number;
    absent: number;
    cancelled: number;
    attendance_rate: number | null; // null when registered == 0
    reminders: {
      confirmation: { targets: number; delivered: number; accepted: number; failed: number };
      reminder: { targets: number; delivered: number; accepted: number; failed: number };
    };
    sounds: { total: number; by_category: { category: string; count: number }[] };
  };
  review_text: string;
  review_edited: boolean;
  next_actions: NextAction[];
  suggestions: Suggestion[];
  /** who wrote the review/suggestions: the model (numbers checked server-side) or the rules template */
  summary_source: { engine: 'llm' | 'rules'; label: string; llm: LlmTrace | null; stale_ai?: boolean; ai_error?: string | null };
  generated_at: string;
  pdf: Material | null;
};

export type Clock = { now: string; mode: 'system' | 'frozen'; timezone: string };

export type DemoSession = {
  demo_id: string;
  token: string; // organizer token scoped to this demo space only
  space_id: string;
  event_id: string;
  slug: string;
  register_url: string;
  clock: Clock;
  created_at: string;
  expires_at: string;
};
export type DemoState = DemoSession & {
  event: EventT;
  counts: { registrations: number; checkins: number; outbox: number; mailbox: number };
};
export type MailboxMessage = {
  id: string;
  message_id: string;
  channel: 'email' | 'sms';
  to_masked: string;
  subject: string;
  body: string;
  received_at: string;
  provider: 'local-smtp-sink' | 'sms-sandbox';
  note: string; // "本地收件器，非外部提供商回执"
};
export type ScanResult = { decoded: string | null; matches_register_url: boolean; expected_url: string; poster_sha256: string };

export type JudgeCase = { id: string; tag: string; input: string; expected: string; automatable: boolean; manual_note: string };
export type CaseStep = { at: string; method: string; path: string; status: number; ms: number; response: unknown };
export type CaseCheck = { name: string; actual: unknown; expected: unknown; pass: boolean };
export type CaseVerdict = 'pass' | 'fail' | 'blocked' | 'manual' | 'untested';
export type CaseResult = {
  case_id: string;
  started_at: string;
  duration_ms: number;
  status: 'succeeded' | 'failed' | 'error';
  input: unknown;
  raw: unknown; // observations, gathered before any scoring
  steps: CaseStep[];
  checks: CaseCheck[];
  verdict: CaseVerdict;
  basis: string;
  artifacts: { name: string; url: string; sha256: string }[];
  error: string | null;
  evidence: 'real' | 'local-sink' | 'sandbox';
};
export type JudgeRun = {
  id: string;
  demo_id: string;
  status: JobStatus;
  created_at: string;
  finished_at: string | null;
  env: string;
  version: string;
  results: CaseResult[];
};
