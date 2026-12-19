import { useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { api, ApiError, waitJob } from '../../api/client';
import type { EventInput, Job, Plan, Revision } from '../../api/types';
import heroArt from '../../assets/illustrations/hero-street.png';
import { Hero } from '../../components/Hero';
import { Icon } from '../../components/Icon';
import { LlmTraceLine } from '../../components/Llm';
import { useToast } from '../../components/Toast';
import { Avatar, Button, ConfirmDialog, Empty, ErrorBanner, FileMeta, Modal, Progress, Skeleton, Tag } from '../../components/ui';
import { useEventCtx } from '../../lib/context';
import { EVENT_STATUS, fmtDateTime, fmtFee, fmtRange, shortTitle, subtitleOf } from '../../lib/format';
import { toApiError, useLoad } from '../../lib/hooks';
import { exportAndDownload, JOB_LABEL, jobPct } from '../../lib/jobs';
import type { DownloadInfo } from '../../lib/jobs';
import { EventForm } from './EventForm';
import { FullPlan, GenerateDialog, PlanChecks, PlanEditor } from './PlanParts';
import type { TabKey } from './PlanParts';

const CHANGE_LABEL: Record<string, string> = {
  start_at: '开始时间',
  end_at: '结束时间',
  location: '地点',
  meet_point: '集合点',
  checkin_time: '签到时间',
  fee_cents: '费用',
  capacity: '人数',
  title: '活动名称',
  subtitle: '副标题',
  registration_deadline: '报名截止',
  timezone: '时区',
};

export function PlanPage() {
  const { event, setEvent, reload: reloadEvent } = useEventCtx();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const st = useLoad(() => api.getPlan(event.id), [event.id]);
  const rev = st.data?.revision ?? null;
  const plan = rev?.plan ?? null;
  const isNew = params.get('new') === '1';

  const [genOpen, setGenOpen] = useState(false);
  const [editEvent, setEditEvent] = useState(false);
  const [editPlan, setEditPlan] = useState(false);
  const [tab, setTab] = useState<TabKey>('summary');
  const [publishOpen, setPublishOpen] = useState(false);
  const [republishing, setRepublishing] = useState(false);
  const [prepBusy, setPrepBusy] = useState<string | null>(null);
  const [dupBusy, setDupBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [exp, setExp] = useState<{ busy: boolean; job: Job | null; info: DownloadInfo | null; sha: string; error: ApiError | null }>({ busy: false, job: null, info: null, sha: '', error: null });

  const status = EVENT_STATUS[event.status] || { label: event.status, tone: 'gray' };
  const isPublishedOnce = event.published_version !== null && event.published_version !== undefined;

  const setRevision = (r: Revision) => {
    st.setData((prev) => {
      if (!prev) return prev as never;
      const meta = { id: r.id, no: r.no, source: r.source, engine_label: r.engine_label, model: r.model, note: r.note, created_at: r.created_at, ok: r.validation.ok };
      const others = prev.revisions.filter((x) => x.no !== r.no);
      return { ...prev, revision: r, revisions: [meta, ...others].sort((a, b) => b.no - a.no) };
    });
  };

  const savePlan = async (p: Plan, note: string) => {
    const r = await api.savePlan(event.id, p, note);
    setRevision(r);
    if (r.validation.ok) toast.ok(`已保存为第 ${r.no} 版`);
    else {
      toast.push('warn', `已保存第 ${r.no} 版，但有 ${r.validation.errors.length} 项校验未通过，见「可执行性校验」`);
      setTimeout(() => document.getElementById('plan-checks-title')?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 100);
    }
    return r;
  };

  const togglePrep = async (id: string, done: boolean) => {
    setPrepBusy(id);
    try {
      setRevision(await api.togglePrep(event.id, id, done));
    } catch (e) {
      toast.err(e, '更新准备事项');
    } finally {
      setPrepBusy(null);
    }
  };

  const onGenerated = (j: Job) => {
    setGenOpen(false);
    if (isNew) setParams({}, { replace: true });
    st.reload();
    const no = j.result?.revision?.no;
    toast.ok(no ? `策划案第 ${no} 版已生成` : '策划案已生成');
  };

  const doExport = async () => {
    setExp({ busy: true, job: null, info: null, sha: '', error: null });
    try {
      const { material, info } = await exportAndDownload(() => api.exportPlanPdf(event.id), (j) => setExp((s) => ({ ...s, job: j })));
      setExp({ busy: false, job: null, info, sha: material.sha256, error: null });
    } catch (e) {
      setExp({ busy: false, job: null, info: null, sha: '', error: toApiError(e) });
    }
  };

  const doPublish = async () => {
    const r = await api.publish(event.id);
    setEvent(r.event);
    toast.ok(`已发布第 ${r.event.published_version ?? ''} 版：作废旧提醒 ${r.superseded} 条，新排程 ${r.scheduled} 条`);
    if (r.materials_job) {
      waitJob(r.materials_job.id, undefined, undefined, 120000)
        .then(() => toast.ok('海报与二维码已按发布版本重新生成'))
        .catch((e) => toast.err(e, '海报重新生成'));
    }
  };

  const duplicate = async () => {
    setDupBusy(true);
    try {
      const ev = await api.duplicateEvent(event.id);
      toast.ok('已复制为新活动（草稿），可修改主题与时间后重新生成');
      navigate(`/manage/${ev.id}/plan?new=1`);
    } catch (e) {
      toast.err(e, '复制活动');
    } finally {
      setDupBusy(false);
    }
  };

  const updateEvent = async (patch: Partial<EventInput>) => {
    const ev = await api.updateEvent(event.id, patch);
    setEvent(ev);
    setEditEvent(false);
    if (ev.needs_republish && isPublishedOnce) toast.push('warn', '时间/地点已修改：需重新发布，旧版提醒将作废');
    else toast.ok('活动信息已更新');
  };

  const prepDone = plan ? plan.prep.filter((p) => p.done).length : 0;
  const owner = event.owners?.[0] || '—';

  return (
    <div>
      <Hero
        art={heroArt}
        status={{ label: status.label, tone: status.tone, testId: 'event-status' }}
        title={shortTitle(event.title)}
        subtitle={subtitleOf(event.title, event.subtitle)}
        actions={
          <>
            <Button size="sm" icon="edit" onClick={() => setEditEvent(true)} data-testid="edit-event">
              编辑基本信息
            </Button>
            {event.status === 'draft' || event.needs_republish ? (
              <Button size="sm" variant="primary" icon="send" onClick={() => setPublishOpen(true)} data-testid="publish-btn">
                {isPublishedOnce ? '重新发布' : '发布活动'}
              </Button>
            ) : (
              <a className="btn btn--sm btn--outline" href={`/events/${event.slug}/register`} target="_blank" rel="noreferrer">
                <Icon name="eye" size={16} /> 公开报名页
              </a>
            )}
            <Button size="sm" icon="copy" busy={dupBusy} onClick={duplicate} data-testid="duplicate-event">
              复制为新活动
            </Button>
          </>
        }
      />

      {event.needs_republish && isPublishedOnce ? (
        <div className="banner banner--orange mt-16" role="alert" data-testid="republish-banner">
          <Icon name="alert" size={20} />
          <div className="banner__body">
            <div className="banner__title">时间/地点已修改：需重新发布，旧版提醒将作废</div>
            <div>
              已修改：{(event.pending_changes || []).map((k) => CHANGE_LABEL[k] || k).join('、') || '活动信息'}。公开报名页、海报二维码与提醒仍是第 {event.published_version} 版，重新发布后同步更新。
            </div>
          </div>
          <Button
            variant="primary"
            size="sm"
            icon="send"
            busy={republishing}
            onClick={async () => {
              setRepublishing(true);
              try {
                await doPublish();
                await reloadEvent();
              } catch (e) {
                toast.err(e, '重新发布');
              } finally {
                setRepublishing(false);
              }
            }}
            data-testid="republish-btn"
          >
            重新发布
          </Button>
        </div>
      ) : null}

      {isNew && !plan && !st.loading ? (
        <div className="banner mt-16" role="status">
          <Icon name="sparkle" size={20} />
          <div className="banner__body">活动已创建。下一步：生成策划案（规则引擎可离线使用），之后可制作宣传素材并发布报名。</div>
          <Button variant="primary" size="sm" onClick={() => setGenOpen(true)}>
            生成策划案
          </Button>
        </div>
      ) : null}

      {st.error ? (
        <div className="mt-16">
          <ErrorBanner error={st.error} onRetry={st.reload} title="策划案加载失败" />
        </div>
      ) : null}

      <div className="plan-grid">
        <section className="card" aria-labelledby="plan-title">
          <div className="card__head">
            <h2 className="card__title" id="plan-title">
              策划案
            </h2>
            <span className="saved" aria-live="polite">
              <Icon name="cloudCheck" size={20} />
              {rev ? `已保存 · 第 ${rev.no} 版` : st.loading ? '加载中…' : '尚未生成'}
            </span>
          </div>
          <div className="plan-fields">
            <div className="fbox-row">
              <span className="fbox-label">
                <Icon name="tag" size={20} /> 活动主题
              </span>
              <div className="fbox">
                <span className="fbox__text" title={event.title}>
                  {event.title}
                </span>
                <Button size="sm" variant="ghost" icon="refresh" onClick={() => setGenOpen(true)} data-testid="plan-generate">
                  {plan ? '重新生成' : '生成'}
                </Button>
              </div>
            </div>
            <div className="fbox-row fbox-row--pair">
              <span className="fbox-label">
                <Icon name="calendar" size={20} /> 时间
              </span>
              <div className="fbox">
                <span className="fbox__text" data-testid="plan-time">
                  {fmtRange(event.start_at, event.end_at, event.timezone)}
                </span>
              </div>
              <span className="fbox-label">
                <Icon name="user" size={20} /> 负责人
              </span>
              <div className="fbox">
                <Avatar name={owner} size={30} />
                <span className="fbox__text" title={(event.owners || []).join('、')}>
                  {owner}
                  {event.owners.length > 1 ? <span className="muted"> 等 {event.owners.length} 人</span> : null}
                </span>
              </div>
            </div>
            <div className="fbox-row fbox-row--pair">
              <span className="fbox-label">
                <Icon name="pin" size={20} /> 地点
              </span>
              <div className="fbox">
                <span className="fbox__text" title={event.location}>
                  {event.location}
                </span>
              </div>
              <span className="fbox-label">
                <Icon name="users" size={20} /> 名额
              </span>
              <div className="fbox">
                <span className="fbox__text">
                  {event.capacity} 人 · {fmtFee(event.fee_cents)}
                </span>
              </div>
            </div>
          </div>

          {st.loading && !st.data ? (
            <div className="stack mt-16">
              <Skeleton h={20} w="40%" />
              <Skeleton h={48} />
              <Skeleton h={48} />
            </div>
          ) : plan ? (
            <>
              <div className="prep-head">
                <Icon name="clipboard" size={22} />
                <span className="section-title">准备事项</span>
                <span className="prep-count">
                  {prepDone}/{plan.prep.length}
                </span>
                <Progress value={prepDone} max={plan.prep.length} label="准备事项完成度" />
              </div>
              {plan.prep.length ? (
                <div className="prep-grid" data-testid="plan-prep">
                  {plan.prep.map((p) => (
                    <label key={p.id} className={`prep-tile ${p.done ? 'prep-tile--done' : ''}`}>
                      <input type="checkbox" checked={p.done} disabled={prepBusy === p.id} onChange={(e) => togglePrep(p.id, e.target.checked)} />
                      <span className="grow">
                        <span className="truncate" style={{ display: 'block' }} title={p.title}>
                          {p.title}
                        </span>
                        {p.owner || p.due ? (
                          <span className="prep-tile__meta">
                            {p.owner}
                            {p.owner && p.due ? ' · ' : ''}
                            {p.due ? `截止 ${p.due.includes('T') ? fmtDateTime(p.due) : p.due}` : ''}
                          </span>
                        ) : null}
                      </span>
                      {prepBusy === p.id ? <span className="spinner" aria-hidden="true" /> : null}
                    </label>
                  ))}
                </div>
              ) : (
                <p className="muted">方案中没有准备事项，可在「编辑方案」中添加。</p>
              )}
            </>
          ) : !st.error ? (
            <Empty
              icon="sparkle"
              title="尚未生成策划案"
              action={
                <Button variant="primary" icon="sparkle" onClick={() => setGenOpen(true)} data-testid="plan-generate-empty">
                  生成策划案
                </Button>
              }
            >
              根据主题、时间、地点、费用、人数与预算生成含负责人、任务节点、设备、预算、雨天与安全预案的方案。
            </Empty>
          ) : null}
        </section>

        <div className="plan-right">
          <section className="card" aria-labelledby="timeline-title" data-testid="plan-timeline">
            <div className="card__head">
              <h2 className="card__title" id="timeline-title">
                执行节点
              </h2>
              <Button size="sm" variant="soft" icon="plus" onClick={() => setAdding((a) => !a)} disabled={!plan} title={plan ? '添加执行节点' : '请先生成策划案'} aria-expanded={adding}>
                添加
              </Button>
            </div>
            {adding && plan ? <AddNode owners={event.owners} onCancel={() => setAdding(false)} onAdd={async (item) => {
              const next = { ...plan, timeline: [...plan.timeline, item].sort((a, b) => a.time.localeCompare(b.time)) };
              await savePlan(next, `添加执行节点：${item.time} ${item.title}`);
              setAdding(false);
            }} /> : null}
            {plan && plan.timeline.length ? (
              <ol className="timeline">
                {plan.timeline.map((t, i) => (
                  <li key={`${t.time}-${i}`}>
                    <span className="timeline__dot" aria-hidden="true" />
                    <span className="timeline__time">{t.time}</span>
                    <span className="timeline__title">
                      <span className="truncate" style={{ display: 'block' }} title={t.title}>
                        {t.title}
                      </span>
                      {t.detail ? (
                        <span className="timeline__detail truncate" style={{ display: 'block' }} title={t.detail}>
                          {t.detail}
                        </span>
                      ) : null}
                    </span>
                    <span className="timeline__owner">
                      <Avatar name={t.owner || '?'} size={34} />
                      {t.owner}
                    </span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="muted" style={{ padding: '12px 0' }}>
                {st.loading ? '加载中…' : '生成策划案后，这里显示签到、示范、执行、收尾等时间节点。'}
              </p>
            )}
          </section>
          <div className="plan-actions">
            <Button size="lg" icon="upload" onClick={doExport} busy={exp.busy} disabled={!plan} data-testid="plan-export">
              {exp.busy ? (exp.job ? `${JOB_LABEL[exp.job.status] || '导出中'} ${Math.round(jobPct(exp.job))}%` : '导出中…') : '导出方案'}
            </Button>
            <Link className="btn btn--primary btn--lg" to={`/manage/${event.id}/materials`} data-testid="to-materials">
              制作宣传素材 <Icon name="arrowRight" size={22} />
            </Link>
          </div>
          <div aria-live="polite">
            {exp.error ? <ErrorBanner error={exp.error} onRetry={doExport} title="导出方案失败" /> : null}
            <FileMeta info={exp.info} expected={exp.sha} />
          </div>
        </div>
      </div>

      {rev ? (
        <section className="card full-plan" aria-labelledby="full-plan-title">
          <div className="card__head">
            <h2 className="card__title card__title--sm" id="full-plan-title">
              完整方案
              <span data-testid="plan-source" data-source={rev.source}>
                <Tag tone={rev.source === 'llm' ? 'blue' : rev.source === 'manual' ? 'amber' : 'teal'}>{rev.engine_label}</Tag>
              </span>
            </h2>
            <div className="row">
              <span className="card__sub">{fmtDateTime(rev.created_at)}</span>
              <Button size="sm" icon="edit" onClick={() => setEditPlan(true)} data-testid="plan-edit">
                编辑方案
              </Button>
            </div>
          </div>
          <LlmTraceLine trace={rev.llm} />
          <PlanChecks revision={rev} />
          <FullPlan
            revision={rev}
            revisions={st.data?.revisions || []}
            theme={event.theme}
            tab={tab}
            onTab={setTab}
            onRestore={async (no) => {
              try {
                const r = await api.restoreRevision(event.id, no);
                setRevision(r);
                toast.ok(`已将第 ${no} 版恢复为第 ${r.no} 版`);
              } catch (e) {
                toast.err(e, '恢复版本');
              }
            }}
          />
        </section>
      ) : null}

      <GenerateDialog open={genOpen} onClose={() => setGenOpen(false)} eventId={event.id} engines={st.data?.engines} onDone={onGenerated} />
      {plan ? <PlanEditor open={editPlan} onClose={() => setEditPlan(false)} plan={plan} owners={event.owners} onSave={savePlan} /> : null}
      <Modal open={editEvent} onClose={() => setEditEvent(false)} title="编辑活动基本信息" wide testId="edit-event-dialog">
        {isPublishedOnce ? (
          <div className="banner banner--warn" style={{ marginBottom: 14 }}>
            活动已发布。修改时间、地点等信息后需要「重新发布」，旧版提醒会作废并按新时间重新排程。
          </div>
        ) : null}
        {editEvent ? <EventForm initial={event} submitLabel="保存修改" onSubmit={updateEvent} onCancel={() => setEditEvent(false)} /> : null}
      </Modal>
      <ConfirmDialog
        open={publishOpen}
        onClose={() => setPublishOpen(false)}
        title={isPublishedOnce ? '重新发布活动' : '发布活动'}
        confirmText={isPublishedOnce ? '确认重新发布' : '确认发布'}
        testId="publish-confirm"
        onConfirm={async () => {
          await doPublish();
          await reloadEvent();
        }}
      >
        {isPublishedOnce ? (
          <p>将以当前信息发布新版本：公开报名页与海报二维码同步更新，旧版本尚未发出的提醒会作废，并按新时间重新排程「活动前一天 14:00」提醒。</p>
        ) : (
          <p>发布后公开报名页 /events/{event.slug}/register 生效，海报二维码指向该页面；报名成功后会自动排程确认通知与行前提醒。</p>
        )}
      </ConfirmDialog>
    </div>
  );
}

function AddNode({ owners, onAdd, onCancel }: { owners: string[]; onAdd: (t: { time: string; title: string; owner: string; detail: string }) => Promise<void>; onCancel: () => void }) {
  const [time, setTime] = useState('');
  const [title, setTitle] = useState('');
  const [owner, setOwner] = useState(owners[0] || '');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string>('');
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!/^\d{2}:\d{2}$/.test(time) || !title.trim()) {
      setErr('请填写时间（HH:MM）和事项');
      return;
    }
    setBusy(true);
    setErr('');
    try {
      await onAdd({ time, title: title.trim(), owner: owner.trim(), detail: '' });
    } catch (ex) {
      setErr(toApiError(ex).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="add-node" onSubmit={submit} aria-label="添加执行节点">
      <input className="input input--sm" type="time" aria-label="时间" value={time} onChange={(e) => setTime(e.target.value)} />
      <input className="input input--sm" aria-label="事项" placeholder="事项" value={title} onChange={(e) => setTitle(e.target.value)} />
      <input className="input input--sm" aria-label="负责人" list="add-node-owners" value={owner} onChange={(e) => setOwner(e.target.value)} />
      <datalist id="add-node-owners">
        {owners.map((o) => (
          <option key={o} value={o} />
        ))}
      </datalist>
      {err ? (
        <span className="field__error" role="alert" style={{ gridColumn: '1 / -1' }}>
          {err}
        </span>
      ) : null}
      <div className="add-node__actions">
        <Button size="sm" onClick={onCancel} disabled={busy}>
          取消
        </Button>
        <Button size="sm" variant="primary" type="submit" busy={busy}>
          保存节点
        </Button>
      </div>
    </form>
  );
}
