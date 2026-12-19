import { useEffect, useRef, useState } from 'react';
import { api, ApiError, blobUrl, download, STATIC_DEMO, waitJob } from '../../api/client';
import type { Job, Material } from '../../api/types';
import { Icon } from '../../components/Icon';
import { LlmTraceLine } from '../../components/Llm';
import { Brush } from '../../components/Logo';
import type { IconName } from '../../components/Icon';
import { useToast } from '../../components/Toast';
import { Button, Empty, ErrorBanner, FileMeta, Menu, Skeleton } from '../../components/ui';
import { useEventCtx } from '../../lib/context';
import { fmtBytes, fmtDateTime, fmtFee, fmtRange, shortHash } from '../../lib/format';
import { copyText, toApiError, useInterval, useLoad } from '../../lib/hooks';
import { JOB_LABEL, jobPct } from '../../lib/jobs';
import type { DownloadInfo } from '../../lib/jobs';

type Channel = 'wechat' | 'moments';

export function MaterialsPage() {
  const { event } = useEventCtx();
  const toast = useToast();
  const st = useLoad(() => api.getMaterials(event.id), [event.id, event.schedule_version, event.published_version]);
  const data = st.data;
  const [channel, setChannel] = useState<Channel>('wechat');
  const [draft, setDraft] = useState<Record<Channel, string>>({ wechat: '', moments: '' });
  const [saving, setSaving] = useState(false);
  const [gen, setGen] = useState<{ busy: boolean; job: Job | null; error: ApiError | null }>({ busy: false, job: null, error: null });
  const [dl, setDl] = useState<{ info: DownloadInfo | null; sha: string; error: ApiError | null; busy: string }>({ info: null, sha: '', error: null, busy: '' });
  const taRef = useRef<HTMLTextAreaElement>(null);
  const [editing, setEditing] = useState(false);
  const llmSt = useLoad(() => api.llmStatus(), []);
  const [ai, setAi] = useState<{ busy: boolean; job: Job | null; error: ApiError | null }>({ busy: false, job: null, error: null });

  useEffect(() => {
    if (data) setDraft({ wechat: data.copy.wechat || '', moments: data.copy.moments || '' });
  }, [data]);

  const saved = data ? data.copy[channel] || '' : '';
  const dirty = !!data && draft[channel] !== saved;
  const poster = data?.items.find((m) => m.kind === 'poster_png') || null;
  const posterPdf = data?.items.find((m) => m.kind === 'poster_pdf') || null;
  const qr = data?.items.find((m) => m.kind === 'qr_png') || null;
  const registerUrl = data?.register_url || event.register_url;
  // Server `stale` is true both when the poster is outdated and when none exists yet; only the first is "old version".
  const stale = !!data && (data.stale || !!poster?.stale);
  const outdated = stale && !!poster;
  // After a (re)publish the server regenerates poster/QR in the background: refresh until fresh.
  const [pollUntil, setPollUntil] = useState(() => Date.now() + 60000);
  useEffect(() => setPollUntil(Date.now() + 60000), [event.schedule_version, event.published_version]);
  // Published but the poster still shows the previous schedule: the background regeneration
  // is pending. Don't offer the outdated files for download during that window.
  const bgFailed = data?.last_job?.status === 'failed' ? data.last_job : null;
  const regenerating = stale && !bgFailed && !event.needs_republish && event.status !== 'draft' && Date.now() < pollUntil;
  useInterval(() => {
    if (Date.now() < pollUntil && !gen.busy) st.reload();
  }, stale && !bgFailed && !event.needs_republish ? 3000 : null);
  // publishing (model configured) also queues a model copy job that rewrites copy + poster banner line
  const autoCopy = data?.copy_job && !ai.busy ? data.copy_job : null;
  const autoCopyRunning = !!autoCopy && (autoCopy.status === 'queued' || autoCopy.status === 'running');
  useInterval(() => {
    if (!gen.busy) st.reload();
  }, autoCopyRunning ? 3000 : null);
  const posterSource = poster?.meta?.poster_copy;

  const insert = (text: string) => {
    const ta = taRef.current;
    const cur = draft[channel];
    const at = ta ? ta.selectionStart : cur.length;
    const next = cur.slice(0, at) + text + cur.slice(ta ? ta.selectionEnd : at);
    setDraft((d) => ({ ...d, [channel]: next }));
    requestAnimationFrame(() => {
      if (ta) {
        ta.focus();
        ta.selectionStart = ta.selectionEnd = at + text.length;
      }
    });
  };

  const save = async () => {
    setSaving(true);
    try {
      const r = await api.saveCopy(event.id, channel, draft[channel]);
      st.setData(r);
      toast.ok(`${channel === 'wechat' ? '公众号' : '朋友圈'}文案已保存`);
    } catch (e) {
      toast.err(e, '保存文案');
    } finally {
      setSaving(false);
    }
  };

  const aiCopy = async () => {
    if (dirty && !window.confirm('当前文案有未保存的修改，模型生成会覆盖页面上的草稿。继续？')) return;
    setAi({ busy: true, job: null, error: null });
    try {
      const j0 = await api.generateCopy(event.id);
      setAi((a) => ({ ...a, job: j0 }));
      await waitJob(j0.id, (jj) => setAi((a) => ({ ...a, job: jj })), undefined, 150000);
      st.reload();
      setEditing(false);
      toast.ok('模型文案已生成并通过一致性核对');
      setAi({ busy: false, job: null, error: null });
    } catch (e) {
      setAi({ busy: false, job: null, error: toApiError(e) });
    }
  };

  const regenerate = async () => {
    if (dirty && !window.confirm('当前文案有未保存的修改，重新生成会覆盖页面上的草稿。继续？')) return;
    setGen({ busy: true, job: null, error: null });
    try {
      const j0 = await api.generateMaterials(event.id);
      setGen((g) => ({ ...g, job: j0 }));
      if (j0.status !== 'succeeded') await waitJob(j0.id, (j) => setGen((g) => ({ ...g, job: j })), undefined, 120000);
      setGen({ busy: false, job: null, error: null });
      st.reload();
      toast.ok('文案与海报已重新生成');
    } catch (e) {
      setGen({ busy: false, job: null, error: toApiError(e) });
    }
  };

  const doDownload = async (m: Material) => {
    setDl({ info: null, sha: '', error: null, busy: m.kind });
    try {
      const info = await download(m.download_url, m.filename);
      setDl({ info, sha: m.sha256, error: null, busy: '' });
    } catch (e) {
      setDl({ info: null, sha: '', error: toApiError(e), busy: '' });
    }
  };

  const copy = async (text: string, what: string) => {
    if (await copyText(text)) toast.ok(`${what}已复制`);
    else toast.push('err', `${what}复制失败，请手动选择复制`);
  };

  if (st.error && !data) {
    return <ErrorBanner error={st.error} onRetry={st.reload} title="宣传素材加载失败" />;
  }

  return (
    <div className="mat-grid">
      <section className="card" aria-labelledby="copy-title">
        <div className="card__head">
          <h1 className="card__title" id="copy-title">
            宣传文案
          </h1>
          <Button variant="ghost" icon="copy" onClick={() => copy(draft[channel], '文案')} disabled={!draft[channel]} data-testid="materials-copy-btn">
            复制文案
          </Button>
        </div>
        <div className="segmented" role="tablist" aria-label="发布渠道">
          {(['wechat', 'moments'] as Channel[]).map((c) => (
            <button key={c} type="button" role="tab" aria-selected={channel === c} onClick={() => setChannel(c)} data-testid={`copy-tab-${c}`}>
              <Icon name={c === 'wechat' ? 'wechat' : 'aperture'} size={22} />
              {c === 'wechat' ? '公众号' : '朋友圈'}
            </button>
          ))}
        </div>
        <div className="editor">
          <div className="editor__bar" role="toolbar" aria-label="文案工具">
            <Button size="sm" variant={editing ? 'soft' : 'ghost'} icon={editing ? 'eye' : 'edit'} onClick={() => setEditing((x) => !x)} disabled={!data} aria-pressed={editing} data-testid="copy-edit-toggle">
              {editing ? '预览' : '编辑文案'}
            </Button>
            {editing ? (
              <>
                <Button size="sm" variant="ghost" icon="link" onClick={() => insert(registerUrl)}>
                  插入报名链接
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  icon="calendar"
                  onClick={() => insert(`\n时间：${fmtRange(event.start_at, event.end_at, event.timezone)}\n地点：${event.location}\n${event.checkin_time ? `${event.checkin_time} 签到 · ` : ''}${fmtFee(event.fee_cents)} · 限${event.capacity}人\n`)}
                >
                  插入活动信息
                </Button>
                <Button size="sm" variant="ghost" icon="undo" disabled={!dirty} onClick={() => setDraft((d) => ({ ...d, [channel]: saved }))}>
                  撤销修改
                </Button>
              </>
            ) : null}
            {dirty || editing ? (
              <Button size="sm" variant="primary" icon="check" disabled={!dirty} busy={saving} onClick={save} data-testid="copy-save">
                保存文案
              </Button>
            ) : null}
            <span className="editor__count" aria-live="polite">
              {draft[channel].length} 字{dirty ? ' · 未保存' : data?.copy.edited ? ' · 已人工修改' : ''}
            </span>
          </div>
          <div className="editor__body" data-testid="materials-copy">
            {st.loading && !data ? (
              <div className="stack">
                <Skeleton h={44} w="60%" />
                <Skeleton h={18} />
                <Skeleton h={18} w="85%" />
                <Skeleton h={18} w="70%" />
              </div>
            ) : editing ? (
              <textarea
                ref={taRef}
                aria-label={`${channel === 'wechat' ? '公众号' : '朋友圈'}文案`}
                value={draft[channel]}
                rows={channel === 'wechat' ? 16 : 7}
                onChange={(e) => setDraft((d) => ({ ...d, [channel]: e.target.value }))}
                placeholder="尚无文案，点击下方「重新生成」"
                data-testid="copy-text"
              />
            ) : draft[channel] ? (
              <CopyPreview text={draft[channel]} />
            ) : (
              <Empty icon="file" title="尚无文案">
                点击下方「重新生成」，或切到「编辑文案」手写。
              </Empty>
            )}
          </div>
        </div>
        {data ? (
          <div className="mt-8">
            <p className="field__hint" data-testid="copy-source" data-engine={data.copy.engine || 'rules'}>
              来源：{data.copy.engine === 'llm' ? <span className="ai-badge">AI 生成</span> : null} {data.copy.source}
              {data.copy.edited ? '（已人工修改）' : ''} · 预览按文案文本排版；时间、地点等以活动数据为准，与海报、报名页一致。
            </p>
            {data.copy.engine === 'llm' ? <LlmTraceLine trace={data.copy.llm} /> : null}
          </div>
        ) : null}
        <div aria-live="polite">
          {autoCopyRunning ? (
            <div className="banner banner--ok mt-8" data-testid="copy-auto-running">
              <span className="spinner" aria-hidden="true" />
              <div className="banner__body">大模型正在按当前活动信息改写文案和海报标语（{autoCopy!.auto === 'publish' ? '发布后自动触发' : '自动触发'}），完成后自动刷新；在此之前显示的是规则模板。</div>
            </div>
          ) : null}
          {autoCopy?.status === 'failed' && data?.copy.engine !== 'llm' && !ai.error ? (
            <div className="banner banner--warn mt-8" data-testid="copy-auto-failed">
              <Icon name="info" size={20} />
              <div className="banner__body">大模型写文案失败：{autoCopy.error?.message || '未知错误'}。当前为规则模板，可点「用模型写文案」重试。</div>
            </div>
          ) : null}
          {gen.error ? <ErrorBanner error={gen.error} onRetry={regenerate} title="重新生成失败" /> : null}
          {ai.error ? <ErrorBanner error={ai.error} onRetry={aiCopy} title="模型生成文案失败（未改动现有文案）" /> : null}
        </div>
        <div className="row mt-16" style={{ gap: 16 }}>
          <Button size="lg" icon="refresh" className="grow" onClick={regenerate} busy={gen.busy} data-testid="materials-regenerate">
            {gen.busy ? (gen.job ? `${JOB_LABEL[gen.job.status] || '生成中'} ${Math.round(jobPct(gen.job))}%` : '提交中…') : '重新生成'}
          </Button>
          <Button
            size="lg"
            icon="sparkle"
            className="grow"
            onClick={aiCopy}
            busy={ai.busy}
            disabled={!llmSt.data || llmSt.data.status === 'unconfigured' || gen.busy}
            title={llmSt.data?.status === 'unconfigured' ? '大模型未配置，只能用规则模板' : '用模型写公众号与朋友圈文案（服务端逐项核对时间、地点、费用、名额与报名链接）'}
            data-testid="copy-ai-generate"
          >
            {ai.busy ? (ai.job ? `模型生成中 ${Math.round(jobPct(ai.job))}%` : '提交中…') : '用模型写文案'}
          </Button>
          <Button size="lg" variant="primary" icon="link" className="grow" onClick={() => copy(registerUrl, '报名链接')} data-testid="copy-register-link">
            复制报名链接
          </Button>
        </div>
      </section>

      <section className="card" aria-labelledby="poster-title">
        <div className="card__head">
          <h2 className="card__title" id="poster-title">
            海报预览
            {posterSource ? (
              <span className={`tag ${posterSource.source === 'llm' ? 'tag--teal' : 'tag--amber'}`} style={{ marginLeft: 10, fontSize: 13, verticalAlign: 'middle' }} title="标题、日期、地点、费用与二维码按活动数据排版；横幅标语与插画由此来源给出" data-testid="poster-source">
                标语：{posterSource.label}
              </span>
            ) : null}
          </h2>
          <Menu
            trigger={({ open, toggle, id }) => (
              <Button variant="primary" icon="download" onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-controls={id} disabled={(!poster && !posterPdf) || regenerating} busy={!!dl.busy || regenerating} title={regenerating ? '海报正在按新版本重新生成，完成后可下载' : undefined} data-testid="download-poster">
                {regenerating ? '重新生成中' : '下载海报'}
              </Button>
            )}
          >
            {(close) => (
              <>
                <div className="menu__note">下载的文件带服务端登记的 sha256，可核对一致性</div>
                {poster ? (
                  <button
                    type="button"
                    role="menuitem"
                    data-testid="download-png"
                    onClick={() => {
                      close();
                      doDownload(poster);
                    }}
                  >
                    <Icon name="image" size={18} /> PNG 图片 · {fmtBytes(poster.size)}
                  </button>
                ) : null}
                {posterPdf ? (
                  <button
                    type="button"
                    role="menuitem"
                    data-testid="download-pdf"
                    onClick={() => {
                      close();
                      doDownload(posterPdf);
                    }}
                  >
                    <Icon name="printer" size={18} /> PDF 打印版 · {fmtBytes(posterPdf.size)}
                  </button>
                ) : null}
                {qr ? (
                  <button
                    type="button"
                    role="menuitem"
                    data-testid="download-qr"
                    onClick={() => {
                      close();
                      doDownload(qr);
                    }}
                  >
                    <Icon name="qr" size={18} /> 报名二维码 PNG
                  </button>
                ) : null}
              </>
            )}
          </Menu>
        </div>

        {bgFailed ? (
          <div className="banner banner--error" role="alert" style={{ marginBottom: 12 }} data-testid="poster-job-failed">
            <Icon name="alert" size={20} />
            <div className="banner__body">
              <div className="banner__title">海报生成未通过排版检查（{bgFailed.error?.code || '失败'}）</div>
              {bgFailed.error?.message || '后台任务失败'}。没有生成不合格的海报；请调整标题或文字后点「重新生成」。
            </div>
          </div>
        ) : null}
        {regenerating && !poster ? (
          <div className="banner" role="status" style={{ marginBottom: 12 }} data-testid="poster-pending">
            <Icon name="info" size={20} />
            <div className="banner__body">海报与二维码正在后台按活动数据生成，完成后自动显示。</div>
          </div>
        ) : null}
        {outdated ? (
          <div className="banner banner--orange" role="alert" style={{ marginBottom: 12 }} data-testid="poster-stale">
            <Icon name="alert" size={20} />
            <div className="banner__body">
              <div className="banner__title">海报基于旧版本，需重新生成/发布</div>
              活动时间或地点已变化，当前海报与二维码仍对应旧版本。
              {event.needs_republish ? '请先在「活动策划」重新发布，发布后会自动重新生成。' : regenerating ? '正在后台按新版本重新生成，完成前暂停下载旧文件，页面会自动刷新…' : '可点「重新生成」。'}
            </div>
          </div>
        ) : null}
        {event.status === 'draft' ? (
          <div className="banner banner--warn" style={{ marginBottom: 12 }}>
            <Icon name="info" size={20} />
            <div className="banner__body">活动尚未发布：二维码指向的报名页在发布后才可报名。</div>
          </div>
        ) : null}

        {st.loading && !data ? <Skeleton h={560} w="min(420px, 100%)" style={{ margin: '0 auto' }} /> : poster ? <PosterImage material={poster} /> : (
          <div className="poster-empty">
            <Empty
              icon="image"
              title={regenerating ? '海报生成中' : '尚未生成海报'}
              action={
                <Button variant="primary" icon="sparkle" onClick={regenerate} busy={gen.busy || regenerating}>
                  生成文案与海报
                </Button>
              }
            >
              海报标题、日期、地点与二维码由服务端按活动数据确定性排版。
            </Empty>
          </div>
        )}

        <div className="stack mt-16" style={{ gap: 10 }}>
          <div className="row row--wrap" style={{ fontSize: 14 }}>
            <Icon name="qr" size={18} />
            <span className="muted">二维码指向</span>
            <span className="mono truncate grow" title={registerUrl} data-testid="register-url">
              {registerUrl}
            </span>
            <a className="btn btn--sm btn--outline" href={`/events/${event.slug}/register`} target="_blank" rel="noreferrer" data-testid="view-register">
              查看报名表 <Icon name="external" size={14} />
            </a>
          </div>
          {STATIC_DEMO ? (
            <p className="muted" style={{ fontSize: 13, margin: 0 }} data-testid="static-qr-note">
              线上演示版：扫码打开的是本站的演示报名页，只展示表单，不接收报名。
            </p>
          ) : null}
          {poster ? (
            <dl className="kv" style={{ fontSize: 13 }}>
              <dt>海报文件</dt>
              <dd>
                {poster.filename} · {fmtBytes(poster.size)} · 第 {poster.schedule_version} 版日程
              </dd>
              <dt>sha256</dt>
              <dd className="mono" title={poster.sha256}>
                {shortHash(poster.sha256, 24)}
              </dd>
              <dt>生成时间</dt>
              <dd>{fmtDateTime(poster.created_at)}</dd>
            </dl>
          ) : null}
          <div aria-live="polite">
            {dl.error ? <ErrorBanner error={dl.error} title="下载失败" /> : null}
            <FileMeta info={dl.info} expected={dl.sha} />
          </div>
        </div>
      </section>
    </div>
  );
}

function PosterImage({ material }: { material: Material }) {
  const [url, setUrl] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let alive = true;
    let made: string | null = null;
    setErr(null);
    blobUrl(material.download_url)
      .then((u) => {
        made = u;
        if (alive) setUrl(u);
        else URL.revokeObjectURL(u);
      })
      .catch((e) => alive && setErr(toApiError(e)));
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [material.download_url, material.sha256, nonce]);
  if (err) return <ErrorBanner error={err} onRetry={() => setNonce((n) => n + 1)} title="海报加载失败" />;
  if (!url) return <Skeleton h={560} w="min(420px, 100%)" style={{ margin: '0 auto' }} />;
  return (
    <div className="poster-frame">
      <img src={url} alt="活动海报预览：标题、日期、地点与报名二维码" data-testid="poster-img" />
    </div>
  );
}


/** Read-only typeset preview of plain-text copy (presentation only, no data derived from it). */
function CopyPreview({ text }: { text: string }) {
  const blocks = text.split(/\n\s*\n/).map((b) => b.split('\n').filter((l) => l.trim()));
  let head: string[] = [];
  if (blocks[0] && blocks[0].length <= 2 && blocks[0].every((l) => l.length <= 24) && blocks.length > 1) head = blocks.shift() || [];
  const info = (l: string): { icon: IconName; text: string } | null => {
    if (/^时间[:：]/.test(l)) return { icon: 'calendar', text: l.replace(/^时间[:：]\s*/, '') };
    if (/^地点[:：]/.test(l)) return { icon: 'pin', text: l.replace(/^地点[:：]\s*/, '') };
    if (/签到|限\s*\d+\s*人/.test(l) && l.includes('·') && l.length <= 40) return { icon: 'ticket', text: l };
    return null;
  };
  let headlineUsed = false;
  return (
    <div className="copy-preview" data-testid="copy-preview">
      {head[0] ? <div className="editor__title">{head[0]}</div> : null}
      {head[1] ? <div className="editor__sub">{head[1]}</div> : null}
      {head.length ? <Brush width={140} /> : null}
      {blocks.map((lines, bi) => {
        const infos = lines.map(info);
        if (infos.every(Boolean)) {
          return (
            <div className="info-rows" key={bi}>
              {infos.map((x, i) => (
                <div className="info-row" key={i}>
                  <Icon name={x!.icon} size={24} />
                  <span>{x!.text}</span>
                </div>
              ))}
            </div>
          );
        }
        if (lines.some((l) => /报名/.test(l) && (/https?:\/\//.test(l) || /「活动报名」/.test(l)))) {
          return (
            <div className="cta-bubble" key={bi}>
              <Icon name="megaphone" size={26} />
              <span style={{ wordBreak: 'break-all' }}>
                {lines.map((l, i) => (
                  <span key={i} style={{ display: 'block' }}>
                    {l}
                  </span>
                ))}
              </span>
            </div>
          );
        }
        return (
          <div className="copy-para" key={bi}>
            {lines.map((l, i) => {
              if (!headlineUsed && i === 0 && /[？?！!]$/.test(l) && l.length <= 30) {
                headlineUsed = true;
                return (
                  <div className="copy-headline" key={i}>
                    {l}
                  </div>
                );
              }
              return <p key={i}>{l}</p>;
            })}
          </div>
        );
      })}
    </div>
  );
}
