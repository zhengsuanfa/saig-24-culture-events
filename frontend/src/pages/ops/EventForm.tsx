import { useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ApiError } from '../../api/client';
import type { EventInput, EventT } from '../../api/types';
import { Icon } from '../../components/Icon';
import { Button, ErrorBanner } from '../../components/ui';
import { fromInputValue, toInputValue, TZ } from '../../lib/format';
import { fieldErrors, toApiError } from '../../lib/hooks';

type Form = {
  title: string;
  subtitle: string;
  theme: string;
  start: string;
  end: string;
  checkin_time: string;
  location: string;
  meet_point: string;
  fee: string;
  capacity: string;
  budget: string;
  equipment: { name: string; qty: string }[];
  owners: string;
  deadline: string;
  retention_days: string;
};

const SERVER_KEY: Record<string, keyof Form> = {
  title: 'title',
  subtitle: 'subtitle',
  theme: 'theme',
  start_at: 'start',
  end_at: 'end',
  checkin_time: 'checkin_time',
  location: 'location',
  meet_point: 'meet_point',
  fee_cents: 'fee',
  capacity: 'capacity',
  budget_cents: 'budget',
  equipment: 'equipment',
  owners: 'owners',
  registration_deadline: 'deadline',
  retention_days: 'retention_days',
};

function fromEvent(e?: EventT): Form {
  if (!e) {
    return {
      title: '',
      subtitle: '',
      theme: '',
      start: '',
      end: '',
      checkin_time: '',
      location: '',
      meet_point: '',
      fee: '0',
      capacity: '',
      budget: '',
      equipment: [{ name: '', qty: '' }],
      owners: '',
      deadline: '',
      retention_days: '',
    };
  }
  const tz = e.timezone || TZ;
  return {
    title: e.title,
    subtitle: e.subtitle || '',
    theme: e.theme || '',
    start: toInputValue(e.start_at, tz),
    end: toInputValue(e.end_at, tz),
    checkin_time: e.checkin_time || '',
    location: e.location,
    meet_point: e.meet_point || '',
    fee: String((e.fee_cents || 0) / 100),
    capacity: String(e.capacity),
    budget: String((e.budget_cents || 0) / 100),
    equipment: Object.entries(e.equipment || {}).map(([name, qty]) => ({ name, qty: String(qty) })),
    owners: (e.owners || []).join('，'),
    deadline: e.registration_deadline ? toInputValue(e.registration_deadline, tz) : '',
    retention_days: e.retention_days ? String(e.retention_days) : '',
  };
}

function toInput(f: Form, tz: string): EventInput {
  const equipment: Record<string, number> = {};
  for (const r of f.equipment) if (r.name.trim()) equipment[r.name.trim()] = Number(r.qty);
  return {
    title: f.title.trim(),
    subtitle: f.subtitle.trim(),
    theme: f.theme.trim(),
    start_at: fromInputValue(f.start, tz),
    end_at: fromInputValue(f.end, tz),
    timezone: tz,
    checkin_time: f.checkin_time || undefined,
    location: f.location.trim(),
    meet_point: f.meet_point.trim(),
    fee_cents: Math.round(Number(f.fee || 0) * 100),
    capacity: Number(f.capacity),
    budget_cents: Math.round(Number(f.budget || 0) * 100),
    equipment,
    owners: f.owners
      .split(/[,，、\s]+/)
      .map((s) => s.trim())
      .filter(Boolean),
    registration_deadline: f.deadline ? fromInputValue(f.deadline, tz) : null,
    retention_days: f.retention_days ? Number(f.retention_days) : undefined,
  };
}

function validate(f: Form): Partial<Record<keyof Form, string>> {
  const e: Partial<Record<keyof Form, string>> = {};
  if (!f.title.trim()) e.title = '请填写活动名称';
  else if (f.title.trim().length > 80) e.title = '活动名称不超过 80 字';
  if (!f.theme.trim()) e.theme = '请用一两句话描述主题';
  if (!f.start) e.start = '请选择开始时间';
  if (!f.end) e.end = '请选择结束时间';
  if (f.start && f.end && f.end <= f.start) e.end = '结束时间必须晚于开始时间';
  if (f.checkin_time && !/^\d{2}:\d{2}$/.test(f.checkin_time)) e.checkin_time = '格式为 HH:MM';
  if (!f.location.trim()) e.location = '请填写地点';
  const cap = Number(f.capacity);
  if (!f.capacity || !Number.isInteger(cap) || cap < 1) e.capacity = '人数需为不小于 1 的整数';
  const fee = Number(f.fee || 0);
  if (Number.isNaN(fee) || fee < 0) e.fee = '费用不能为负数';
  const budget = Number(f.budget || 0);
  if (f.budget === '' || Number.isNaN(budget) || budget < 0) e.budget = '预算需为不小于 0 的数字';
  for (const r of f.equipment) {
    if (!r.name.trim() && !r.qty) continue;
    const q = Number(r.qty);
    if (!r.name.trim()) e.equipment = '设备名称不能为空';
    else if (!Number.isInteger(q) || q < 1) e.equipment = `「${r.name}」数量需为正整数`;
  }
  if (!f.owners.trim()) e.owners = '至少填写一位负责人';
  if (f.retention_days) {
    const r = Number(f.retention_days);
    if (!Number.isInteger(r) || r < 1) e.retention_days = '保留天数需为正整数';
  }
  return e;
}

/** Shared create/edit form for an event. In edit mode only changed fields are sent. */
export function EventForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial?: EventT;
  submitLabel: string;
  onSubmit: (input: Partial<EventInput>) => Promise<void>;
  onCancel?: () => void;
}) {
  const [f, setF] = useState<Form>(() => fromEvent(initial));
  const [errs, setErrs] = useState<Partial<Record<keyof Form | '_', string>>>({});
  const [apiErr, setApiErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const tz = initial?.timezone || TZ;

  const set = <K extends keyof Form>(k: K, v: Form[K]) => {
    setF((p) => ({ ...p, [k]: v }));
    setErrs((p) => ({ ...p, [k]: undefined }));
  };

  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    const v = validate(f);
    setErrs(v);
    setApiErr(null);
    if (Object.keys(v).length) {
      const first = Object.keys(v)[0];
      document.getElementById(`ef-${first}`)?.focus();
      return;
    }
    let input: Partial<EventInput> = toInput(f, tz);
    if (initial) {
      const base = toInput(fromEvent(initial), tz);
      const diff: Partial<EventInput> = {};
      for (const k of Object.keys(input) as (keyof EventInput)[]) {
        if (JSON.stringify(input[k]) !== JSON.stringify(base[k])) (diff as Record<string, unknown>)[k] = input[k];
      }
      input = diff;
      if (!Object.keys(input).length) {
        setErrs({ _: '没有修改任何字段' });
        return;
      }
    }
    setBusy(true);
    try {
      await onSubmit(input);
    } catch (e) {
      const ae = toApiError(e);
      const fe = fieldErrors(ae.details);
      const mapped: Partial<Record<keyof Form | '_', string>> = {};
      for (const [k, msg] of Object.entries(fe)) mapped[SERVER_KEY[k] || '_'] = msg;
      setErrs(mapped);
      setApiErr(ae);
    } finally {
      setBusy(false);
    }
  };

  const field = (k: keyof Form, label: string, el: ReactNode, opts: { req?: boolean; hint?: string; span?: boolean } = {}) => (
    <div className={`field ${opts.span ? 'span-2' : ''}`}>
      <label className="field__label" htmlFor={`ef-${k}`}>
        {label}
        {opts.req ? <span className="req">*</span> : null}
      </label>
      {el}
      {opts.hint && !errs[k] ? <span className="field__hint">{opts.hint}</span> : null}
      {errs[k] ? (
        <span className="field__error" id={`ef-${k}-err`} role="alert">
          {errs[k]}
        </span>
      ) : null}
    </div>
  );
  const inputProps = (k: keyof Form) => ({
    id: `ef-${k}`,
    'aria-invalid': errs[k] ? true : undefined,
    'aria-describedby': errs[k] ? `ef-${k}-err` : undefined,
  });

  return (
    <form onSubmit={submit} noValidate className="stack" data-testid="event-form">
      <div className="form-grid">
        {field('title', '活动名称', <input className="input" {...inputProps('title')} value={f.title} onChange={(e) => set('title', e.target.value)} placeholder="主标题｜副标题" />, { req: true, span: true, hint: '用「｜」分隔主副标题，主标题会作为海报大字' })}
        {field('subtitle', '副标题', <input className="input" {...inputProps('subtitle')} value={f.subtitle} onChange={(e) => set('subtitle', e.target.value)} />)}
        {field('owners', '负责人', <input className="input" {...inputProps('owners')} value={f.owners} onChange={(e) => set('owners', e.target.value)} placeholder="用逗号分隔，第一位为总负责人" />, { req: true })}
        {field('theme', '主题简述', <textarea className="textarea" rows={3} {...inputProps('theme')} value={f.theme} onChange={(e) => set('theme', e.target.value)} placeholder="江岸本地文化主题、形式与目标人群" />, { req: true, span: true })}
        {field('start', '开始时间（北京时间）', <input className="input" type="datetime-local" {...inputProps('start')} value={f.start} onChange={(e) => set('start', e.target.value)} />, { req: true })}
        {field('end', '结束时间（北京时间）', <input className="input" type="datetime-local" {...inputProps('end')} value={f.end} onChange={(e) => set('end', e.target.value)} />, { req: true })}
        {field('checkin_time', '签到时间', <input className="input" type="time" {...inputProps('checkin_time')} value={f.checkin_time} onChange={(e) => set('checkin_time', e.target.value)} />, { hint: '留空则由系统按开始时间推算' })}
        {field('deadline', '报名截止', <input className="input" type="datetime-local" {...inputProps('deadline')} value={f.deadline} onChange={(e) => set('deadline', e.target.value)} />, { hint: '留空则默认为活动开始时' })}
        {field('location', '地点', <input className="input" {...inputProps('location')} value={f.location} onChange={(e) => set('location', e.target.value)} />, { req: true })}
        {field('meet_point', '集合点', <input className="input" {...inputProps('meet_point')} value={f.meet_point} onChange={(e) => set('meet_point', e.target.value)} />)}
      </div>
      <div className="form-grid form-grid--3">
        {field('capacity', '人数上限', <input className="input" type="number" min={1} step={1} inputMode="numeric" {...inputProps('capacity')} value={f.capacity} onChange={(e) => set('capacity', e.target.value)} />, { req: true })}
        {field('fee', '费用（元）', <input className="input" type="number" min={0} step="0.01" inputMode="decimal" {...inputProps('fee')} value={f.fee} onChange={(e) => set('fee', e.target.value)} />, { req: true, hint: '0 表示免费' })}
        {field('budget', '预算上限（元）', <input className="input" type="number" min={0} step="0.01" inputMode="decimal" {...inputProps('budget')} value={f.budget} onChange={(e) => set('budget', e.target.value)} />, { req: true })}
        {field('retention_days', '报名信息保留（天）', <input className="input" type="number" min={1} step={1} inputMode="numeric" {...inputProps('retention_days')} value={f.retention_days} onChange={(e) => set('retention_days', e.target.value)} />, { hint: '活动结束后按期清理；留空用系统默认' })}
      </div>
      <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="field__label" style={{ marginBottom: 6 }}>
          设备清单
        </legend>
        <div className="edit-rows">
          {f.equipment.map((r, i) => (
            <div className="eq-row" key={i}>
              <input
                className="input"
                aria-label={`设备 ${i + 1} 名称`}
                id={i === 0 ? 'ef-equipment' : undefined}
                value={r.name}
                placeholder="设备名称"
                onChange={(e) => set('equipment', f.equipment.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
              />
              <input
                className="input"
                type="number"
                min={1}
                step={1}
                aria-label={`设备 ${i + 1} 数量`}
                value={r.qty}
                placeholder="数量"
                onChange={(e) => set('equipment', f.equipment.map((x, j) => (j === i ? { ...x, qty: e.target.value } : x)))}
              />
              <button type="button" className="icon-btn" aria-label={`删除设备 ${i + 1}`} onClick={() => set('equipment', f.equipment.filter((_, j) => j !== i))}>
                <Icon name="trash" size={18} />
              </button>
            </div>
          ))}
          <div>
            <Button size="sm" variant="soft" icon="plus" onClick={() => set('equipment', [...f.equipment, { name: '', qty: '' }])}>
              添加设备
            </Button>
          </div>
        </div>
        {errs.equipment ? (
          <span className="field__error" role="alert">
            {errs.equipment}
          </span>
        ) : null}
      </fieldset>
      {errs._ ? (
        <div className="banner banner--warn" role="alert">
          {errs._}
        </div>
      ) : null}
      {apiErr && !Object.keys(errs).some((k) => k !== '_' && errs[k as keyof Form]) ? <ErrorBanner error={apiErr} /> : null}
      {apiErr && Object.keys(errs).some((k) => k !== '_' && errs[k as keyof Form]) ? (
        <div className="banner banner--error" role="alert">
          <div className="banner__body">
            服务端校验未通过，请按标红字段修改。
            {apiErr.requestId ? <div className="rid">requestId: {apiErr.requestId}</div> : null}
          </div>
        </div>
      ) : null}
      <div className="row" style={{ justifyContent: 'flex-end' }}>
        {onCancel ? (
          <Button onClick={onCancel} disabled={busy}>
            取消
          </Button>
        ) : null}
        <Button type="submit" variant="primary" busy={busy} data-testid="event-form-submit">
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
