import { Fragment, useMemo, useRef, useState } from 'react';
import { api, API_BASE, ApiError, download } from '../../api/client';
import type { CaseResult, CaseVerdict, DemoSession, JudgeCase, JudgeRun } from '../../api/types';
import { Icon } from '../../components/Icon';
import { useToast } from '../../components/Toast';
import { Button, ErrorBanner, Skeleton, Tag } from '../../components/ui';
import { fmtMs, fmtStamp, shortHash } from '../../lib/format';
import { apiPath, copyText, toApiError } from '../../lib/hooks';
import { MANUAL_KEY, readManual } from './useDemo';
import type { ManualVerdict } from './useDemo';

const VERDICT: Record<CaseVerdict, { label: string; tone: 'teal' | 'red' | 'amber' | 'blue' | undefined }> = {
  pass: { label: '通过', tone: 'teal' },
  fail: { label: '失败', tone: 'red' },
  blocked: { label: '阻塞', tone: 'amber' },
  manual: { label: '需人工复核', tone: 'blue' },
  untested: { label: '未测', tone: undefined },
};
const EVIDENCE: Record<string, string> = { real: '真实执行（本地服务）', 'local-sink': '本地收件器回执', sandbox: '沙箱' };

function pretty(v: unknown): string {
  if (typeof v === 'string') {
    try {
      return JSON.stringify(JSON.parse(v), null, 2);
    } catch {
      return v;
    }
  }
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
}

type Entry = { result: CaseResult; runId: string };

export function CasesPanel({ demo, cases, loading, error, onRetry }: { demo: DemoSession | null; cases: JudgeCase[]; loading: boolean; error: ApiError | null; onRetry: () => void }) {
  const toast = useToast();
  const [tag, setTag] = useState('');
  const [verdictF, setVerdictF] = useState('');
  const [results, setResults] = useState<Record<string, Entry>>({});
  const [running, setRunning] = useState<Set<string>>(new Set());
  const [runErr, setRunErr] = useState<Record<string, ApiError>>({});
  const [batch, setBatch] = useState<{ run: JudgeRun | null; total: number } | null>(null);
  const [lastRun, setLastRun] = useState<string | null>(null);
  const [manual, setManual] = useState<Record<string, ManualVerdict>>(() => readManual());
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [imp, setImp] = useState<{ busy: boolean; res: { kind: string; rows: number; accepted: boolean; message: string } | null; err: ApiError | null }>({ busy: false, res: null, err: null });
  const fileRef = useRef<HTMLInputElement>(null);

  const tags = useMemo(() => [...new Set(cases.map((c) => c.tag))], [cases]);
  const verdictOf = (c: JudgeCase): CaseVerdict => results[c.id]?.result.verdict || 'untested';
  const shown = cases.filter((c) => (!tag || c.tag === tag) && (!verdictF || verdictOf(c) === verdictF));

  const saveManual = (id: string, v: ManualVerdict | null) => {
    setManual((m) => {
      const next = { ...m };
      if (v) next[id] = v;
      else delete next[id];
      localStorage.setItem(MANUAL_KEY, JSON.stringify(next));
      return next;
    });
  };

  const poll = async (run0: JudgeRun, onTick?: (r: JudgeRun) => void): Promise<JudgeRun> => {
    let run = run0;
    const t0 = Date.now();
    while (run.status === 'queued' || run.status === 'running') {
      if (Date.now() - t0 > 10 * 60 * 1000) throw new ApiError(0, 'TIMEOUT', '用例执行超过 10 分钟，已停止等待（服务端可能仍在运行）', '');
      await new Promise((r) => setTimeout(r, 1000));
      run = await api.getRun(run.id);
      onTick?.(run);
      merge(run);
    }
    return run;
  };

  const merge = (run: JudgeRun) => {
    if (!run.results?.length) return;
    setResults((prev) => {
      const next = { ...prev };
      for (const r of run.results) next[r.case_id] = { result: r, runId: run.id };
      return next;
    });
  };

  const execute = async (ids: string[], isBatch: boolean) => {
    if (!demo) return;
    setRunning((s) => new Set([...s, ...ids]));
    setRunErr((e) => {
      const n = { ...e };
      ids.forEach((i) => delete n[i]);
      return n;
    });
    if (isBatch) setBatch({ run: null, total: ids.length });
    try {
      const run0 = await api.runCases(demo.demo_id, ids);
      setLastRun(run0.id);
      if (isBatch) setBatch({ run: run0, total: ids.length });
      merge(run0);
      const run = await poll(run0, isBatch ? (r) => setBatch({ run: r, total: ids.length }) : undefined);
      if (run.status !== 'succeeded') toast.push('warn', `执行 ${run.id} 结束状态：${run.status}`);
    } catch (e) {
      const ae = toApiError(e);
      setRunErr((m) => {
        const n = { ...m };
        ids.forEach((i) => (n[i] = ae));
        return n;
      });
      toast.err(ae, '执行用例');
    } finally {
      setRunning((s) => {
        const n = new Set(s);
        ids.forEach((i) => n.delete(i));
        return n;
      });
      if (isBatch) setBatch(null);
    }
  };

  const doImport = async () => {
    const f = fileRef.current?.files?.[0];
    if (!demo || !f) {
      setImp({ busy: false, res: null, err: new ApiError(0, 'VALIDATION', '请选择 .csv 或 .json 文件', '') });
      return;
    }
    setImp({ busy: true, res: null, err: null });
    try {
      const res = await api.importMaterial(demo.demo_id, f);
      setImp({ busy: false, res, err: null });
    } catch (e) {
      setImp({ busy: false, res: null, err: toApiError(e) });
    }
  };

  const automatable = cases.filter((c) => c.automatable).map((c) => c.id);

  return (
    <section id="cases" className="jsection" aria-labelledby="cases-title">
      <div className="jsection__head">
        <h2 id="cases-title">逐题实测</h2>
        <p className="muted">每题先在隔离副本中独立执行、记录原始观测，再由核验规则给出判定；评审答案不参与业务计算。需要人工判断的项目不会自动通过。</p>
      </div>
      <div className="banner banner--warn" role="note">
        <Icon name="info" size={20} />
        <div className="banner__body">
          <b>示例分不是老师打分：表中判定为自动核验结果，仅供对照。</b>人工复核结论只保存在本浏览器，用于老师自己记录。
        </div>
      </div>

      <div className="card mt-16">
        <div className="row row--wrap" style={{ justifyContent: 'space-between' }}>
          <div className="row row--wrap">
            <label>
              <span className="sr-only">按标签筛选</span>
              <select className="select select--sm" value={tag} onChange={(e) => setTag(e.target.value)} data-testid="judge-filter-tag">
                <option value="">全部标签</option>
                {tags.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span className="sr-only">按判定筛选</span>
              <select className="select select--sm" value={verdictF} onChange={(e) => setVerdictF(e.target.value)} data-testid="judge-filter-verdict">
                <option value="">全部判定</option>
                {Object.entries(VERDICT).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>
            <span className="muted">
              {shown.length}/{cases.length} 题
            </span>
          </div>
          <div className="row row--wrap">
            <Button variant="primary" icon="refresh" disabled={!demo || running.size > 0 || !automatable.length} busy={!!batch} onClick={() => execute(automatable, true)} data-testid="judge-run-all" title={!demo ? '先载入虚构活动' : undefined}>
              {batch ? `批量重测中 ${batch.run?.results?.length ?? 0}/${batch.total}` : `批量重测可自动化用例（${automatable.length}）`}
            </Button>
          </div>
        </div>
        {!demo ? <p className="field__hint mt-8">先在上方「演示空间」载入虚构活动，用例会在该空间派生的隔离副本中执行。</p> : null}
        {error ? <ErrorBanner error={error} onRetry={onRetry} title="用例清单加载失败" /> : null}
        {loading && !cases.length ? <Skeleton h={200} style={{ marginTop: 12 }} /> : null}

        <div className="table-wrap mt-12">
          <table className="table jcases" data-testid="judge-cases">
            <thead>
              <tr>
                <th scope="col">题号</th>
                <th scope="col">输入</th>
                <th scope="col">预期</th>
                <th scope="col">判定</th>
                <th scope="col">执行</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((c) => {
                const e = results[c.id];
                const r = e?.result;
                const v = verdictOf(c);
                const isManual = !c.automatable || v === 'manual';
                const mv = manual[c.id];
                const isOpen = open[c.id] ?? !!r;
                return (
                  <Fragment key={c.id}>
                    <tr id={`case-${c.id}`}>
                      <td className="nowrap">
                        <b>{c.id}</b>
                        <div>
                          <Tag>{c.tag}</Tag>
                        </div>
                      </td>
                      <td className="jcases__text">
                        {c.input}
                        <button type="button" className="link-btn" style={{ marginLeft: 6 }} onClick={async () => {
                            const ok = await copyText(c.input);
                            toast.push(ok ? 'ok' : 'err', ok ? `已复制 ${c.id} 输入` : '复制失败');
                          }} aria-label={`复制 ${c.id} 输入`}>
                          <Icon name="copy" size={15} />
                        </button>
                      </td>
                      <td className="jcases__text">{c.expected}</td>
                      <td>
                        <span data-testid={`judge-verdict-${c.id}`} data-verdict={v}>
                          <Tag tone={VERDICT[v]?.tone}>{VERDICT[v]?.label || v}</Tag>
                        </span>
                        {isManual && v !== 'manual' ? (
                          <div className="mt-8">
                            <Tag tone="blue">需人工复核</Tag>
                          </div>
                        ) : null}
                        {mv ? (
                          <div className="mt-8" style={{ fontSize: 12.5 }}>
                            人工：{mv.verdict === 'pass' ? '通过' : mv.verdict === 'fail' ? '不通过' : '阻塞'}
                          </div>
                        ) : null}
                      </td>
                      <td className="nowrap" style={{ fontSize: 13 }}>
                        {r ? (
                          <>
                            <div>{fmtStamp(r.started_at)}</div>
                            <div className="muted">
                              {fmtMs(r.duration_ms)} · {EVIDENCE[r.evidence] || r.evidence}
                            </div>
                          </>
                        ) : running.has(c.id) ? (
                          <span className="row">
                            <span className="spinner" aria-hidden="true" /> 执行中
                          </span>
                        ) : (
                          <span className="muted">未执行</span>
                        )}
                      </td>
                      <td>
                        <div className="stack" style={{ gap: 6 }}>
                          <Button size="sm" variant={r ? 'outline' : 'primary'} icon="play2" busy={running.has(c.id)} disabled={!demo || (running.size > 0 && !running.has(c.id))} onClick={() => execute([c.id], false)} data-testid={`judge-run-${c.id}`}>
                            {r || runErr[c.id] ? '重测' : '单题实测'}
                          </Button>
                          {r || isManual ? (
                            <Button size="sm" variant="ghost" icon={isOpen ? 'chevronDown' : 'chevronRight'} onClick={() => setOpen((o) => ({ ...o, [c.id]: !isOpen }))} aria-expanded={isOpen}>
                              详情
                            </Button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                    {runErr[c.id] ? (
                      <tr>
                        <td colSpan={6}>
                          <ErrorBanner error={runErr[c.id]} onRetry={() => execute([c.id], false)} title={`${c.id} 未能执行（判定：阻塞/未测）`} compact />
                        </td>
                      </tr>
                    ) : null}
                    {isOpen && (r || isManual) ? (
                      <tr className="jcases__detail">
                        <td colSpan={6}>
                          <CaseDetail c={c} r={r} runId={e?.runId} manual={mv} onManual={(m) => saveManual(c.id, m)} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="jgrid-2 mt-16">
        <div className="card" id="import">
          <h3 className="section-title">导入评委新材料</h3>
          <p className="muted mt-8" style={{ fontSize: 14 }}>
            用途：把老师自带的报名名单（.csv：alias,contact,consent）或活动输入（.json）导入<b>本次演示空间</b>，用于盲测。数据只留在该空间，不进入正式库、不发送真实通知，演示空间到期自动清理。
          </p>
          <div className="row row--wrap mt-12">
            <input ref={fileRef} type="file" accept=".csv,.json,text/csv,application/json" className="input" style={{ maxWidth: 320 }} aria-label="选择 .csv 或 .json 文件" data-testid="judge-import-file" />
            <Button icon="upload" busy={imp.busy} disabled={!demo} onClick={doImport} data-testid="judge-import">
              导入
            </Button>
          </div>
          <div aria-live="polite" className="mt-8">
            {imp.err ? <ErrorBanner error={imp.err} title="导入失败" compact /> : null}
            {imp.res ? (
              <div className={`banner ${imp.res.accepted ? '' : 'banner--warn'}`} data-testid="judge-import-result">
                <div className="banner__body">
                  {imp.res.accepted ? '已导入' : '未导入'} · 类型 {imp.res.kind} · {imp.res.rows} 行 — {imp.res.message}
                </div>
              </div>
            ) : null}
          </div>
        </div>
        <div className="card" id="export">
          <h3 className="section-title">导出实测结果</h3>
          <p className="muted mt-8" style={{ fontSize: 14 }}>
            含题号、环境、版本、用例、证据链接、真实/沙箱标识、通过/失败/阻塞/未测与判定依据。表头注明示例判定不是老师打分。
          </p>
          {lastRun ? (
            <>
              <p className="mt-8" style={{ fontSize: 13.5 }}>
                最近一次执行：<span className="mono">{lastRun}</span>
              </p>
              <div className="row row--wrap mt-8">
                <a className="btn btn--sm btn--outline" href={api.runExportUrl(lastRun, 'json')} target="_blank" rel="noreferrer" data-testid="judge-export-json">
                  <Icon name="download" size={16} /> JSON
                </a>
                <a className="btn btn--sm btn--outline" href={api.runExportUrl(lastRun, 'csv')} target="_blank" rel="noreferrer" data-testid="judge-export-csv">
                  <Icon name="download" size={16} /> CSV
                </a>
                <a className="btn btn--sm btn--primary" href={api.runExportUrl(lastRun, 'html')} target="_blank" rel="noreferrer" data-testid="judge-export-html">
                  <Icon name="printer" size={16} /> 可打印报告
                </a>
              </div>
            </>
          ) : (
            <p className="field__hint mt-8">先执行至少一题（建议「批量重测」），这里会出现该次执行的 JSON / CSV / 可打印报告。</p>
          )}
        </div>
      </div>
    </section>
  );
}

function CaseDetail({ c, r, runId, manual, onManual }: { c: JudgeCase; r: CaseResult | undefined; runId?: string; manual?: ManualVerdict; onManual: (m: ManualVerdict | null) => void }) {
  const toast = useToast();
  const [mv, setMv] = useState<ManualVerdict['verdict'] | ''>(manual?.verdict || '');
  const [note, setNote] = useState(manual?.note || '');
  return (
    <div className="jdetail">
      <div className="jdetail__col">
        <h4>输入</h4>
        <pre className="json">{pretty(r ? r.input : c.input)}</pre>
        <h4 className="mt-12">原始结果（判定前的观测）</h4>
        {r ? (
          <>
            <details>
              <summary>raw 观测</summary>
              <pre className="json">{pretty(r.raw)}</pre>
            </details>
            <details className="mt-8">
              <summary>请求步骤（{r.steps.length}）</summary>
              <ol className="jsteps">
                {r.steps.map((s, i) => (
                  <li key={i}>
                    <div className="mono" style={{ fontSize: 12 }}>
                      {fmtStamp(s.at)} · {s.method} {s.path} · <b>{s.status || '—'}</b> · {fmtMs(s.ms)}
                    </div>
                    <details>
                      <summary>脱敏响应</summary>
                      <pre className="json">{pretty(s.response)}</pre>
                    </details>
                  </li>
                ))}
              </ol>
            </details>
            {r.error ? <div className="banner banner--error mt-8">{r.error}</div> : null}
          </>
        ) : (
          <p className="muted">尚未执行</p>
        )}
      </div>
      <div className="jdetail__col">
        <h4>预期</h4>
        <p>{c.expected}</p>
        {c.manual_note ? (
          <p className="field__hint mt-8">
            <Icon name="info" size={14} /> {c.manual_note}
          </p>
        ) : null}
        <h4 className="mt-12">判定依据</h4>
        {r ? (
          <>
            <p>{r.basis}</p>
            <table className="table table--compact mt-8">
              <thead>
                <tr>
                  <th>核验项</th>
                  <th>实际</th>
                  <th>预期</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {r.checks.map((k, i) => (
                  <tr key={i}>
                    <td>{k.name}</td>
                    <td className="mono">{typeof k.actual === 'object' ? JSON.stringify(k.actual) : String(k.actual)}</td>
                    <td className="mono">{typeof k.expected === 'object' ? JSON.stringify(k.expected) : String(k.expected)}</td>
                    <td>{k.pass ? <Icon name="checkCircle" size={18} className="ok" label="通过" /> : <Icon name="xCircle" size={18} className="bad" label="未通过" />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <p className="muted">—</p>
        )}
      </div>
      <div className="jdetail__col">
        <h4>证据</h4>
        {r ? (
          <>
            <p>
              <Tag tone={r.evidence === 'real' ? 'teal' : 'amber'}>{EVIDENCE[r.evidence] || r.evidence}</Tag>
              {runId ? <span className="mono" style={{ fontSize: 12, marginLeft: 6 }}>{runId}</span> : null}
            </p>
            <ul className="plan-list mt-8">
              {r.artifacts.map((a, i) => (
                <li key={i}>
                  {/^https?:/.test(a.url) ? (
                    <a href={a.url} target="_blank" rel="noreferrer">
                      {a.name}
                    </a>
                  ) : (
                    <button
                      type="button"
                      className="link-btn"
                      onClick={() =>
                        download(apiPath(a.url, API_BASE), a.name)
                          .then((info) => toast.ok(`已下载 ${info.filename}`))
                          .catch((e) => toast.err(e, '下载证据'))
                      }
                    >
                      {a.name}
                    </button>
                  )}
                  <div className="mono" style={{ fontSize: 11.5 }}>
                    sha256 {shortHash(a.sha256, 16)}
                  </div>
                </li>
              ))}
              {!r.artifacts.length ? <li className="muted">无文件产物</li> : null}
            </ul>
          </>
        ) : (
          <p className="muted">—</p>
        )}
        <h4 className="mt-12">人工复核（仅存本机）</h4>
        <div className="stack" style={{ gap: 6 }}>
          <select className="select select--sm" value={mv} onChange={(e) => setMv(e.target.value as ManualVerdict['verdict'] | '')} aria-label={`${c.id} 人工结论`} data-testid={`judge-manual-${c.id}`}>
            <option value="">未复核</option>
            <option value="pass">通过</option>
            <option value="fail">不通过</option>
            <option value="blocked">阻塞</option>
          </select>
          <textarea className="textarea" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="复核说明" aria-label={`${c.id} 复核说明`} />
          <div className="row">
            <Button
              size="sm"
              variant="soft"
              onClick={() => {
                onManual(mv ? { verdict: mv, note: note.trim(), at: new Date().toISOString() } : null);
                toast.ok(mv ? `${c.id} 人工结论已记录（本机）` : `${c.id} 人工结论已清除`);
              }}
            >
              保存复核
            </Button>
            {manual ? <span className="muted" style={{ fontSize: 12 }}>记录于 {fmtStamp(manual.at)}</span> : null}
          </div>
        </div>
      </div>
    </div>
  );
}
