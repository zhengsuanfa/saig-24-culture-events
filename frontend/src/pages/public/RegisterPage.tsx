import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, ApiError, newIdempotencyKey, STATIC_DEMO } from '../../api/client';
import type { RegistrationReceipt } from '../../api/types';
import street from '../../assets/illustrations/mobile-street.png';
import { Icon } from '../../components/Icon';
import { Brush, LogoMark } from '../../components/Logo';
import { SpeakerRipple } from '../../components/motion/SpeakerRipple';
import { Button, ConfirmDialog, ErrorBanner, Loading, Toggle } from '../../components/ui';
import { CLOSED_REASON, fmtDateTime, fmtFee, fmtRange, OUTBOX_STATUS, shortTitle, subtitleOf } from '../../lib/format';
import { copyText, fieldErrors, toApiError, useLoad } from '../../lib/hooks';

const tokenKey = (slug: string) => `saig24.reg.${slug}`;
const PHONE = /^1\d{10}$/;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

type FieldErr = { alias?: string; contact?: string; consent?: string };

function errorText(e: ApiError): string {
  switch (e.code) {
    case 'DUPLICATE':
      return '该联系方式已报名本活动，每人限报 1 位。';
    case 'FULL':
      return '名额已满，暂时无法报名。';
    case 'CLOSED':
    case 'DEADLINE':
    case 'DEADLINE_PASSED':
      return '报名已截止。';
    case 'NOT_ACTIVE':
      return '活动当前不接受报名。';
    case 'CONSENT_REQUIRED':
      return '请先勾选同意报名信息的使用说明。';
    case 'RATE_LIMITED':
      return '提交太频繁，请稍等片刻再试。';
    case 'IDEMPOTENCY_CONFLICT':
      return '这次提交与上一次内容不一致，请再点一次报名。';
    case 'NETWORK':
    case 'TIMEOUT':
      return '网络异常，可重试，不会重复报名。';
    case 'VALIDATION':
      return e.message || '请检查填写内容。';
    default:
      return e.message || '报名失败，请稍后重试。';
  }
}

export function RegisterPage() {
  const { slug = '' } = useParams();
  const navigate = useNavigate();
  const ev = useLoad(() => api.publicEvent(slug), [slug]);
  const [alias, setAlias] = useState('');
  const [contact, setContact] = useState('');
  const [remind, setRemind] = useState(true);
  const [consent, setConsent] = useState(false);
  const [fe, setFe] = useState<FieldErr>({});
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState<RegistrationReceipt | null>(null);
  const [cancelled, setCancelled] = useState<{ remaining: number } | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [shareMsg, setShareMsg] = useState('');
  const [restoring, setRestoring] = useState(true);
  const keyRef = useRef<string | null>(null);

  // Restore a receipt kept in this browser tab (the cancel token is only returned once).
  useEffect(() => {
    const t = sessionStorage.getItem(tokenKey(slug));
    if (!t) {
      setRestoring(false);
      return;
    }
    api
      .publicReceipt(slug, t)
      .then((r) => {
        if (r.status === 'active') setReceipt({ ...r, cancel_token: t });
        else sessionStorage.removeItem(tokenKey(slug));
      })
      .catch(() => sessionStorage.removeItem(tokenKey(slug)))
      .finally(() => setRestoring(false));
  }, [slug]);

  const e = ev.data;
  const remaining = receipt ? receipt.remaining : cancelled ? cancelled.remaining : e?.remaining;
  const isPhone = PHONE.test(contact.trim());
  const remindTitle = contact.trim() ? (isPhone ? '短信提醒' : '邮件提醒') : '集合提醒';

  /** Any edit makes the next submit a new attempt (new idempotency key). */
  const touched = () => {
    keyRef.current = null;
    setErr(null);
  };

  const validate = (): FieldErr => {
    const x: FieldErr = {};
    const a = alias.trim();
    const c = contact.trim();
    if (!a) x.alias = '请输入称呼';
    else if (a.length > 20) x.alias = '称呼不超过 20 个字';
    if (!c) x.contact = '请输入手机号或邮箱';
    else if (!PHONE.test(c) && !EMAIL.test(c)) x.contact = '请输入 11 位手机号或有效邮箱';
    if (!consent) x.consent = '请勾选同意后再报名';
    return x;
  };

  const submit = async (ev2: FormEvent) => {
    if (STATIC_DEMO) { ev2.preventDefault(); return; } // static demo: never collects, stores or sends anything
    ev2.preventDefault();
    if (busy) return;
    const x = validate();
    setFe(x);
    setErr(null);
    if (Object.keys(x).length) {
      document.getElementById(x.alias ? 'rf-alias' : x.contact ? 'rf-contact' : 'rf-consent')?.focus();
      return;
    }
    // One key per submission attempt; reused when retrying after a network error/timeout.
    if (!keyRef.current) keyRef.current = newIdempotencyKey();
    setBusy(true);
    try {
      const r = await api.register(slug, { alias: alias.trim(), contact: contact.trim(), consent, remind }, keyRef.current);
      sessionStorage.setItem(tokenKey(slug), r.cancel_token);
      keyRef.current = null;
      setReceipt(r);
      setCancelled(null);
      ev.reload();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (ex) {
      const ae = toApiError(ex);
      const retryable = ae.code === 'NETWORK' || ae.code === 'TIMEOUT' || ae.status >= 500;
      if (!retryable) keyRef.current = null;
      if (ae.code === 'VALIDATION') {
        const f = fieldErrors(ae.details);
        setFe({ alias: f.alias, contact: f.contact, consent: f.consent });
      }
      if (ae.code === 'CONSENT_REQUIRED') setFe((p) => ({ ...p, consent: '请勾选同意后再报名' }));
      if (['FULL', 'CLOSED', 'DEADLINE', 'DEADLINE_PASSED', 'NOT_ACTIVE'].includes(ae.code)) ev.reload();
      setErr(ae);
    } finally {
      setBusy(false);
    }
  };

  const share = async () => {
    const url = window.location.href;
    if (navigator.share) {
      try {
        await navigator.share({ title: e?.title || '活动报名', url });
      } catch {
        /* share sheet dismissed */
      }
      return;
    }
    setShareMsg((await copyText(url)) ? '报名链接已复制' : '复制失败，请手动复制地址栏链接');
    setTimeout(() => setShareMsg(''), 3000);
  };

  const again = () => {
    setReceipt(null);
    setCancelled(null);
    setConsent(false);
    setErr(null);
    setFe({});
    keyRef.current = null;
    ev.reload();
  };

  const canGoBack = typeof window !== 'undefined' && window.history.length > 1;

  return (
    <div className="m-page">
      <div className="m-shell">
        <header className="m-top">
          {canGoBack ? (
            <button type="button" className="icon-btn" aria-label="返回" onClick={() => navigate(-1)}>
              <Icon name="chevronLeft" size={28} />
            </button>
          ) : (
            <span style={{ width: 44 }} aria-hidden="true" />
          )}
          <h1 className="m-top__title">活动报名</h1>
          <button type="button" className="icon-btn" aria-label="分享报名链接" onClick={share}>
            <Icon name="share" size={24} />
          </button>
        </header>
        <div aria-live="polite" className="sr-only">
          {shareMsg}
        </div>
        {shareMsg ? <div className="m-toast">{shareMsg}</div> : null}

        {ev.error && !e ? (
          <main id="main" className="m-body">
            {ev.error.status === 404 ? (
              <div className="m-card m-closed" data-testid="register-closed">
                <Icon name="search" size={32} />
                <h2>活动不存在或尚未发布</h2>
                <p>请确认链接是否完整，或联系主办方获取最新报名链接。</p>
              </div>
            ) : (
              <ErrorBanner error={ev.error} onRetry={ev.reload} title="活动信息加载失败" />
            )}
          </main>
        ) : !e || restoring ? (
          <Loading label="正在加载活动…" />
        ) : (
          <main id="main">
            <section className="m-hero" aria-label="活动信息">
              <div className="m-brand">
                <span className="m-line" aria-hidden="true" />
                <LogoMark size={32} />
                <span className="m-brand__name">墨以文化</span>
                <span className="m-line" aria-hidden="true" />
              </div>
              <h2 className="m-title">{shortTitle(e.title)}</h2>
              <Brush className="m-brush" width={150} />
              {subtitleOf(e.title, e.subtitle) ? (
                <div className="m-sub">
                  <span className="m-line" aria-hidden="true" />
                  <span>{subtitleOf(e.title, e.subtitle)}</span>
                  <span className="m-line" aria-hidden="true" />
                </div>
              ) : null}
              <div className="m-art-wrap">
                <img className="m-art" src={street} alt="" />
                <SpeakerRipple />
              </div>
            </section>

            <section className="m-ticket" aria-label="时间地点">
              <div className="m-ticket__row">
                <Icon name="calendar" size={26} />
                <span data-testid="register-time">{fmtRange(e.start_at, e.end_at, e.timezone)}</span>
              </div>
              <div className="m-ticket__row">
                <Icon name="pin" size={26} />
                <span>
                  {e.location}
                  {e.meet_point || e.checkin_time ? (
                    <span className="m-ticket__sub">
                      {e.checkin_time ? `${e.checkin_time} 签到` : ''}
                      {e.checkin_time && e.meet_point ? ' · ' : ''}
                      {e.meet_point ? `集合：${e.meet_point}` : ''}
                    </span>
                  ) : null}
                </span>
              </div>
              <div className="m-ticket__row">
                <Icon name="ticket" size={26} />
                <span className="grow">
                  {fmtFee(e.fee_cents)} · 限{e.capacity}人
                </span>
                <span className="m-remain" aria-live="polite">
                  剩余 <b data-testid="remaining-seats">{remaining}</b> 位
                </span>
              </div>
            </section>

            {receipt ? (
              <section className="m-card m-success" data-testid="register-success" aria-labelledby="ok-title">
                <div className="m-success__icon">
                  <Icon name="check" size={34} strokeWidth={2.4} />
                </div>
                <h2 id="ok-title">报名成功</h2>
                <p className="muted">现场出示回执码即可签到</p>
                <div className="m-code" data-testid="receipt-code">
                  {receipt.receipt_code}
                </div>
                <dl className="kv m-kv">
                  <dt>称呼</dt>
                  <dd>{receipt.alias}</dd>
                  <dt>联系方式</dt>
                  <dd>{receipt.contact_masked}</dd>
                  <dt>报名时间</dt>
                  <dd>{fmtDateTime(receipt.created_at, e.timezone)}</dd>
                  <dt>剩余名额</dt>
                  <dd data-testid="receipt-remaining">{receipt.remaining} 位</dd>
                  <dt>确认通知</dt>
                  <dd data-testid="receipt-confirmation">
                    {OUTBOX_STATUS[receipt.confirmation.status as keyof typeof OUTBOX_STATUS]?.label || receipt.confirmation.status}
                    {' · '}
                    {receipt.confirmation.channel === 'sms' ? '短信' : receipt.confirmation.channel === 'email' ? '邮件' : receipt.confirmation.channel}
                    <div className="m-note">
                      {receipt.confirmation.sandbox
                        ? '本环境的通知进入本地测试收件器 / 短信沙箱，不会真实发送到手机或邮箱。'
                        : '确认通知已交给消息提供商发送，以提供商回执为准。'}
                    </div>
                  </dd>
                </dl>
                <div className="m-event-mini">
                  <b>{receipt.event.title}</b>
                  <div>{fmtRange(receipt.event.start_at, receipt.event.end_at, e.timezone)}</div>
                  <div>
                    {receipt.event.location}
                    {receipt.event.checkin_time ? ` · ${receipt.event.checkin_time} 签到` : ''}
                  </div>
                </div>
                <Button variant="danger-outline" block onClick={() => setConfirmCancel(true)} data-testid="cancel-registration">
                  取消报名
                </Button>
              </section>
            ) : cancelled ? (
              <section className="m-card m-closed" data-testid="register-cancelled">
                <Icon name="checkCircle" size={32} />
                <h2>已取消报名</h2>
                <p>名额已释放，未发送的提醒已撤销。</p>
                <Button variant="primary" block onClick={again} data-testid="register-again">
                  重新报名
                </Button>
              </section>
            ) : !e.registration_open ? (
              <section className="m-card m-closed" data-testid="register-closed">
                <Icon name="lock" size={32} />
                <h2>{e.closed_reason === 'full' ? '名额已报满' : CLOSED_REASON[e.closed_reason || ''] || '暂不接受报名'}</h2>
                <p>
                  {e.closed_reason === 'full'
                    ? '如有人取消会释放名额，可稍后再来看看。'
                    : e.closed_reason === 'deadline'
                      ? `报名截止时间：${fmtDateTime(e.registration_deadline, e.timezone)}`
                      : '请关注主办方后续通知。'}
                </p>
              </section>
            ) : (
              <form className="m-card" onSubmit={submit} noValidate aria-labelledby="form-title" data-testid="register-form">
                <div className="m-form-head">
                  <h2 id="form-title">报名信息</h2>
                  <span className="muted">每人限报1位</span>
                </div>
                <div className={`m-field ${fe.alias ? 'm-field--err' : ''}`}>
                  <label htmlFor="rf-alias">
                    <span className="req">*</span>称呼
                  </label>
                  <input
                    id="rf-alias"
                    value={alias}
                    maxLength={40}
                    autoComplete="nickname"
                    placeholder="请输入称呼"
                    aria-invalid={fe.alias ? true : undefined}
                    aria-describedby={fe.alias ? 'rf-alias-err' : undefined}
                    onChange={(x) => {
                      setAlias(x.target.value);
                      touched();
                      setFe((p) => ({ ...p, alias: undefined }));
                    }}
                    data-testid="register-alias"
                  />
                </div>
                {fe.alias ? (
                  <div className="field__error m-err" id="rf-alias-err">
                    {fe.alias}
                  </div>
                ) : null}
                <div className={`m-field ${fe.contact ? 'm-field--err' : ''}`}>
                  <label htmlFor="rf-contact">
                    <span className="req">*</span>手机号 / 邮箱
                  </label>
                  <input
                    id="rf-contact"
                    value={contact}
                    maxLength={100}
                    autoComplete="email"
                    inputMode="email"
                    placeholder="请输入手机号或邮箱"
                    aria-invalid={fe.contact ? true : undefined}
                    aria-describedby={fe.contact ? 'rf-contact-err' : undefined}
                    onChange={(x) => {
                      setContact(x.target.value);
                      touched();
                      setFe((p) => ({ ...p, contact: undefined }));
                    }}
                    data-testid="register-contact"
                  />
                </div>
                {fe.contact ? (
                  <div className="field__error m-err" id="rf-contact-err">
                    {fe.contact}
                  </div>
                ) : null}
                <div className="m-remind">
                  <Icon name="bell" size={28} />
                  <div className="grow">
                    <div className="m-remind__title">{remindTitle}</div>
                    <div className="muted">{e.reminder_text || '活动前一天 14:00 发送集合提醒'}</div>
                  </div>
                  <Toggle
                    checked={remind}
                    onChange={(v) => {
                      setRemind(v);
                      touched();
                    }}
                    label={`${remindTitle}：${e.reminder_text || '活动前一天 14:00 发送集合提醒'}`}
                    testId="register-remind"
                  />
                </div>
                <label className={`m-consent ${fe.consent ? 'm-consent--err' : ''}`}>
                  <input
                    id="rf-consent"
                    type="checkbox"
                    checked={consent}
                    onChange={(x) => {
                      setConsent(x.target.checked);
                      touched();
                      setFe((p) => ({ ...p, consent: undefined }));
                    }}
                    aria-invalid={fe.consent ? true : undefined}
                    aria-describedby="rf-privacy"
                    data-testid="register-consent"
                  />
                  <span>{e.consent_text || '我已知悉：报名信息仅用于本次活动签到与通知。'}</span>
                </label>
                {fe.consent ? <div className="field__error m-err">{fe.consent}</div> : null}
                <div aria-live="assertive">
                  {err ? (
                    <div className="banner banner--error m-alert" role="alert" data-testid="register-error" data-code={err.code}>
                      <Icon name="alert" size={20} />
                      <div className="banner__body">
                        {errorText(err)}
                        {err.requestId ? <div className="rid">requestId: {err.requestId}</div> : null}
                      </div>
                    </div>
                  ) : null}
                </div>
                <Button type="submit" variant="primary" size="lg" block busy={busy} className="m-submit" data-testid="register-submit" disabled={STATIC_DEMO}>
                  {!busy ? <Icon name="ticket" size={26} /> : null}
                  {STATIC_DEMO ? '演示版不接收报名' : busy ? '提交中…' : err && (err.code === 'NETWORK' || err.code === 'TIMEOUT') ? '重试报名' : e.fee_cents ? `报名（${fmtFee(e.fee_cents)}）` : '免费报名'}
                </Button>
                <p className="m-privacy" id="rf-privacy">
                  <Icon name="shield" size={16} />
                  <span>
                    报名信息仅用于本次活动的签到与通知：只收集称呼与联系方式，不用于其他活动或营销，活动结束后按期删除。
                    {e.consent_version ? <span className="muted">（告知版本 {e.consent_version}）</span> : null}
                  </span>
                </p>
              </form>
            )}
          </main>
        )}
      </div>
      <ConfirmDialog
        open={confirmCancel}
        onClose={() => setConfirmCancel(false)}
        title="取消报名"
        confirmText="确认取消"
        danger
        testId="cancel-registration-confirm"
        onConfirm={async () => {
          if (!receipt) return;
          const r = await api.publicCancel(slug, receipt.cancel_token);
          sessionStorage.removeItem(tokenKey(slug));
          setReceipt(null);
          setCancelled({ remaining: r.remaining });
          ev.reload();
        }}
      >
        <p>取消后名额会释放给其他人，未发送的提醒也会撤销。之后仍可用同一联系方式重新报名（名额未满时）。</p>
      </ConfirmDialog>
    </div>
  );
}
