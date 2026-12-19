import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, ApiError, download } from '../../api/client';
import type { KindStats, NotificationsResponse, RegistrationAdmin } from '../../api/types';
import radioArt from '../../assets/illustrations/radio.png';
import { Icon } from '../../components/Icon';
import { useToast } from '../../components/Toast';
import { Avatar, Button, ConfirmDialog, Empty, ErrorBanner, Menu, Modal, OutboxChip, Pill, Skeleton, Toggle } from '../../components/ui';
import { useEventCtx } from '../../lib/context';
import { CLOSED_REASON, fmtDateTime, fmtShort, shortHash } from '../../lib/format';
import { toApiError, useDebounced, useLoad } from '../../lib/hooks';
import { OutboxDrawer } from './OutboxDrawer';

export function RegistrationsPage() {
  const { event, setEvent, reload: reloadEvent, alerts } = useEventCtx();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState('');
  const dq = useDebounced(q, 300);
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(5);
  const [cancelT, setCancelT] = useState<RegistrationAdmin | null>(null);
  const [deleteT, setDeleteT] = useState<RegistrationAdmin | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [auditOpen, setAuditOpen] = useState(false);
  const [purgeOpen, setPurgeOpen] = useState(false);
  const [togglingRem, setTogglingRem] = useState(false);
  const outbox = params.get('outbox');

  useEffect(() => {
    reloadEvent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => setPage(1), [dq, status, pageSize]);

  const regs = useLoad(() => api.listRegistrations(event.id, { q: dq, status, page, page_size: pageSize }), [event.id, dq, status, page, pageSize]);
  const notes = useLoad(() => api.notifications(event.id), [event.id]);
  const checkins = useLoad(() => api.listCheckins(event.id), [event.id]);
  const pub = useLoad(() => api.publicEvent(event.slug), [event.slug, event.status, event.remaining]);

  const refreshAll = async () => {
    regs.reload();
    notes.reload();
    checkins.reload();
    pub.reload();
    alerts.refresh();
    await reloadEvent();
  };

  const regPill = useMemo(() => {
    if (event.status === 'draft') return { label: '未发布', tone: 'gray' };
    if (event.status === 'cancelled') return { label: '已取消', tone: 'gray' };
    if (event.status === 'ended') return { label: '已结束', tone: 'orange' };
    if (pub.data) return pub.data.registration_open ? { label: '报名中', tone: 'teal' } : { label: CLOSED_REASON[pub.data.closed_reason || ''] || '报名已截止', tone: 'orange' };
    return event.status === 'closed' ? { label: '报名已截止', tone: 'orange' } : { label: '报名中', tone: 'teal' };
  }, [event.status, pub.data]);

  const n = notes.data;
  const total = regs.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / pageSize));

  const setReminders = async (v: boolean) => {
    setTogglingRem(true);
    try {
      const ev = await api.setReminders(event.id, v);
      setEvent(ev);
      notes.reload();
      toast.ok(v ? '已开启自动提醒' : '已关闭自动提醒：未发送的行前提醒不会再发出');
    } catch (e) {
      toast.err(e, '切换自动提醒');
    } finally {
      setTogglingRem(false);
    }
  };

  return (
    <div>
      <div className="page-head">
        <h1 className="page-title">报名管理</h1>
        <Pill tone={regPill.tone} testId="reg-status">
          {regPill.label}
        </Pill>
        <div className="page-head__actions">
          <a className="btn btn--outline btn--lg" href={`/events/${event.slug}/register`} target="_blank" rel="noreferrer" data-testid="preview-register">
            <Icon name="eye" size={22} /> 预览报名表
          </a>
          <Link className="btn btn--primary btn--lg" to={`/manage/${event.id}/checkin`} data-testid="go-checkin">
            <Icon name="qr" size={22} /> 现场签到
          </Link>
        </div>
      </div>

      <section className="stats-ticket" aria-label="报名概况">
        <div className="stat">
          <Icon name="calendarCheck" size={38} strokeWidth={1.5} />
          <div>
            <div className="stat__label">已报名</div>
            <div className="stat__value stat__value--underline">
              <span data-testid="stat-registered">{event.seats_taken}</span>
              <small>/ {event.capacity}</small>
            </div>
          </div>
        </div>
        <div className="stat">
          <Icon name="users" size={38} strokeWidth={1.5} />
          <div>
            <div className="stat__label">余位</div>
            <div className="stat__value" data-testid="stat-remaining">
              {event.remaining}
            </div>
          </div>
        </div>
        <div className="stat">
          <Icon name="calendarCheck" size={38} strokeWidth={1.5} />
          <div>
            <div className="stat__label">已签到</div>
            <div className="stat__value" data-testid="stat-checkedin">
              {checkins.data ? checkins.data.items.length : checkins.error ? '—' : '…'}
            </div>
          </div>
        </div>
        <div className="stat">
          <Icon name="send" size={38} strokeWidth={1.5} />
          <div>
            <div className="stat__label">行前提醒送达</div>
            <div className="stat__value">
              <span data-testid="stat-reminded">{n ? n.stats.reminder.delivered : notes.error ? '—' : '…'}</span>
              <small>人</small>
            </div>
            {n && n.stats.reminder.accepted ? <div className="stat__sub">另有 {n.stats.reminder.accepted} 条提供商已接受、待回执</div> : null}
          </div>
        </div>
        <img className="stats-ticket__art" src={radioArt} alt="" />
      </section>

      <div className="reg-grid">
        <section className="card" aria-labelledby="reg-list-title">
          <div className="card__head" style={{ flexWrap: 'wrap' }}>
            <h2 className="card__title" id="reg-list-title">
              报名名单
            </h2>
            <div className="reg-tools">
              <label className="search-box">
                <Icon name="search" size={18} />
                <span className="sr-only">搜索称呼</span>
                <input className="input" type="search" placeholder="搜索称呼" value={q} onChange={(e) => setQ(e.target.value)} data-testid="reg-search" />
              </label>
              <label>
                <span className="sr-only">报名状态</span>
                <select className="select" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="reg-status-filter">
                  <option value="">全部状态</option>
                  <option value="active">有效报名</option>
                  <option value="cancelled">已取消</option>
                </select>
              </label>
            </div>
          </div>

          {regs.error ? <ErrorBanner error={regs.error} onRetry={regs.reload} title="名单加载失败" /> : null}
          <div className="table-wrap">
            <table className="table" data-testid="reg-table" aria-busy={regs.loading}>
              <thead>
                <tr>
                  <th scope="col">称呼</th>
                  <th scope="col">联系方式</th>
                  <th scope="col">报名时间</th>
                  <th scope="col">提醒状态</th>
                  <th scope="col">签到状态</th>
                  <th scope="col">
                    <span className="sr-only">操作</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {regs.loading && !regs.data
                  ? [0, 1, 2].map((i) => (
                      <tr key={i}>
                        <td colSpan={6}>
                          <Skeleton h={30} />
                        </td>
                      </tr>
                    ))
                  : null}
                {regs.data?.items.map((r) => (
                  <tr key={r.id} data-testid={`reg-row-${r.id}`} style={r.status === 'cancelled' ? { opacity: 0.6 } : undefined}>
                    <td>
                      <span className="person">
                        <Avatar name={r.alias} size={40} />
                        <span className="truncate" title={r.alias} style={{ maxWidth: 120 }}>
                          {r.alias}
                        </span>
                        {r.status === 'cancelled' ? <span className="tag">已取消</span> : null}
                      </span>
                    </td>
                    <td className="nowrap" title="已脱敏，完整联系方式不在页面显示">
                      {r.contact_masked}
                    </td>
                    <td className="nowrap">{fmtShort(r.created_at, event.timezone)}</td>
                    <td>
                      <div className="stack" style={{ gap: 2 }}>
                        <OutboxChip status={r.confirmation_status} prefix="确认" />
                        {r.remind_opt_in ? <OutboxChip status={r.reminder_status} prefix="行前" /> : <span className="chip muted">行前 · 未订阅</span>}
                      </div>
                    </td>
                    <td className="nowrap">
                      {r.checked_in_at ? (
                        <span className="chip chip--teal" title={fmtDateTime(r.checked_in_at)}>
                          <span className="chip__dot" />
                          已签到
                        </span>
                      ) : (
                        <span className="chip">
                          <span className="chip__dot" />
                          未签到
                        </span>
                      )}
                    </td>
                    <td>
                      <Menu
                        trigger={({ open, toggle, id }) => (
                          <button type="button" className="icon-btn" aria-label={`${r.alias} 的操作`} aria-haspopup="menu" aria-expanded={open} aria-controls={id} onClick={toggle} data-testid={`reg-actions-${r.id}`}>
                            <Icon name="dots" size={22} strokeWidth={3} />
                          </button>
                        )}
                      >
                        {(close) => (
                          <>
                            <div className="menu__note">回执码 {r.receipt_code}</div>
                            {r.status === 'active' ? (
                              <button
                                type="button"
                                role="menuitem"
                                onClick={() => {
                                  close();
                                  setCancelT(r);
                                }}
                              >
                                <Icon name="userMinus" size={18} /> 取消报名
                              </button>
                            ) : null}
                            <button
                              type="button"
                              role="menuitem"
                              onClick={() => {
                                close();
                                setDeleteT(r);
                              }}
                            >
                              <Icon name="trash" size={18} /> 删除个人信息
                            </button>
                          </>
                        )}
                      </Menu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {regs.data && regs.data.items.length === 0 ? (
            <Empty icon="users" title={dq || status ? '没有符合条件的报名' : '还没有报名'}>
              {dq || status ? '换个关键词或状态试试。' : event.status === 'draft' ? '活动发布后，公开报名页才会接受报名。' : '把海报或报名链接发出去，报名会实时出现在这里。'}
            </Empty>
          ) : null}

          <div className="reg-foot">
            <span className="privacy-note">
              <Icon name="shield" size={20} /> 报名信息仅用于本次活动签到与通知
            </span>
            <nav className="pager" aria-label="名单分页">
              <span>共 {total} 条</span>
              <button type="button" aria-label="上一页" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                <Icon name="chevronLeft" size={18} />
              </button>
              {pageList(page, pages).map((p, i) =>
                p === 0 ? (
                  <span key={`gap-${i}`} aria-hidden="true">
                    …
                  </span>
                ) : (
                  <button key={p} type="button" aria-current={p === page ? 'page' : undefined} onClick={() => setPage(p)}>
                    {p}
                  </button>
                ),
              )}
              <button type="button" aria-label="下一页" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                <Icon name="chevronRight" size={18} />
              </button>
              <label>
                <span className="sr-only">每页条数</span>
                <select className="select select--sm" value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))} style={{ width: 'auto', marginLeft: 6 }}>
                  {[5, 10, 20].map((s) => (
                    <option key={s} value={s}>
                      {s} 条/页
                    </option>
                  ))}
                </select>
              </label>
            </nav>
          </div>
          <div className="row row--wrap mt-12" style={{ gap: 8 }}>
            <Button size="sm" icon="download" onClick={() => setExportOpen(true)} data-testid="export-csv">
              导出名单（CSV）
            </Button>
            <Button size="sm" variant="ghost" icon="history" onClick={() => setAuditOpen(true)} data-testid="audit-log">
              审计日志
            </Button>
            <Button size="sm" variant="danger-outline" icon="trash" onClick={() => setPurgeOpen(true)} data-testid="purge-btn">
              到期清理
            </Button>
            <span className="field__hint">报名信息保留 {event.retention_days} 天后可清理；导出会记录原因。</span>
          </div>
        </section>

        <RemindersPanel
          data={n}
          error={notes.error}
          onRetry={notes.reload}
          enabled={event.reminders_enabled}
          toggling={togglingRem}
          onToggle={setReminders}
          tz={event.timezone}
          onOpenLog={() => setParams({ outbox: 'all' })}
          reportHref={`/manage/${event.id}/report`}
        />
      </div>

      <OutboxDrawer
        open={!!outbox}
        initialStatus={outbox === 'failed' ? 'dead' : ''}
        eventId={event.id}
        tz={event.timezone}
        onClose={() => {
          params.delete('outbox');
          setParams(params, { replace: true });
          notes.reload();
          regs.reload();
          alerts.refresh();
        }}
      />

      <ConfirmDialog
        open={!!cancelT}
        onClose={() => setCancelT(null)}
        title="取消报名"
        confirmText="确认取消"
        danger
        testId="cancel-reg-confirm"
        onConfirm={async () => {
          if (!cancelT) return;
          await api.cancelRegistration(event.id, cancelT.id);
          toast.ok(`已取消「${cancelT.alias}」的报名，名额已释放，未发送的提醒已撤销`);
          await refreshAll();
        }}
      >
        <p>
          将取消「{cancelT?.alias}」（{cancelT?.contact_masked}）的报名：名额立即释放，尚未发送的提醒会撤销。对方可用原联系方式重新报名。
        </p>
      </ConfirmDialog>
      <ConfirmDialog
        open={!!deleteT}
        onClose={() => setDeleteT(null)}
        title="删除个人信息"
        confirmText="永久删除"
        danger
        testId="delete-reg-confirm"
        onConfirm={async () => {
          if (!deleteT) return;
          await api.deleteRegistration(event.id, deleteT.id);
          toast.ok(`已删除「${deleteT.alias}」的个人信息`);
          await refreshAll();
        }}
      >
        <p>
          将永久删除「{deleteT?.alias}」（{deleteT?.contact_masked}）的称呼与联系方式，并撤销其未发送的通知。此操作<b>不可恢复</b>，操作会记入审计日志。
        </p>
      </ConfirmDialog>
      <ExportDialog open={exportOpen} onClose={() => setExportOpen(false)} eventId={event.id} slug={event.slug} onAudit={() => setAuditOpen(true)} />
      <AuditDrawer open={auditOpen} onClose={() => setAuditOpen(false)} eventId={event.id} tz={event.timezone} />
      <ConfirmDialog
        open={purgeOpen}
        onClose={() => setPurgeOpen(false)}
        title="到期清理"
        confirmText="执行清理"
        danger
        testId="purge-confirm"
        onConfirm={async () => {
          const r = await api.purge(event.id);
          toast.ok(r.purged ? `已清理 ${r.purged} 条到期报名信息` : `暂无到期数据，保留期至 ${fmtDateTime(r.retention_until, event.timezone)}`);
          await refreshAll();
        }}
      >
        <p>
          本活动的报名信息在活动结束后保留 <b>{event.retention_days}</b> 天。执行清理会删除已过保留期的称呼与联系方式（不可恢复），只保留不含个人信息的统计数字；未到期的数据不会被删除。
        </p>
      </ConfirmDialog>
    </div>
  );
}

function pageList(cur: number, total: number): number[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const s = new Set([1, total, cur - 1, cur, cur + 1]);
  const xs = [...s].filter((x) => x >= 1 && x <= total).sort((a, b) => a - b);
  const out: number[] = [];
  xs.forEach((x, i) => {
    if (i && x - xs[i - 1] > 1) out.push(0);
    out.push(x);
  });
  return out;
}

function StageStats({ s }: { s: KindStats }) {
  const extra: [string, number, string][] = [
    ['重试中', s.retry, 'tag--amber'],
    ['失败', s.failed + s.dead, 'tag--red'],
    ['已作废', s.superseded, ''],
    ['已取消', s.cancelled, ''],
    ['未订阅', s.skipped, ''],
  ];
  return (
    <div className="stage-stats">
      <span className="tag" title="已写入发件箱，等待 worker 发送">
        已排队 {s.queued}
      </span>
      <span className="tag tag--blue" title="发送通道已收下，尚无送达回执">
        提供商已接受 {s.accepted}
      </span>
      <span className="tag tag--teal" title="取得送达回执">
        已送达 {s.delivered}
      </span>
      {extra
        .filter(([, v]) => v > 0)
        .map(([l, v, c]) => (
          <span key={l} className={`tag ${c}`}>
            {l} {v}
          </span>
        ))}
      <span className="tag" title="去重后的收件目标数">
        唯一目标 {s.unique_targets}
      </span>
    </div>
  );
}

function RemindersPanel({
  data,
  error,
  onRetry,
  enabled,
  toggling,
  onToggle,
  tz,
  onOpenLog,
  reportHref,
}: {
  data: NotificationsResponse | undefined;
  error: ApiError | null;
  onRetry: () => void;
  enabled: boolean;
  toggling: boolean;
  onToggle: (v: boolean) => void;
  tz: string;
  onOpenLog: () => void;
  reportHref: string;
}) {
  const providers = data ? [...new Set(data.items.map((i) => i.provider))] : [];
  const sandbox = data ? data.items.some((i) => i.sandbox) : false;
  return (
    <section className="card" aria-labelledby="remind-title" data-testid="reminders-panel">
      <div className="card__head">
        <h2 className="card__title" id="remind-title">
          <Icon name="bell" size={26} /> 自动提醒
        </h2>
        <Toggle checked={enabled} onChange={onToggle} disabled={toggling} label="自动提醒开关" testId="reminders-toggle" />
      </div>
      {error ? <ErrorBanner error={error} onRetry={onRetry} title="提醒数据加载失败" /> : null}
      {!data && !error ? <Skeleton h={160} /> : null}
      {data ? (
        <>
          <ul className="remind-stages">
            <li className="remind-stage">
              <span className="timeline__dot" aria-hidden="true" />
              <Icon name="checkCircle" size={24} className="remind-stage__icon" />
              <div>
                <div className="remind-stage__title">报名成功通知</div>
                <div className="remind-stage__meta">
                  即时发送 ｜ 已送达 <b data-testid="confirm-delivered">{data.stats.confirmation.delivered}</b> 条
                </div>
                <StageStats s={data.stats.confirmation} />
              </div>
            </li>
            <li className="remind-stage">
              <span className="timeline__dot" aria-hidden="true" />
              <Icon name={enabled ? 'checkCircle' : 'xCircle'} size={24} className={`remind-stage__icon ${enabled ? '' : 'remind-stage__icon--off'}`} />
              <div>
                <div className="remind-stage__title">行前提醒{enabled ? '' : '（已关闭）'}</div>
                <div className="remind-stage__meta">
                  {fmtDateTime(data.reminder_due_at, tz)} ｜ 已送达 <b data-testid="reminder-delivered">{data.stats.reminder.delivered}</b> 条
                </div>
                <StageStats s={data.stats.reminder} />
              </div>
            </li>
          </ul>
          {data.reminder_preview ? (
            <div className="msg-bubble" aria-label="行前提醒预览">
              <Icon name="chat" size={24} />
              <span>{data.reminder_preview}</span>
            </div>
          ) : null}
          <dl className="kv mt-16" style={{ fontSize: 13.5 }}>
            <dt>当前时钟</dt>
            <dd data-testid="space-clock">{fmtDateTime(data.now, tz)}（服务端可注入时钟）</dd>
            <dt>发送通道</dt>
            <dd>
              {providers.length ? providers.join('、') : '—'}
              {sandbox ? <div className="muted">本地收件器 / 沙箱：仅在本机测试收件器可查，非真实手机或邮箱送达</div> : null}
            </dd>
          </dl>
        </>
      ) : null}
      <Button block size="lg" className="mt-16" iconRight="arrowRight" icon="file" onClick={onOpenLog} data-testid="open-outbox">
        查看发送记录
      </Button>
      <Link to={reportHref} className="link-btn mt-12" style={{ justifyContent: 'center', width: '100%' }}>
        查看活动小结 <Icon name="arrowRight" size={16} />
      </Link>
    </section>
  );
}

function ExportDialog({ open, onClose, eventId, slug, onAudit }: { open: boolean; onClose: () => void; eventId: string; slug: string; onAudit: () => void }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [touched, setTouched] = useState(false);
  const toast = useToast();
  useEffect(() => {
    if (open) {
      setErr(null);
      setTouched(false);
    }
  }, [open]);
  const invalid = reason.trim().length < 2;
  const go = async () => {
    setTouched(true);
    if (invalid) return;
    setBusy(true);
    setErr(null);
    try {
      const got = await download(api.exportUrl(eventId, reason.trim()), `registrations-${slug}.csv`);
      // Close so the page stays usable; the receipt (file name + hash) stays in a toast and the audit log.
      toast.ok(`已导出 ${got.filename}${got.sha256 ? `（sha256 ${shortHash(got.sha256, 12)}）` : ''}，已记入审计日志`);
      setReason('');
      onClose();
    } catch (e) {
      setErr(toApiError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="导出报名名单"
      testId="export-dialog"
      footer={
        <>
          <Button onClick={onClose}>关闭</Button>
          <Button variant="primary" icon="download" busy={busy} onClick={go} data-testid="export-confirm">
            导出 CSV
          </Button>
        </>
      }
    >
      <div className="stack">
        <p>
          名单只能用于本次活动的签到与通知。导出操作会记录操作人、时间、原因与 requestId，可在
          <button
            type="button"
            className="link-btn"
            onClick={() => {
              onClose();
              onAudit();
            }}
          >
            审计日志
          </button>
          中查看。下载完成后此窗口自动关闭。
        </p>
        <label className="field">
          <span className="field__label">
            导出原因<span className="req">*</span>
          </span>
          <textarea className="textarea" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} aria-invalid={touched && invalid ? true : undefined} placeholder="例如：现场纸质签到备份" data-testid="export-reason" />
          {touched && invalid ? (
            <span className="field__error" role="alert">
              请填写导出原因
            </span>
          ) : null}
        </label>
        {err ? <ErrorBanner error={err} title="导出失败" /> : null}
      </div>
    </Modal>
  );
}

function AuditDrawer({ open, onClose, eventId, tz }: { open: boolean; onClose: () => void; eventId: string; tz: string }) {
  const [nonce, setNonce] = useState(0);
  const st = useLoad(() => (open ? api.audit(eventId) : Promise.resolve(null)), [open, eventId, nonce]);
  return (
    <Modal open={open} onClose={onClose} title="审计日志" drawer testId="audit-drawer">
      <div className="stack">
        <div className="row row--between">
          <span className="muted">导出、删除、取消、清理等敏感操作均有记录</span>
          <Button size="sm" icon="refresh" onClick={() => setNonce((x) => x + 1)}>
            刷新
          </Button>
        </div>
        {st.error ? <ErrorBanner error={st.error} onRetry={() => setNonce((x) => x + 1)} /> : null}
        {st.loading ? <Skeleton h={120} /> : null}
        {st.data && st.data.items.length === 0 ? <Empty icon="history" title="暂无审计记录" /> : null}
        {st.data?.items.map((a, i) => (
          <div key={i} className="outbox-item">
            <div className="outbox-item__head">
              <b>{a.action}</b>
              <span className="muted">{fmtDateTime(a.at, tz)}</span>
              <span className="muted">· {a.actor}</span>
            </div>
            <div style={{ fontSize: 14 }}>{a.detail}</div>
            {a.request_id ? <div className="rid">requestId: {a.request_id}</div> : null}
          </div>
        ))}
      </div>
    </Modal>
  );
}
