import { useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { api, ApiError, blobUrl, download } from '../../api/client';
import type { DemoSession, DemoState } from '../../api/types';
import { Icon } from '../../components/Icon';
import type { IconName } from '../../components/Icon';
import { Button, ConfirmDialog, ErrorBanner, FileMeta, Tag } from '../../components/ui';
import { fmtDateTime, fmtMs, fmtStamp, shortHash } from '../../lib/format';
import { toApiError } from '../../lib/hooks';
import { exportAndDownload, MODEL_JOB_TIMEOUT_MS } from '../../lib/jobs';

type Timed = { at: string; ms: number; ok: boolean; error?: ApiError; node?: ReactNode };
type Btn = { label: string; testId: string; run: () => Promise<ReactNode>; variant?: 'primary' | 'outline' | 'soft' };

function ActionCard({ no, icon, title, desc, buttons, disabled, disabledHint, children }: { no: number; icon: IconName; title: string; desc: ReactNode; buttons: Btn[]; disabled?: boolean; disabledHint?: string; children?: ReactNode }) {
  const [res, setRes] = useState<Timed | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (b: Btn) => {
    setBusy(b.testId);
    const at = new Date().toISOString();
    const t0 = performance.now();
    try {
      const node = await b.run();
      setRes({ at, ms: performance.now() - t0, ok: true, node });
    } catch (e) {
      setRes({ at, ms: performance.now() - t0, ok: false, error: toApiError(e) });
    } finally {
      setBusy(null);
    }
  };
  return (
    <article className="jaction" aria-labelledby={`ja-${no}`}>
      <div className="jaction__head">
        <span className="jaction__no">{no}</span>
        <Icon name={icon} size={22} />
        <h3 id={`ja-${no}`}>{title}</h3>
      </div>
      <p className="jaction__desc">{desc}</p>
      <div className="row row--wrap">
        {buttons.map((b) => (
          <Button key={b.testId} size="sm" variant={b.variant || 'primary'} busy={busy === b.testId} disabled={disabled || (!!busy && busy !== b.testId)} onClick={() => run(b)} data-testid={b.testId} title={disabled ? disabledHint : undefined}>
            {b.label}
          </Button>
        ))}
        {children}
      </div>
      {disabled && disabledHint ? <p className="field__hint">{disabledHint}</p> : null}
      <div className="jaction__result" aria-live="polite">
        {res ? (
          <>
            <div className="jaction__meta">
              <span className={`tag ${res.ok ? 'tag--teal' : 'tag--red'}`}>{res.ok ? '成功' : '失败'}</span>
              <span>请求 {fmtStamp(res.at)}</span>
              <span>耗时 {fmtMs(res.ms)}</span>
            </div>
            {res.ok ? res.node : <ErrorBanner error={res.error} compact />}
          </>
        ) : null}
      </div>
    </article>
  );
}

export function DemoPanel({ demo, state, onCreate, onReset, onChanged }: { demo: DemoSession | null; state: DemoState | undefined; onCreate: () => Promise<DemoSession>; onReset: () => Promise<void>; onChanged: () => void }) {
  const [resetOpen, setResetOpen] = useState(false);
  const posterUrl = useRef<string | null>(null);
  const need = !demo;
  const hint = '先点「载入虚构活动」创建隔离演示空间';

  return (
    <section id="demo" className="jsection" aria-labelledby="demo-title">
      <div className="jsection__head">
        <h2 id="demo-title">演示空间</h2>
        <p className="muted">每次「载入」都会新建一个隔离空间，按演示 ID 分配样本；所有动作只作用于本空间，不读写正式数据，也不会向外部发送任何通知。</p>
      </div>
      <div className="demo-bar card">
        {demo ? (
          <dl className="kv demo-kv">
            <dt>演示 ID</dt>
            <dd className="mono" data-testid="demo-id">
              {demo.demo_id}
            </dd>
            <dt>演示时钟</dt>
            <dd data-testid="demo-clock">
              {fmtDateTime(state?.clock.now || demo.clock.now, state?.clock.timezone || demo.clock.timezone)} · {(state?.clock.mode || demo.clock.mode) === 'frozen' ? '冻结（可注入）' : '跟随系统'}
            </dd>
            <dt>空间数据</dt>
            <dd data-testid="demo-counts">
              {state ? `报名 ${state.counts.registrations} · 签到 ${state.counts.checkins} · 发件箱 ${state.counts.outbox} · 本地信箱 ${state.counts.mailbox}` : '…'}
            </dd>
            <dt>活动</dt>
            <dd>{state ? `${state.event.title} · ${state.event.seats_taken}/${state.event.capacity} · 余 ${state.event.remaining}` : demo.slug}</dd>
            <dt>到期</dt>
            <dd>{fmtDateTime(demo.expires_at)}（到期自动清理）</dd>
          </dl>
        ) : (
          <p className="muted">尚未载入。点击下方 ① 新建隔离演示空间（约 1–3 秒）。</p>
        )}
        <div className="row row--wrap">
          <Button icon="refresh" size="sm" onClick={onChanged} disabled={!demo}>
            刷新状态
          </Button>
          <Button icon="trash" size="sm" variant="danger-outline" onClick={() => setResetOpen(true)} disabled={!demo} data-testid="judge-reset-demo">
            重置本次演示
          </Button>
        </div>
      </div>

      <div className="jactions">
        <ActionCard
          no={1}
          icon="layers"
          title="载入虚构活动"
          desc="按 event.json 与 registrations.csv 建立隔离空间：已发布的「听见黎黄陂路」、20 条合成报名（.invalid 邮箱）、已排程的两类提醒。"
          buttons={[
            {
              label: demo ? '再开一个新演示空间' : '载入虚构活动',
              testId: 'judge-load-demo',
              run: async () => {
                const d = await onCreate();
                return (
                  <dl className="kv">
                    <dt>演示 ID</dt>
                    <dd className="mono">{d.demo_id}</dd>
                    <dt>活动</dt>
                    <dd className="mono">{d.event_id}</dd>
                    <dt>报名页</dt>
                    <dd className="mono">{d.register_url}</dd>
                    <dt>时钟</dt>
                    <dd>{fmtDateTime(d.clock.now)}</dd>
                  </dl>
                );
              },
            },
          ]}
        />
        <ActionCard
          no={2}
          icon="image"
          title="查看海报"
          desc="读取服务端生成的海报 PNG（真实字节），核对标题、日期、地点与二维码。"
          disabled={need}
          disabledHint={hint}
          buttons={[
            {
              label: '查看海报',
              testId: 'judge-poster',
              run: async () => {
                const m = await api.getMaterials(demo!.event_id);
                const p = m.items.find((x) => x.kind === 'poster_png');
                if (!p) throw new ApiError(404, 'NO_POSTER', '该活动还没有海报', '');
                if (posterUrl.current) URL.revokeObjectURL(posterUrl.current);
                const url = await blobUrl(p.download_url);
                posterUrl.current = url;
                return (
                  <div className="stack" style={{ gap: 8 }}>
                    <img src={url} alt="活动海报" className="jposter" data-testid="judge-poster-img" />
                    <div style={{ fontSize: 12.5 }}>
                      {p.filename} · sha256 <span className="mono">{shortHash(p.sha256, 16)}</span>
                      {p.stale ? <Tag tone="orange">旧版本</Tag> : null}
                    </div>
                    <div>
                      <Button size="sm" icon="download" onClick={() => download(p.download_url, p.filename)}>
                        下载 PNG
                      </Button>
                    </div>
                  </div>
                );
              },
            },
          ]}
        />
        <ActionCard
          no={3}
          icon="scan"
          title="模拟扫码"
          desc="服务端对海报 PNG 实际像素解码二维码，并与本活动的公开报名地址比对。"
          disabled={need}
          disabledHint={hint}
          buttons={[
            {
              label: '解码海报二维码',
              testId: 'judge-scan',
              run: async () => {
                const s = await api.scan(demo!.demo_id);
                const decoder = (s as unknown as { decoder?: string }).decoder;
                return (
                  <dl className="kv" data-testid="judge-scan-result">
                    <dt>解码结果</dt>
                    <dd className="mono">{s.decoded || '（未解出）'}</dd>
                    <dt>期望地址</dt>
                    <dd className="mono">{s.expected_url}</dd>
                    <dt>是否一致</dt>
                    <dd>{s.matches_register_url ? <Tag tone="teal">✓ 一致</Tag> : <Tag tone="red">✗ 不一致</Tag>}</dd>
                    <dt>海报哈希</dt>
                    <dd className="mono">{shortHash(s.poster_sha256, 24)}</dd>
                    {decoder ? (
                      <>
                        <dt>解码器</dt>
                        <dd>{decoder}</dd>
                      </>
                    ) : null}
                  </dl>
                );
              },
            },
          ]}
        />
        <ActionCard
          no={4}
          icon="ticket"
          title="测试报名"
          desc="在新标签页打开公开手机报名页（无需登录）。可试：正常报名、同一邮箱重复报名、不勾选同意、取消后重新报名。"
          disabled={need}
          disabledHint={hint}
          buttons={[]}
        >
          {demo ? (
            <a className="btn btn--sm btn--primary" href={`/events/${demo.slug}/register`} target="_blank" rel="noreferrer" data-testid="judge-register">
              打开报名页 <Icon name="external" size={14} />
            </a>
          ) : null}
        </ActionCard>
        <ActionCard
          no={5}
          icon="clock"
          title="推进演示时钟"
          desc="只推进本演示空间的可注入时钟（不改系统时钟），worker 随即按新时间投递到期提醒。"
          disabled={need}
          disabledHint={hint}
          buttons={(
            [
              ['reminder', '到行前提醒时刻（前一天 14:00）'],
              ['event_end', '到活动结束'],
              ['retention', '到保留期满'],
            ] as const
          ).map(([preset, label]) => ({
            label,
            testId: `judge-clock-${preset}`,
            variant: 'outline' as const,
            run: async () => {
              const c = await api.advanceClock(demo!.demo_id, { preset });
              onChanged();
              return (
                <p data-testid="judge-clock-result">
                  演示时钟已到 <b>{fmtDateTime(c.now, c.timezone)}</b>（{c.timezone}，<span className="mono">{c.now}</span>，{c.mode === 'frozen' ? '冻结' : '系统'}）。稍等几秒后在「查看本地信箱」或报名管理页查看投递结果。
                </p>
              );
            },
          }))}
        />
        <ActionCard
          no={6}
          icon="inbox"
          title="查看本地信箱"
          desc={<>本地收件器（非外部邮件/短信提供商）：通知只投递到项目内 SMTP 收件器 / 短信沙箱，可查回执，但不代表真实手机或邮箱已收到。</>}
          disabled={need}
          disabledHint={hint}
          buttons={[
            {
              label: '查看本地信箱',
              testId: 'judge-mailbox',
              run: async () => {
                const mb = await api.mailbox(demo!.demo_id);
                return (
                  <div className="stack" style={{ gap: 6 }} data-testid="judge-mailbox-result">
                    <div className="banner banner--warn" style={{ padding: '8px 12px' }}>
                      本地收件器（非外部邮件/短信提供商）· {mb.note}
                    </div>
                    <div>共 {mb.items.length} 封</div>
                    <ul className="jmail">
                      {mb.items.slice(0, 30).map((m) => (
                        <li key={m.id}>
                          <details>
                            <summary>
                              <span className="tag">{m.channel === 'sms' ? '短信沙箱' : '邮件'}</span> {m.subject} → {m.to_masked}
                              <span className="muted"> · {fmtStamp(m.received_at)}</span>
                            </summary>
                            <p style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{m.body}</p>
                            <div className="mono" style={{ fontSize: 11.5 }}>
                              {m.message_id} · {m.provider}
                              {typeof (m as unknown as { duplicates?: number }).duplicates === 'number' ? ` · 重复投递 ${(m as unknown as { duplicates: number }).duplicates}` : ''}
                            </div>
                          </details>
                        </li>
                      ))}
                    </ul>
                    {mb.items.length > 30 ? <span className="muted">仅显示最近 30 封</span> : null}
                  </div>
                );
              },
            },
          ]}
        />
        <ActionCard
          no={7}
          icon="calendarCheck"
          title="签到与归档"
          desc="按 registrations.csv 的签到列为本空间名单签到（重复签到不重复计数），并按样例归档声音片段。"
          disabled={need}
          disabledHint={hint}
          buttons={[
            {
              label: '按样例签到',
              testId: 'judge-checkin',
              run: async () => {
                const r = await api.checkinFixture(demo!.demo_id);
                onChanged();
                return (
                  <p data-testid="judge-checkin-result">
                    本次签到 <b>{r.checked_in}</b> 人，归档声音 <b>{r.archives}</b> 段。可到「活动小结」查看到场率与声音档案。
                  </p>
                );
              },
            },
          ]}
        />
        <ActionCard
          no={8}
          icon="download"
          title="导出小结"
          desc="后台任务生成一页 PDF 小结，下载真实字节并核对 sha256。"
          disabled={need}
          disabledHint={hint}
          buttons={[
            {
              label: '导出小结 PDF',
              testId: 'judge-export-report',
              run: async () => {
                const { material, info } = await exportAndDownload(() => api.reportPdf(demo!.event_id), undefined, undefined, MODEL_JOB_TIMEOUT_MS);
                return <FileMeta info={info} expected={material.sha256} />;
              },
            },
          ]}
        />
        <ActionCard
          no={9}
          icon="alert"
          title="模拟通知失败（异常演示）"
          desc="让本地收件器对下一条通知暂时拒收 2 次（模拟 451），观察失败原因、退避重试与最终状态；不涉及真实运营商。"
          disabled={need}
          disabledHint={hint}
          buttons={[
            {
              label: '注入 2 次失败',
              testId: 'judge-fault',
              variant: 'outline',
              run: async () => {
                const r = await api.injectFault(demo!.demo_id, 2);
                return (
                  <p>
                    已对 <b>{r.recipient_masked}</b> 注入 {r.failures} 次临时失败。到报名管理 →「查看发送记录」观察重试。
                  </p>
                );
              },
            },
          ]}
        />
      </div>

      <ConfirmDialog
        open={resetOpen}
        onClose={() => setResetOpen(false)}
        title="重置本次演示"
        confirmText="确认重置"
        danger
        testId="judge-reset-confirm"
        onConfirm={onReset}
      >
        <p>
          只清空本次演示空间 <span className="mono">{demo?.demo_id}</span> 的数据（报名、签到、发件箱、本地信箱、时钟），并重新载入虚构样本。不会影响其他演示空间，也无法触及正式数据。
        </p>
      </ConfirmDialog>
    </section>
  );
}
