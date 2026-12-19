import { useEffect, useRef, useState } from 'react';
import { api, ApiError, waitJob } from '../../api/client';
import type { BudgetItem, EquipmentItem, Job, Plan, PlanResponse, PrepItem, Revision, RevisionMeta, RoleItem, TimelineItem } from '../../api/types';
import { Icon } from '../../components/Icon';
import { LlmPingButton, LlmStatusTag } from '../../components/Llm';
import { Button, ErrorBanner, Modal, Progress, Tag } from '../../components/ui';
import { fmtDateTime, fmtYuan } from '../../lib/format';
import { fieldErrors, toApiError } from '../../lib/hooks';
import { JOB_LABEL, jobPct } from '../../lib/jobs';

/* ---------------- Generate dialog ---------------- */

export function GenerateDialog({ open, onClose, eventId, engines, onDone }: { open: boolean; onClose: () => void; eventId: string; engines: PlanResponse['engines'] | undefined; onDone: (job: Job) => void }) {
  const [engine, setEngine] = useState<'rules' | 'llm'>('rules');
  const [instructions, setInstructions] = useState('');
  const [fallback, setFallback] = useState(true);
  const [running, setRunning] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [note, setNote] = useState('');
  const ctl = useRef<AbortController | null>(null);
  const llm = engines?.llm;
  const llmDisabled = !llm || llm.status === 'unconfigured';
  // the model is the default whenever it is configured; the rules engine is the labelled fallback
  const preferred: 'rules' | 'llm' = !llmDisabled && engines?.default !== 'rules' ? 'llm' : 'rules';

  useEffect(() => {
    if (open) {
      setErr(null);
      setNote('');
      setJob(null);
      setEngine(preferred);
    }
  }, [open, preferred]);

  const start = async () => {
    setRunning(true);
    setErr(null);
    setNote('');
    setJob(null);
    const c = new AbortController();
    ctl.current = c;
    try {
      const j0 = await api.generatePlan(eventId, engine, instructions.trim(), engine === 'llm' && fallback);
      setJob(j0);
      const j = j0.status === 'succeeded' ? j0 : await waitJob(j0.id, setJob, c.signal, engine === 'llm' ? 150000 : 60000);
      onDone(j);
    } catch (e) {
      const ae = toApiError(e);
      if (ae.code === 'CANCELLED') setNote('已停止等待。若后台任务已开始，完成后会出现在「版本历史」中，可稍后刷新查看。');
      else setErr(ae);
    } finally {
      setRunning(false);
      ctl.current = null;
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => {
        if (running) ctl.current?.abort();
        onClose();
      }}
      title="生成策划案"
      testId="plan-generate-dialog"
      footer={
        running ? (
          <Button icon="x" onClick={() => ctl.current?.abort()} data-testid="plan-generate-cancel">
            取消等待
          </Button>
        ) : (
          <>
            <Button onClick={onClose}>关闭</Button>
            <Button variant="primary" icon="sparkle" onClick={start} data-testid="plan-generate-start" disabled={engine === 'llm' && llmDisabled}>
              {err ? '重试生成' : '开始生成'}
            </Button>
          </>
        )
      }
    >
      <div className="stack">
        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }} data-testid="plan-engine" disabled={running}>
          <legend className="field__label" style={{ marginBottom: 8 }}>
            生成引擎
          </legend>
          <label className="engine-opt">
            <input type="radio" name="engine" value="rules" checked={engine === 'rules'} onChange={() => setEngine('rules')} />
            <span>
              <b>规则引擎（离线 · 降级备用）</b>
              <span className="tag tag--teal" style={{ marginLeft: 8 }}>
                {engines?.rules.status === 'ok' ? '可用' : engines?.rules.status || '可用'}
              </span>
              <div className="field__hint">大模型不可用时使用：按人数、设备、时长与预算推算分组、节点、物资和预案，预算按配置的估算单价；版本上标注「规则引擎」。</div>
            </span>
          </label>
          <label className={`engine-opt ${llmDisabled ? 'engine-opt--disabled' : ''}`}>
            <input type="radio" name="engine" value="llm" checked={engine === 'llm'} disabled={llmDisabled} onChange={() => setEngine('llm')} />
            <span>
              <b>大模型{llm?.model ? ` · ${llm.model}` : ''}</b>
              <span style={{ marginLeft: 8 }}>
                <LlmStatusTag st={llm} />
              </span>
              <div className="field__hint">
                {llmDisabled
                  ? '未配置：需在服务端 .env 设置 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL'
                  : `${llm?.detail || ''}。服务端按 JSON 结构与活动设置（日期、时间、地点、费用、名额、预算）校验，不通过会把问题发回模型修复（有上限），仍不通过则明确报错；每次约 3–8k tokens，会产生调用费用。报名人信息不会发送给模型。`}
              </div>
            </span>
          </label>
        </fieldset>
        {engine === 'llm' && !llmDisabled ? (
          <div className="stack" style={{ gap: 8 }}>
            <label className="checkbox" data-testid="plan-fallback">
              <input type="checkbox" checked={fallback} disabled={running} onChange={(e) => setFallback(e.target.checked)} />
              <span>模型失败时改用规则引擎（版本上会标注「模型失败后降级」，不会冒充模型结果）</span>
            </label>
            <LlmPingButton disabled={running} />
          </div>
        ) : null}
        <label className="field">
          <span className="field__label">补充要求（可选）</span>
          <textarea className="textarea" rows={3} value={instructions} disabled={running} onChange={(e) => setInstructions(e.target.value)} placeholder="例如：增加室内备选场地；结尾留出集体回听时间" />
        </label>
        <div aria-live="polite">
          {running || job ? (
            <div className="stack" style={{ gap: 6 }}>
              <div className="row row--between" style={{ fontSize: 14 }}>
                <span>{running ? <span className="spinner" style={{ marginRight: 8 }} aria-hidden="true" /> : null}任务 {job?.id ? <span className="mono">{job.id}</span> : '提交中…'}</span>
                <span>{job ? `${JOB_LABEL[job.status] || job.status} · ${Math.round(jobPct(job))}%` : ''}</span>
              </div>
              <Progress value={job ? jobPct(job) : 0} max={100} label="生成进度" />
            </div>
          ) : null}
          {note ? <div className="banner banner--warn mt-8">{note}</div> : null}
          {err ? (
            <div className="mt-8">
              <ErrorBanner error={err} title={err.code === 'TIMEOUT' ? '生成超时' : '生成失败'} />
            </div>
          ) : null}
        </div>
      </div>
    </Modal>
  );
}

/* ---------------- Full plan tabs ---------------- */
export type TabKey = 'summary' | 'roles' | 'equipment' | 'budget' | 'contingency' | 'history';
const TABS: { key: TabKey; label: string }[] = [
  { key: 'summary', label: '概要与分组' },
  { key: 'roles', label: '分工' },
  { key: 'equipment', label: '设备清单' },
  { key: 'budget', label: '预算' },
  { key: 'contingency', label: '雨天与安全预案' },
  { key: 'history', label: '版本历史' },
];

export function FullPlan({
  revision,
  revisions,
  theme,
  tab,
  onTab,
  onRestore,
}: {
  revision: Revision;
  revisions: RevisionMeta[];
  theme: string;
  tab: TabKey;
  onTab: (t: TabKey) => void;
  onRestore: (no: number) => Promise<void>;
}) {
  const plan = revision.plan;
  const [restoring, setRestoring] = useState<number | null>(null);
  return (
    <div>
      <div className="tabs" role="tablist" aria-label="完整方案">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            id={`tab-${t.key}`}
            aria-selected={tab === t.key}
            aria-controls={`panel-${t.key}`}
            tabIndex={tab === t.key ? 0 : -1}
            onClick={() => onTab(t.key)}
            onKeyDown={(e) => {
              const i = TABS.findIndex((x) => x.key === tab);
              if (e.key === 'ArrowRight') onTab(TABS[(i + 1) % TABS.length].key);
              if (e.key === 'ArrowLeft') onTab(TABS[(i - 1 + TABS.length) % TABS.length].key);
            }}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="plan-section" role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === 'summary' ? (
          <div className="stack">
            <p>{plan.summary || <span className="muted">（无概要）</span>}</p>
            <dl className="kv">
              <dt>主题简述</dt>
              <dd>{theme || '—'}</dd>
              <dt>分组</dt>
              <dd>
                {plan.groups.count} 组 × 每组 {plan.groups.size} 人{plan.groups.note ? `（${plan.groups.note}）` : ''}
              </dd>
            </dl>
            {plan.objectives.length ? (
              <div>
                <div className="section-title" style={{ fontSize: 16 }}>
                  活动目标
                </div>
                <ul className="plan-list mt-8">
                  {plan.objectives.map((o, i) => (
                    <li key={i}>{o}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            <div>
              <div className="section-title" style={{ fontSize: 16 }}>
                执行节点明细
              </div>
              <div className="table-wrap mt-8">
                <table className="table table--compact">
                  <thead>
                    <tr>
                      <th>时间</th>
                      <th>事项</th>
                      <th>负责人</th>
                      <th>说明</th>
                    </tr>
                  </thead>
                  <tbody>
                    {plan.timeline.map((t, i) => (
                      <tr key={i}>
                        <td className="nowrap">{t.time}</td>
                        <td>{t.title}</td>
                        <td className="nowrap">{t.owner}</td>
                        <td>{t.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : null}
        {tab === 'roles' ? (
          plan.roles.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>角色</th>
                    <th>负责人</th>
                    <th>职责</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.roles.map((r, i) => (
                    <tr key={i}>
                      <td className="nowrap">{r.role}</td>
                      <td className="nowrap">{r.owner}</td>
                      <td>{r.duty}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted">暂无分工</p>
          )
        ) : null}
        {tab === 'equipment' ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>设备</th>
                  <th>数量</th>
                  <th>负责人</th>
                  <th>备注</th>
                </tr>
              </thead>
              <tbody>
                {plan.equipment.map((r, i) => (
                  <tr key={i}>
                    <td>{r.name}</td>
                    <td className="nowrap">
                      {r.qty} {r.unit}
                    </td>
                    <td className="nowrap">{r.owner}</td>
                    <td>{r.note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {tab === 'budget' ? (
          <div className="stack">
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>项目</th>
                    <th>数量</th>
                    <th>单价</th>
                    <th>小计</th>
                    <th>备注</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.budget.items.map((b, i) => (
                    <tr key={i}>
                      <td>{b.name}</td>
                      <td>{b.qty}</td>
                      <td className="nowrap">{fmtYuan(b.unit_cents)}</td>
                      <td className="nowrap">{fmtYuan(b.subtotal_cents)}</td>
                      <td>{b.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="row row--between" style={{ fontSize: 16 }}>
              <span>
                合计 <b>{fmtYuan(plan.budget.total_cents)}</b> / 上限 {fmtYuan(plan.budget.limit_cents)}
              </span>
              {plan.budget.total_cents > plan.budget.limit_cents ? <Tag tone="red">超出预算</Tag> : <Tag tone="teal">在预算内</Tag>}
            </div>
            <Progress value={plan.budget.total_cents} max={Math.max(plan.budget.limit_cents, 1)} label="预算使用" />
          </div>
        ) : null}
        {tab === 'contingency' ? (
          <div className="form-grid">
            <div>
              <div className="section-title" style={{ fontSize: 17 }}>
                <Icon name="umbrella" size={20} /> 雨天预案
              </div>
              <ul className="plan-list mt-8">
                {plan.rain_plan.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="section-title" style={{ fontSize: 17 }}>
                <Icon name="shield" size={20} /> 安全预案
              </div>
              <ul className="plan-list mt-8">
                {plan.safety_plan.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            </div>
          </div>
        ) : null}
        {tab === 'history' ? (
          <ul className="check-list" data-testid="plan-history">
            {revisions.map((r) => (
              <li key={r.id} style={{ alignItems: 'center' }}>
                <Icon name="history" size={20} />
                <div className="grow">
                  <b>第 {r.no} 版</b> · {r.engine_label} {r.ok ? <Tag tone="teal">校验通过</Tag> : <Tag tone="red">校验未通过</Tag>}
                  {r.no === revision.no ? (
                    <Tag tone="blue">当前</Tag>
                  ) : null}
                  <div className="muted" style={{ fontSize: 13 }}>
                    {fmtDateTime(r.created_at)}
                    {r.note ? ` · ${r.note}` : ''}
                  </div>
                </div>
                {r.no !== revision.no ? (
                  <Button
                    size="sm"
                    icon="undo"
                    busy={restoring === r.no}
                    onClick={async () => {
                      setRestoring(r.no);
                      try {
                        await onRestore(r.no);
                      } finally {
                        setRestoring(null);
                      }
                    }}
                  >
                    恢复为新版本
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}



/** Server-side validation results (always visible; the UI never judges the plan itself). */
export function PlanChecks({ revision }: { revision: Revision }) {
  const plan = revision.plan;
  const passed = plan.checks.filter((c) => c.ok).length;
  return (
    <section className="plan-checks" aria-labelledby="plan-checks-title">
      <div className="row row--between" style={{ marginBottom: 10 }}>
        <h3 className="section-title" id="plan-checks-title" style={{ fontSize: 17 }}>
          <Icon name="shield" size={20} /> 可执行性校验
        </h3>
        <span className={`tag ${passed === plan.checks.length && revision.validation.ok ? 'tag--teal' : 'tag--red'}`}>
          {passed}/{plan.checks.length} 项通过
        </span>
      </div>
      <div className="stack" data-testid="plan-checks">
            {revision.validation.errors.length ? (
              <div className="banner banner--error" role="alert">
                <div className="banner__body">
                  <div className="banner__title">结构化校验未通过</div>
                  <ul className="plan-list">
                    {revision.validation.errors.map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : null}
            {revision.validation.warnings.length ? (
              <div className="banner banner--warn">
                <div className="banner__body">
                  <div className="banner__title">提醒</div>
                  <ul className="plan-list">
                    {revision.validation.warnings.map((x, i) => (
                      <li key={i}>{x}</li>
                    ))}
                  </ul>
                </div>
              </div>
            ) : null}
            <ul className="check-list check-list--grid">
              {plan.checks.map((c, i) => (
                <li key={i}>
                  <Icon name={c.ok ? 'checkCircle' : 'xCircle'} size={20} className={c.ok ? 'ok' : 'bad'} label={c.ok ? '通过' : '未通过'} />
                  <div>
                    <b>{c.rule}</b>
                    <div className="muted" style={{ fontSize: 13.5 }}>
                      {c.detail}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            {!plan.checks.length ? <p className="muted">服务端未返回校验项。</p> : null}
            <p className="field__hint">以上由服务端校验器根据活动约束（人数、设备、预算、时间）计算，前端不做判定。</p>
          </div>
    </section>
  );
}

/* ---------------- Plan editor ---------------- */
type Rows<T> = T[];
const lines = (xs: string[]) => xs.join('\n');
const unlines = (s: string) =>
  s
    .split('\n')
    .map((x) => x.trim())
    .filter(Boolean);

export function PlanEditor({ open, onClose, plan, owners, onSave }: { open: boolean; onClose: () => void; plan: Plan; owners: string[]; onSave: (p: Plan, note: string) => Promise<Revision> }) {
  const [p, setP] = useState<Plan>(plan);
  const [rain, setRain] = useState('');
  const [safety, setSafety] = useState('');
  const [objectives, setObjectives] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [fieldErr, setFieldErr] = useState<string[]>([]);

  useEffect(() => {
    if (!open) return;
    const copy: Plan = JSON.parse(JSON.stringify(plan));
    setP(copy);
    setRain(lines(copy.rain_plan));
    setSafety(lines(copy.safety_plan));
    setObjectives(lines(copy.objectives));
    setNote('');
    setErr(null);
    setFieldErr([]);
  }, [open, plan]);

  const upd = <K extends keyof Plan>(k: K, v: Plan[K]) => setP((x) => ({ ...x, [k]: v }));
  function rowsEditor<T>(key: 'timeline' | 'prep' | 'roles' | 'equipment', blank: T, cols: { k: keyof T; label: string; w: string; type?: string }[]) {
    const rows = p[key] as unknown as Rows<T>;
    const set = (next: Rows<T>) => upd(key, next as unknown as Plan[typeof key]);
    return (
      <div className="edit-rows">
        {rows.map((r, i) => (
          <div key={i} className="edit-row" style={{ gridTemplateColumns: `${cols.map((c) => c.w).join(' ')} 40px` }}>
            {cols.map((c) =>
              c.type === 'checkbox' ? (
                <label key={String(c.k)} className="checkbox" style={{ alignItems: 'center' }}>
                  <input type="checkbox" checked={!!r[c.k]} onChange={(e) => set(rows.map((x, j) => (j === i ? { ...x, [c.k]: e.target.checked } : x)))} />
                  {c.label}
                </label>
              ) : (
                <input
                  key={String(c.k)}
                  className="input input--sm"
                  type={c.type || 'text'}
                  aria-label={`${c.label} ${i + 1}`}
                  placeholder={c.label}
                  list={c.k === 'owner' ? 'owner-options' : undefined}
                  value={String(r[c.k] ?? '')}
                  onChange={(e) => set(rows.map((x, j) => (j === i ? { ...x, [c.k]: c.type === 'number' ? Number(e.target.value) : e.target.value } : x)))}
                />
              ),
            )}
            <button type="button" className="icon-btn" aria-label={`删除第 ${i + 1} 行`} onClick={() => set(rows.filter((_, j) => j !== i))}>
              <Icon name="trash" size={17} />
            </button>
          </div>
        ))}
        <div>
          <Button size="sm" variant="soft" icon="plus" onClick={() => set([...rows, { ...blank }])}>
            添加一行
          </Button>
        </div>
      </div>
    );
  }

  const save = async () => {
    setBusy(true);
    setErr(null);
    setFieldErr([]);
    const items: BudgetItem[] = p.budget.items.map((b) => ({ ...b, subtotal_cents: Math.round(b.qty * b.unit_cents) }));
    const next: Plan = {
      ...p,
      timeline: [...p.timeline].sort((a, b) => a.time.localeCompare(b.time)),
      objectives: unlines(objectives),
      rain_plan: unlines(rain),
      safety_plan: unlines(safety),
      budget: { ...p.budget, items, total_cents: items.reduce((s, b) => s + b.subtotal_cents, 0) },
    };
    try {
      await onSave(next, note.trim() || '人工编辑');
      onClose();
    } catch (e) {
      const ae = toApiError(e);
      setErr(ae);
      setFieldErr(Object.entries(fieldErrors(ae.details)).map(([k, v]) => `${k}：${v}`));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => !busy && onClose()}
      title="编辑策划案"
      wide
      testId="plan-editor"
      footer={
        <>
          <input className="input" style={{ maxWidth: 320, marginRight: 'auto' }} placeholder="修改说明（记入版本历史）" aria-label="修改说明" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button onClick={onClose} disabled={busy}>
            取消
          </Button>
          <Button variant="primary" busy={busy} onClick={save} data-testid="plan-save">
            保存为新版本
          </Button>
        </>
      }
    >
      <datalist id="owner-options">
        {owners.map((o) => (
          <option key={o} value={o} />
        ))}
      </datalist>
      <div className="stack" style={{ gap: 20 }}>
        <label className="field">
          <span className="field__label">方案概要</span>
          <textarea className="textarea" rows={3} value={p.summary} onChange={(e) => upd('summary', e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">活动目标（每行一条）</span>
          <textarea className="textarea" rows={3} value={objectives} onChange={(e) => setObjectives(e.target.value)} />
        </label>
        <div className="form-grid form-grid--3">
          <label className="field">
            <span className="field__label">分组数</span>
            <input className="input" type="number" min={1} value={p.groups.count} onChange={(e) => upd('groups', { ...p.groups, count: Number(e.target.value) })} />
          </label>
          <label className="field">
            <span className="field__label">每组人数</span>
            <input className="input" type="number" min={1} value={p.groups.size} onChange={(e) => upd('groups', { ...p.groups, size: Number(e.target.value) })} />
          </label>
          <label className="field">
            <span className="field__label">分组说明</span>
            <input className="input" value={p.groups.note} onChange={(e) => upd('groups', { ...p.groups, note: e.target.value })} />
          </label>
        </div>
        <section>
          <div className="section-title">执行节点</div>
          <div className="mt-8">
            {rowsEditor<TimelineItem>('timeline', { time: '', title: '', owner: '', detail: '' }, [
              { k: 'time', label: '时间', w: '100px', type: 'time' },
              { k: 'title', label: '事项', w: 'minmax(0,1fr)' },
              { k: 'owner', label: '负责人', w: '110px' },
              { k: 'detail', label: '说明', w: 'minmax(0,1.3fr)' },
            ])}
          </div>
        </section>
        <section>
          <div className="section-title">准备事项</div>
          <div className="mt-8">
            {rowsEditor<PrepItem>('prep', { id: '', title: '', owner: '', due: '', done: false }, [
              { k: 'title', label: '事项', w: 'minmax(0,1.4fr)' },
              { k: 'owner', label: '负责人', w: '110px' },
              { k: 'due', label: '截止', w: '150px' },
              { k: 'done', label: '已完成', w: '90px', type: 'checkbox' },
            ])}
          </div>
        </section>
        <section>
          <div className="section-title">分工</div>
          <div className="mt-8">
            {rowsEditor<RoleItem>('roles', { role: '', owner: '', duty: '' }, [
              { k: 'role', label: '角色', w: '140px' },
              { k: 'owner', label: '负责人', w: '110px' },
              { k: 'duty', label: '职责', w: 'minmax(0,1fr)' },
            ])}
          </div>
        </section>
        <section>
          <div className="section-title">设备清单</div>
          <div className="mt-8">
            {rowsEditor<EquipmentItem>('equipment', { name: '', qty: 1, unit: '', owner: '', note: '' }, [
              { k: 'name', label: '设备', w: 'minmax(0,1fr)' },
              { k: 'qty', label: '数量', w: '80px', type: 'number' },
              { k: 'unit', label: '单位', w: '70px' },
              { k: 'owner', label: '负责人', w: '100px' },
              { k: 'note', label: '备注', w: 'minmax(0,1fr)' },
            ])}
          </div>
        </section>
        <section>
          <div className="section-title">预算（上限 {fmtYuan(p.budget.limit_cents)}，保存后由服务端重新核算与校验）</div>
          <div className="edit-rows mt-8">
            {p.budget.items.map((b, i) => (
              <div key={i} className="edit-row" style={{ gridTemplateColumns: 'minmax(0,1fr) 80px 110px minmax(0,1fr) 40px' }}>
                <input className="input input--sm" aria-label={`预算项 ${i + 1}`} placeholder="项目" value={b.name} onChange={(e) => upd('budget', { ...p.budget, items: p.budget.items.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} />
                <input className="input input--sm" type="number" min={0} aria-label={`预算项 ${i + 1} 数量`} placeholder="数量" value={b.qty} onChange={(e) => upd('budget', { ...p.budget, items: p.budget.items.map((x, j) => (j === i ? { ...x, qty: Number(e.target.value) } : x)) })} />
                <input
                  className="input input--sm"
                  type="number"
                  min={0}
                  step="0.01"
                  aria-label={`预算项 ${i + 1} 单价（元）`}
                  placeholder="单价（元）"
                  value={b.unit_cents / 100}
                  onChange={(e) => upd('budget', { ...p.budget, items: p.budget.items.map((x, j) => (j === i ? { ...x, unit_cents: Math.round(Number(e.target.value) * 100) } : x)) })}
                />
                <input className="input input--sm" aria-label={`预算项 ${i + 1} 备注`} placeholder="备注" value={b.note} onChange={(e) => upd('budget', { ...p.budget, items: p.budget.items.map((x, j) => (j === i ? { ...x, note: e.target.value } : x)) })} />
                <button type="button" className="icon-btn" aria-label={`删除预算项 ${i + 1}`} onClick={() => upd('budget', { ...p.budget, items: p.budget.items.filter((_, j) => j !== i) })}>
                  <Icon name="trash" size={17} />
                </button>
              </div>
            ))}
            <div>
              <Button size="sm" variant="soft" icon="plus" onClick={() => upd('budget', { ...p.budget, items: [...p.budget.items, { name: '', qty: 1, unit_cents: 0, subtotal_cents: 0, note: '' }] })}>
                添加预算项
              </Button>
            </div>
          </div>
        </section>
        <div className="form-grid">
          <label className="field">
            <span className="field__label">雨天预案（每行一条）</span>
            <textarea className="textarea" rows={4} value={rain} onChange={(e) => setRain(e.target.value)} />
          </label>
          <label className="field">
            <span className="field__label">安全预案（每行一条）</span>
            <textarea className="textarea" rows={4} value={safety} onChange={(e) => setSafety(e.target.value)} />
          </label>
        </div>
        {err ? (
          <div>
            <ErrorBanner error={err} title="保存失败" />
            {fieldErr.length ? (
              <ul className="plan-list mt-8" style={{ color: 'var(--red)' }}>
                {fieldErr.map((x, i) => (
                  <li key={i}>{x}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </div>
    </Modal>
  );
}
