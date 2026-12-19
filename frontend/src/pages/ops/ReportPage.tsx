import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError, waitJob } from '../../api/client';
import type { Job, NextAction, Report } from '../../api/types';
import summaryArt from '../../assets/illustrations/summary-hero.png';
import vinyl from '../../assets/illustrations/vinyl.png';
import { Hero } from '../../components/Hero';
import { Icon } from '../../components/Icon';
import { ReportStats, SoundBars, Wave } from '../../components/ReportBits';
import { useToast } from '../../components/Toast';
import { Avatar, Button, Empty, ErrorBanner, FileMeta, LoadFailed, Modal, Skeleton, Tag } from '../../components/ui';
import { useEventCtx } from '../../lib/context';
import { EVENT_STATUS, fmtBytes, fmtDateTime, fmtRange, shortHash, shortTitle, subtitleOf } from '../../lib/format';
import { toApiError, useLoad } from '../../lib/hooks';
import { exportAndDownload, JOB_LABEL, jobPct, MODEL_JOB_TIMEOUT_MS } from '../../lib/jobs';
import type { DownloadInfo } from '../../lib/jobs';

export function ReportPage() {
  const { event } = useEventCtx();
  const toast = useToast();
  const st = useLoad(() => api.report(event.id), [event.id]);
  const rep = st.data;
  const [editing, setEditing] = useState(false);
  const [toggling, setToggling] = useState<number | null>(null);
  const [exp, setExp] = useState<{ busy: boolean; job: Job | null; info: DownloadInfo | null; sha: string; error: ApiError | null }>({ busy: false, job: null, info: null, sha: '', error: null });
  const status = EVENT_STATUS[event.status] || { label: event.status, tone: 'gray' };
  const llmSt = useLoad(() => api.llmStatus(), []);
  const modelReady = !!llmSt.data && llmSt.data.status !== 'unconfigured';
  const [ai, setAi] = useState<{ busy: boolean; job: Job | null; error: ApiError | null }>({ busy: false, job: null, error: null });
  const autoTried = useRef<string>('');

  // the model writes the review/suggestions from aggregate numbers (no names or contacts); the server checks
  // every number against the statistics, and falls back to the labelled rules template if it cannot
  const genAi = async () => {
    setAi({ busy: true, job: null, error: null });
    try {
      const j0 = await api.generateSummary(event.id);
      const j = j0.status === 'succeeded' || j0.status === 'failed' ? j0 : await waitJob(j0.id, (x) => setAi((s) => ({ ...s, job: x })), undefined, 240000);
      if (j.status === 'failed') throw new ApiError(502, j.error?.code || 'UPSTREAM_FAILED', j.error?.message || '大模型生成小结失败', '', null);
      setAi({ busy: false, job: null, error: null });
    } catch (e) {
      setAi({ busy: false, job: null, error: toApiError(e) });
    } finally {
      st.reload();
    }
  };

  useEffect(() => {
    const src = rep?.summary_source;
    if (!rep || !src || llmSt.data?.engines?.default !== 'llm' || !modelReady) return;
    if (src.engine !== 'rules' || src.ai_error || rep.review_edited || !rep.stats.registered || ai.busy) return;
    const key = `${event.id}:${JSON.stringify(rep.stats)}`;
    if (autoTried.current === key) return; // once per set of numbers; a failure is shown, retry is manual
    autoTried.current = key;
    void genAi();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rep, llmSt.data, modelReady]);

  const save = async (review_text: string, next_actions: NextAction[]) => {
    const r = await api.saveReport(event.id, { review_text, next_actions });
    st.setData(r);
    return r;
  };

  const toggle = async (i: number, done: boolean) => {
    if (!rep) return;
    setToggling(i);
    try {
      await save(
        rep.review_text,
        rep.next_actions.map((a, j) => (j === i ? { ...a, done } : a)),
      );
    } catch (e) {
      toast.err(e, '更新调整项');
    } finally {
      setToggling(null);
    }
  };

  const exportPdf = async () => {
    setExp({ busy: true, job: null, info: null, sha: '', error: null });
    try {
      const { material, info } = await exportAndDownload(() => api.reportPdf(event.id), (j) => setExp((s) => ({ ...s, job: j })), undefined, MODEL_JOB_TIMEOUT_MS);
      setExp({ busy: false, job: null, info, sha: material.sha256, error: null });
      st.reload();
    } catch (e) {
      setExp({ busy: false, job: null, info: null, sha: '', error: toApiError(e) });
    }
  };

  if (st.error && !rep) return <LoadFailed error={st.error} onRetry={st.reload} />;

  return (
    <div>
      <div className="page-head" style={{ paddingBottom: 12 }}>
        <h1 className="page-title" style={{ fontWeight: 700 }}>
          活动小结
        </h1>
        <div className="page-head__actions">
          <Button size="lg" icon="edit" onClick={() => setEditing(true)} disabled={!rep} data-testid="report-edit">
            编辑小结
          </Button>
          <Button size="lg" variant="primary" icon="download" onClick={exportPdf} busy={exp.busy} disabled={!rep} data-testid="report-pdf">
            {exp.busy ? (exp.job ? `${JOB_LABEL[exp.job.status] || '导出中'} ${Math.round(jobPct(exp.job))}%` : '导出中…') : '导出 PDF'}
          </Button>
        </div>
      </div>
      <div aria-live="polite">
        {exp.error ? <ErrorBanner error={exp.error} onRetry={exportPdf} title="导出 PDF 失败" /> : null}
        {exp.info ? (
          <div style={{ marginBottom: 12 }}>
            <FileMeta info={exp.info} expected={exp.sha} />
          </div>
        ) : null}
      </div>

      <Hero
        art={summaryArt}
        compact
        status={{ label: status.label, tone: event.status === 'ended' ? 'orange' : status.tone, testId: 'report-status' }}
        title={shortTitle(event.title)}
        subtitle={subtitleOf(event.title, event.subtitle)}
        meta={
          <>
            {fmtRange(event.start_at, event.end_at, event.timezone)} · {event.location}
          </>
        }
      />
      {event.status !== 'ended' ? (
        <div className="banner banner--warn mt-16">
          <Icon name="info" size={20} />
          <div className="banner__body">活动尚未结束，以下为实时统计；活动结束后数字即为最终小结。</div>
        </div>
      ) : null}

      {rep ? <ReportStats stats={rep.stats} /> : <Skeleton h={120} style={{ marginTop: 16 }} />}

      <div className="report-grid">
        <section className="card" aria-labelledby="sound-title">
          <div className="card__head">
            <h2 className="card__title card__title--sm" style={{ fontSize: 24 }} id="sound-title">
              声音档案
            </h2>
            <span className="card__sub" style={{ fontSize: 16 }}>
              共 <span data-testid="report-sounds">{rep ? rep.stats.sounds.total : '…'}</span> 段
            </span>
          </div>
          {rep ? <SoundBars sounds={rep.stats.sounds} /> : <Skeleton h={100} />}
          <div className="player">
            <img className="player__disc" src={vinyl} alt="" />
            <div className="grow">
              <div className="player__title">
                街巷声音归档
                <span className="muted" style={{ fontWeight: 400, marginLeft: 8, fontSize: 15 }}>
                  {rep ? `${rep.stats.sounds.total} 段 · ${rep.stats.sounds.by_category.length} 类` : ''}
                </span>
              </div>
              <Wave />
            </div>
            <Link className="btn btn--soft" to={`/manage/${event.id}/checkin`}>
              管理归档 <Icon name="arrowRight" size={16} />
            </Link>
          </div>
        </section>

        <section className="card" aria-labelledby="review-title">
          <div className="row row--between row--wrap" style={{ gap: 8 }}>
            <h2 className="card__title card__title--sm" style={{ fontSize: 24 }} id="review-title">
              现场回顾
            </h2>
            <span className="row" style={{ gap: 8 }}>
              {rep ? (
                <Tag tone={rep.review_edited ? 'blue' : rep.summary_source.engine === 'llm' ? 'teal' : 'amber'} title={rep.summary_source.engine === 'llm' ? '数字已由服务端逐项核对统计' : '离线模板，只复述统计数字'}>
                  <span data-testid="report-source">{rep.review_edited ? '组织者编辑' : rep.summary_source.label}</span>
                </Tag>
              ) : null}
              {modelReady ? (
                <Button size="sm" icon="sparkle" onClick={genAi} busy={ai.busy} data-testid="report-ai">
                  {ai.busy ? (ai.job ? `${JOB_LABEL[ai.job.status] || '生成中'}…` : '大模型生成中…') : rep?.summary_source.engine === 'llm' ? 'AI 重新生成' : 'AI 生成小结'}
                </Button>
              ) : null}
            </span>
          </div>
          <div aria-live="polite">
            {ai.error ? <div className="mt-8"><ErrorBanner error={ai.error} onRetry={genAi} title="大模型生成小结失败，当前显示规则模板" /></div> : null}
            {!ai.error && rep?.summary_source.ai_error ? (
              <div className="banner banner--warn mt-8" data-testid="report-ai-error">
                <Icon name="info" size={20} />
                <div className="banner__body">大模型生成失败：{rep.summary_source.ai_error}。当前为规则模板，可点「AI 生成小结」重试。</div>
              </div>
            ) : null}
            {rep?.summary_source.stale_ai && !ai.busy ? <p className="muted mt-8" style={{ fontSize: 13.5 }}>统计数字已变化，原 AI 小结已失效，显示规则模板。</p> : null}
          </div>
          <p className="mt-12" style={{ whiteSpace: 'pre-wrap', fontSize: 16, lineHeight: 1.85 }} data-testid="report-review">
            {rep ? rep.review_text || <span className="muted">尚未填写现场回顾，点击右上角「编辑小结」补充。</span> : '…'}
          </p>
          <hr style={{ border: 0, borderTop: '1px solid var(--line)', margin: '20px 0' }} />
          <h2 className="card__title card__title--sm" style={{ fontSize: 24, marginBottom: 14 }}>
            下次调整
          </h2>
          {rep && rep.next_actions.length ? (
            <div className="next-list">
              {rep.next_actions.map((a, i) => (
                <label key={i} className={`next-item ${a.done ? 'next-item--done' : ''}`}>
                  <input type="checkbox" checked={a.done} disabled={toggling === i} onChange={(e) => toggle(i, e.target.checked)} />
                  <span className="next-item__text">{a.text}</span>
                  {a.owner ? (
                    <span className="next-item__owner">
                      <Avatar name={a.owner} size={34} />
                      {a.owner}
                    </span>
                  ) : null}
                </label>
              ))}
            </div>
          ) : rep ? (
            <p className="muted">暂无调整项，可在「编辑小结」中添加。</p>
          ) : null}
          {rep && rep.suggestions.length ? (
            <div className="mt-24">
              <div className="section-title" style={{ fontSize: 18, marginBottom: 10 }}>
                {rep.summary_source.engine === 'llm' ? (
                  <>
                    <Icon name="sparkle" size={20} /> AI 改进建议
                  </>
                ) : (
                  '改进建议（规则模板）'
                )}
              </div>
              <div className="stack" style={{ gap: 8 }} data-testid="report-suggestions">
                {rep.suggestions.map((s, i) => (
                  <div className="suggest" key={i}>
                    <div>{s.text}</div>
                    <div className="suggest__basis">依据：{s.basis}</div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      </div>

      <div className="row row--wrap mt-16" style={{ justifyContent: 'space-between' }}>
        <Link className="link-btn" to={`/manage/${event.id}/registrations`}>
          <Icon name="arrowLeft" size={16} /> 返回报名管理
        </Link>
        <span className="row row--wrap" style={{ fontSize: 13.5 }}>
          {rep?.pdf ? (
            <span className="muted">
              最近导出：{rep.pdf.filename} · {fmtBytes(rep.pdf.size)} · sha256 {shortHash(rep.pdf.sha256)} · {fmtDateTime(rep.pdf.created_at)}
            </span>
          ) : null}
          {rep ? <span className="muted">统计生成于 {fmtDateTime(rep.generated_at)}</span> : null}
          <a className="link-btn" href={`/events/${event.slug}/summary`} target="_blank" rel="noreferrer">
            公开小结页（不含个人信息） <Icon name="external" size={14} />
          </a>
        </span>
      </div>

      {rep ? <EditReport open={editing} onClose={() => setEditing(false)} report={rep} onSave={save} /> : null}
    </div>
  );
}

function EditReport({ open, onClose, report, onSave }: { open: boolean; onClose: () => void; report: Report; onSave: (t: string, a: NextAction[]) => Promise<Report> }) {
  const [text, setText] = useState(report.review_text);
  const [actions, setActions] = useState<NextAction[]>(report.next_actions);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  useEffect(() => {
    if (open) {
      setText(report.review_text);
      setActions(report.next_actions.map((a) => ({ ...a })));
      setErr(null);
    }
  }, [open, report]);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await onSave(
        text.trim(),
        actions.filter((a) => a.text.trim()).map((a) => ({ ...a, text: a.text.trim(), owner: a.owner.trim() })),
      );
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
      onClose={() => !busy && onClose()}
      title="编辑小结"
      wide
      testId="report-editor"
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            取消
          </Button>
          <Button variant="primary" busy={busy} onClick={save} data-testid="report-save">
            保存小结
          </Button>
        </>
      }
    >
      <div className="stack">
        <p className="field__hint">报名、签到、到场率、提醒与声音数量由系统根据签到和发送记录自动计算，不能手工修改。</p>
        <label className="field">
          <span className="field__label">现场回顾</span>
          <textarea className="textarea" rows={5} value={text} onChange={(e) => setText(e.target.value)} data-testid="report-review-input" />
        </label>
        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="field__label" style={{ marginBottom: 6 }}>
            下次调整
          </legend>
          <div className="edit-rows">
            {actions.map((a, i) => (
              <div key={i} className="edit-row" style={{ gridTemplateColumns: 'minmax(0,1fr) 120px 80px 40px' }}>
                <input className="input input--sm" aria-label={`调整项 ${i + 1}`} value={a.text} placeholder="调整内容" onChange={(e) => setActions((xs) => xs.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
                <input className="input input--sm" aria-label={`调整项 ${i + 1} 负责人`} value={a.owner} placeholder="负责人" onChange={(e) => setActions((xs) => xs.map((x, j) => (j === i ? { ...x, owner: e.target.value } : x)))} />
                <label className="checkbox" style={{ alignItems: 'center' }}>
                  <input type="checkbox" checked={a.done} onChange={(e) => setActions((xs) => xs.map((x, j) => (j === i ? { ...x, done: e.target.checked } : x)))} />
                  完成
                </label>
                <button type="button" className="icon-btn" aria-label={`删除调整项 ${i + 1}`} onClick={() => setActions((xs) => xs.filter((_, j) => j !== i))}>
                  <Icon name="trash" size={17} />
                </button>
              </div>
            ))}
            <div>
              <Button size="sm" variant="soft" icon="plus" onClick={() => setActions((xs) => [...xs, { text: '', owner: '', done: false }])}>
                添加调整项
              </Button>
            </div>
          </div>
        </fieldset>
        {err ? <ErrorBanner error={err} title="保存失败" /> : null}
        {!actions.length && !text ? <Empty icon="edit" title="写下现场回顾与下次调整" /> : null}
      </div>
    </Modal>
  );
}
