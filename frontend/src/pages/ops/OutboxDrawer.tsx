import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { Outbox } from '../../api/types';
import { useToast } from '../../components/Toast';
import { Button, Empty, ErrorBanner, Modal, OutboxChip, Skeleton, Tag } from '../../components/ui';
import { fmtDateTime, KIND_LABEL, OUTBOX_STATUS } from '../../lib/format';
import { useLoad } from '../../lib/hooks';

/** Outbox send records with provider receipts. Sandbox/local-sink rows are labelled as such. */
export function OutboxDrawer({ open, onClose, eventId, tz, initialStatus = '' }: { open: boolean; onClose: () => void; eventId: string; tz: string; initialStatus?: string }) {
  const toast = useToast();
  const [kind, setKind] = useState('');
  const [status, setStatus] = useState(initialStatus);
  const [page, setPage] = useState(1);
  const [retrying, setRetrying] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setStatus(initialStatus);
      setPage(1);
    }
  }, [open, initialStatus]);
  useEffect(() => setPage(1), [kind, status]);
  const st = useLoad(() => (open ? api.notifications(eventId, { kind, status, page }) : Promise.resolve(null)), [open, eventId, kind, status, page]);
  const d = st.data;
  const [perPage, setPerPage] = useState(0);
  useEffect(() => {
    if (d) setPerPage((p) => Math.max(p, d.items.length));
  }, [d]);
  // The server decides the page size; infer it from the largest page seen.
  const hasMore = d ? d.items.length > 0 && (page - 1) * Math.max(perPage, d.items.length) + d.items.length < d.total : false;

  const retry = async (o: Outbox) => {
    setRetrying(o.id);
    try {
      await api.retryNotification(eventId, o.id);
      toast.ok(`已重新排队：${o.registration_alias} 的${KIND_LABEL[o.kind] || o.kind}`);
      st.reload();
    } catch (e) {
      toast.err(e, '重试通知');
    } finally {
      setRetrying(null);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="发送记录" drawer testId="outbox-drawer">
      <div className="stack">
        <div className="banner">
          <div className="banner__body" style={{ fontSize: 13.5 }}>
            「已排队」= 已写入发件箱；「提供商已接受」= 通道已收下、尚无送达回执；「已送达」= 取得回执。标注「本地收件器/沙箱」的记录非真实送达。
          </div>
        </div>
        <div className="row row--wrap">
          <label>
            <span className="sr-only">通知类型</span>
            <select className="select select--sm" value={kind} onChange={(e) => setKind(e.target.value)} data-testid="outbox-kind">
              <option value="">全部类型</option>
              <option value="confirmation">报名成功通知</option>
              <option value="reminder">行前提醒</option>
            </select>
          </label>
          <label>
            <span className="sr-only">发送状态</span>
            <select className="select select--sm" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="outbox-status">
              <option value="">全部状态</option>
              {Object.entries(OUTBOX_STATUS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
          <Button size="sm" icon="refresh" onClick={st.reload}>
            刷新
          </Button>
          {d ? <span className="muted">共 {d.total} 条</span> : null}
        </div>
        {st.error ? <ErrorBanner error={st.error} onRetry={st.reload} /> : null}
        {st.loading && !d ? <Skeleton h={200} /> : null}
        {d && d.items.length === 0 ? <Empty icon="inbox" title="没有符合条件的发送记录" /> : null}
        {d?.items.map((o) => (
          <article key={o.id} className="outbox-item" data-testid={`outbox-${o.id}`}>
            <div className="outbox-item__head">
              <b>{KIND_LABEL[o.kind] || o.kind}</b>
              <OutboxChip status={o.status} />
              <span>{o.registration_alias}</span>
              <span className="muted">{o.recipient_masked}</span>
              {o.sandbox ? (
                <Tag tone="amber" title="仅在本机测试收件器/沙箱可查">
                  本地收件器/沙箱，非真实送达
                </Tag>
              ) : (
                <Tag tone="blue">真实通道</Tag>
              )}
              {o.status === 'dead' || o.status === 'failed' ? (
                <Button size="sm" variant="primary" icon="refresh" busy={retrying === o.id} onClick={() => retry(o)} style={{ marginLeft: 'auto' }} data-testid={`outbox-retry-${o.id}`}>
                  重试
                </Button>
              ) : null}
            </div>
            <dl className="kv" style={{ fontSize: 13 }}>
              <dt>通道</dt>
              <dd>
                {o.channel === 'sms' ? '短信' : '邮件'} · {o.provider} · 日程第 {o.schedule_version} 版
              </dd>
              <dt>计划发送</dt>
              <dd>{fmtDateTime(o.due_at, tz)}</dd>
              <dt>尝试次数</dt>
              <dd>
                {o.attempts}
                {o.next_attempt_at ? ` · 下次重试 ${fmtDateTime(o.next_attempt_at, tz)}` : ''}
              </dd>
              {o.last_error ? (
                <>
                  <dt>最近错误</dt>
                  <dd style={{ color: 'var(--red)' }}>{o.last_error}</dd>
                </>
              ) : null}
              <dt>消息标识</dt>
              <dd className="mono">{o.message_id}</dd>
              <dt>提供商回执</dt>
              <dd className="mono">{o.provider_message_id || '—'}</dd>
              <dt>接受 / 送达</dt>
              <dd>
                {o.accepted_at ? fmtDateTime(o.accepted_at, tz) : '—'} / {o.delivered_at ? fmtDateTime(o.delivered_at, tz) : '—'}
              </dd>
            </dl>
            <ReceiptTimeline eventId={eventId} nid={o.id} tz={tz} />
            {o.body_preview ? (
              <details>
                <summary>内容预览</summary>
                <p style={{ whiteSpace: 'pre-wrap', fontSize: 13.5, marginTop: 6 }}>{o.body_preview}</p>
              </details>
            ) : null}
          </article>
        ))}
        {d && (page > 1 || hasMore) ? (
          <div className="row" style={{ justifyContent: 'center' }}>
            <Button size="sm" icon="chevronLeft" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              上一页
            </Button>
            <span className="muted">第 {page} 页</span>
            <Button size="sm" iconRight="chevronRight" disabled={!hasMore} onClick={() => setPage((p) => p + 1)}>
              下一页
            </Button>
          </div>
        ) : null}
      </div>
    </Modal>
  );
}

/** Provider receipt timeline, fetched when expanded. */
function ReceiptTimeline({ eventId, nid, tz }: { eventId: string; nid: string; tz: string }) {
  const [open, setOpen] = useState(false);
  const st = useLoad(() => (open ? api.receipts(eventId, nid) : Promise.resolve(null)), [open, eventId, nid]);
  return (
    <details onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)} data-testid={`receipts-${nid}`}>
      <summary>回执时间线</summary>
      <div className="mt-8" style={{ fontSize: 13 }}>
        {st.error ? <ErrorBanner error={st.error} onRetry={st.reload} compact /> : null}
        {open && st.loading ? <Skeleton h={40} /> : null}
        {st.data && st.data.items.length === 0 ? <span className="muted">暂无回执</span> : null}
        {st.data && st.data.items.length ? (
          <ol className="plan-list">
            {st.data.items.map((r, i) => (
              <li key={i}>
                <b>{r.kind}</b> · {fmtDateTime(r.at, tz)} · {r.provider}
                {r.provider_ref ? <span className="mono"> · {r.provider_ref}</span> : null}
                {r.detail ? <div className="muted">{r.detail}</div> : null}
              </li>
            ))}
          </ol>
        ) : null}
      </div>
    </details>
  );
}
