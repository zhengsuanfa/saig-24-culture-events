import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api, ApiError } from '../../api/client';
import type { Checkin, RegistrationAdmin } from '../../api/types';
import { Icon } from '../../components/Icon';
import { useToast } from '../../components/Toast';
import { Avatar, Button, Empty, ErrorBanner, Progress, Skeleton } from '../../components/ui';
import { useEventCtx } from '../../lib/context';
import { fmtBytes, fmtDateTime, fmtMs, fmtTime, shortHash } from '../../lib/format';
import { toApiError, useDebounced, useLoad } from '../../lib/hooks';
import { soundIcon } from '../../lib/sound';

export function CheckinPage() {
  const { event, reload: reloadEvent } = useEventCtx();
  const toast = useToast();
  const [q, setQ] = useState('');
  const dq = useDebounced(q, 250);
  const [page, setPage] = useState(1);
  const [code, setCode] = useState('');
  const [codeBusy, setCodeBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState<string | null>(null);
  const [last, setLast] = useState<{ ok: boolean; text: string; rid?: string } | null>(null);
  useEffect(() => setPage(1), [dq]);

  const regs = useLoad(() => api.listRegistrations(event.id, { q: dq, status: 'active', page, page_size: 20 }), [event.id, dq, page]);
  const checkins = useLoad(() => api.listCheckins(event.id), [event.id]);
  const done = checkins.data?.items.length ?? 0;
  const pages = Math.max(1, Math.ceil((regs.data?.total ?? 0) / 20));

  const report = (c: Checkin) => {
    const text = c.created ? `✓ ${c.alias} 签到成功 · ${fmtTime(c.checked_in_at, event.timezone)}` : `${c.alias} 已签到（重复操作未重复计数）`;
    setLast({ ok: true, text });
    regs.reload();
    checkins.reload();
  };

  const byCode = async (e: FormEvent) => {
    e.preventDefault();
    if (!code.trim()) {
      setLast({ ok: false, text: '请输入回执码' });
      return;
    }
    setCodeBusy(true);
    try {
      report(await api.checkin(event.id, { receipt_code: code.trim().toUpperCase() }));
      setCode('');
    } catch (err) {
      const ae = toApiError(err);
      setLast({ ok: false, text: ae.status === 404 ? '没有找到这个回执码对应的有效报名' : ae.message, rid: ae.requestId });
    } finally {
      setCodeBusy(false);
    }
  };

  const byRow = async (r: RegistrationAdmin) => {
    setRowBusy(r.id);
    try {
      report(await api.checkin(event.id, { registration_id: r.id }));
    } catch (err) {
      toast.err(err, '签到');
    } finally {
      setRowBusy(null);
    }
  };

  const undo = async (r: RegistrationAdmin) => {
    setRowBusy(r.id);
    try {
      await api.undoCheckin(event.id, r.id);
      setLast({ ok: true, text: `已撤销 ${r.alias} 的签到` });
      regs.reload();
      checkins.reload();
    } catch (err) {
      toast.err(err, '撤销签到');
    } finally {
      setRowBusy(null);
    }
  };

  useEffect(() => {
    reloadEvent();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div>
      <div className="page-head">
        <h1 className="page-title">现场签到</h1>
        <span className="pill" data-testid="checkin-count">
          已签到 {checkins.data ? done : '…'} / 有效报名 {event.seats_taken}
        </span>
        <div className="page-head__actions">
          <Link className="btn btn--outline" to={`/manage/${event.id}/registrations`}>
            <Icon name="arrowLeft" size={18} /> 返回报名管理
          </Link>
          <Link className="btn btn--soft" to={`/manage/${event.id}/report`}>
            查看活动小结 <Icon name="arrowRight" size={18} />
          </Link>
        </div>
      </div>
      <div className="checkin-grid">
        <section className="card" aria-labelledby="checkin-title">
          <div className="card__head">
            <h2 className="card__title" id="checkin-title">
              签到名单
            </h2>
            <span className="card__sub">重复签到不会重复计数</span>
          </div>
          <form className="row row--wrap" onSubmit={byCode} aria-label="按回执码签到">
            <label className="grow" style={{ minWidth: 200 }}>
              <span className="sr-only">回执码</span>
              <input className="input" placeholder="输入或扫码录入回执码" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" data-testid="checkin-code" />
            </label>
            <Button type="submit" variant="primary" icon="check" busy={codeBusy} data-testid="checkin-code-submit">
              签到
            </Button>
          </form>
          <div aria-live="polite" className="mt-12">
            {last ? (
              <div className={`banner ${last.ok ? '' : 'banner--error'}`} data-testid="checkin-result">
                <Icon name={last.ok ? 'checkCircle' : 'alert'} size={20} />
                <div className="banner__body">
                  {last.text}
                  {last.rid ? <div className="rid">requestId: {last.rid}</div> : null}
                </div>
              </div>
            ) : null}
          </div>
          <label className="search-box mt-16" style={{ maxWidth: 'none' }}>
            <Icon name="search" size={18} />
            <span className="sr-only">搜索称呼</span>
            <input className="input" type="search" placeholder="搜索称呼" value={q} onChange={(e) => setQ(e.target.value)} data-testid="checkin-search" />
          </label>
          {regs.error ? <ErrorBanner error={regs.error} onRetry={regs.reload} /> : null}
          {regs.loading && !regs.data ? <Skeleton h={200} style={{ marginTop: 12 }} /> : null}
          {regs.data && regs.data.items.length === 0 ? <Empty icon="users" title={dq ? '没有匹配的报名' : '暂无有效报名'} /> : null}
          <ul className="checkin-list mt-8">
            {regs.data?.items.map((r) => (
              <li key={r.id}>
                <Avatar name={r.alias} size={38} />
                <div className="grow">
                  <div className="truncate" title={r.alias} style={{ fontWeight: 500 }}>
                    {r.alias}
                  </div>
                  <div className="muted" style={{ fontSize: 13 }}>
                    {r.contact_masked} · 回执 <span className="mono">{r.receipt_code}</span>
                  </div>
                </div>
                {r.checked_in_at ? (
                  <>
                    <span className="chip chip--teal">
                      <span className="chip__dot" />
                      已签到 {fmtTime(r.checked_in_at, event.timezone)}
                    </span>
                    <Button size="sm" variant="ghost" icon="undo" busy={rowBusy === r.id} onClick={() => undo(r)} data-testid={`checkin-undo-${r.id}`} aria-label={`撤销 ${r.alias} 的签到`}>
                      撤销
                    </Button>
                  </>
                ) : (
                  <Button size="sm" variant="primary" icon="check" busy={rowBusy === r.id} onClick={() => byRow(r)} data-testid={`checkin-btn-${r.id}`} aria-label={`为 ${r.alias} 签到`}>
                    签到
                  </Button>
                )}
              </li>
            ))}
          </ul>
          {pages > 1 ? (
            <div className="row mt-12" style={{ justifyContent: 'center' }}>
              <Button size="sm" icon="chevronLeft" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                上一页
              </Button>
              <span className="muted">
                {page} / {pages}
              </span>
              <Button size="sm" iconRight="chevronRight" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                下一页
              </Button>
            </div>
          ) : null}
        </section>
        <ArchivePanel eventId={event.id} tz={event.timezone} categories={event.archive_categories ?? []} onCategoriesChanged={reloadEvent} />
      </div>
    </div>
  );
}

/** Archive kinds are per event: from its material / the organiser (event.archive_categories), plus kinds already used. */
function ArchivePanel({ eventId, tz, categories, onCategoriesChanged }: { eventId: string; tz: string; categories: string[]; onCategoriesChanged: () => void }) {
  const toast = useToast();
  const st = useLoad(() => api.listArchives(eventId), [eventId]);
  const options = Array.from(new Set([...categories, ...(st.data?.by_category.map((c) => c.category) ?? [])]));
  const [cat, setCat] = useState(options[0] ?? '__other');
  useEffect(() => {
    if (cat !== '__other' && !options.includes(cat)) setCat(options[0] ?? '__other');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options.join('|')]);
  const [custom, setCustom] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const category = cat === '__other' ? custom.trim() : cat;
  const total = st.data?.items.length ?? 0;
  const max = Math.max(1, ...(st.data?.by_category.map((c) => c.count) ?? [1]));

  const upload = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (!category) {
      setErr(new ApiError(0, 'VALIDATION', '请填写声音类别', ''));
      return;
    }
    if (!file) {
      setErr(new ApiError(0, 'VALIDATION', '请选择音频文件', ''));
      return;
    }
    setBusy(true);
    try {
      const a = await api.uploadArchive(eventId, category, file);
      toast.ok(`已归档「${a.category}」：${a.filename}`);
      if (cat === '__other' && !categories.includes(a.category) && categories.length < 8) {
        // a new kind typed by the organiser joins this event's list (not other events')
        try {
          await api.updateEvent(eventId, { archive_categories: [...categories, a.category] });
          onCategoriesChanged();
          setCat(a.category);
          setCustom('');
        } catch {
          /* the upload itself succeeded; the list simply keeps the kind via "already used" */
        }
      }
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
      st.reload();
    } catch (ex) {
      setErr(toApiError(ex));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card" aria-labelledby="archive-title">
      <div className="card__head">
        <h2 className="card__title" id="archive-title">
          声音归档
        </h2>
        <span className="card__sub" data-testid="archive-total">
          共 {st.data ? total : '…'} 段
        </span>
      </div>
      <form className="stack" onSubmit={upload} aria-label="上传声音">
        <div className="form-grid">
          <label className="field">
            <span className="field__label">类别</span>
            <select className="select" value={cat} onChange={(e) => setCat(e.target.value)} data-testid="archive-category">
              {options.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
              <option value="__other">{options.length ? '其他（自填，会加入本活动的类别）' : '自填类别（本活动尚未设置类别）'}</option>
            </select>
          </label>
          {cat === '__other' ? (
            <label className="field">
              <span className="field__label">自定义类别</span>
              <input className="input" value={custom} maxLength={20} onChange={(e) => setCustom(e.target.value)} placeholder="如：叫卖声" data-testid="archive-custom" />
            </label>
          ) : null}
          <label className="field span-2">
            <span className="field__label">音频文件</span>
            <input ref={fileRef} className="input" type="file" accept="audio/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} data-testid="archive-file" />
            <span className="field__hint">{file ? `${file.name} · ${fmtBytes(file.size)} · ${file.type || '未知类型'}` : '仅接受音频；服务端校验实际文件类型与大小。文件只存于本活动归档目录，用于小结统计。'}</span>
          </label>
        </div>
        <div aria-live="polite">{err ? <ErrorBanner error={err} title={err.code === 'VALIDATION' ? '无法上传' : '上传失败'} /> : null}</div>
        <div>
          <Button type="submit" variant="primary" icon="upload" busy={busy} data-testid="archive-upload">
            上传归档
          </Button>
        </div>
      </form>
      <div className="mt-24">
        {st.error ? <ErrorBanner error={st.error} onRetry={st.reload} /> : null}
        {st.loading && !st.data ? <Skeleton h={100} /> : null}
        {st.data && st.data.by_category.length ? (
          <div className="archive-bars" data-testid="archive-by-category">
            {st.data.by_category.map((c) => (
              <div key={c.category} className="sound-row">
                <Icon name={soundIcon(c.category)} size={24} />
                <span className="truncate" title={c.category}>
                  {c.category}
                </span>
                <span>{c.count} 段</span>
                <Progress value={c.count} max={max} label={`${c.category} ${c.count} 段`} />
              </div>
            ))}
          </div>
        ) : st.data ? (
          <Empty icon="mic" title="还没有声音归档">
            现场采集后上传，或在评委页用「签到」按样例批量归档。
          </Empty>
        ) : null}
        {st.data && st.data.items.length ? (
          <details className="mt-16">
            <summary>文件明细（{st.data.items.length}）</summary>
            <div className="table-wrap mt-8">
              <table className="table table--compact">
                <thead>
                  <tr>
                    <th>类别</th>
                    <th>文件</th>
                    <th>大小</th>
                    <th>时长</th>
                    <th>sha256</th>
                    <th>时间</th>
                  </tr>
                </thead>
                <tbody>
                  {st.data.items.map((a) => (
                    <tr key={a.id}>
                      <td>{a.category}</td>
                      <td className="truncate" style={{ maxWidth: 160 }} title={a.filename}>
                        {a.filename}
                      </td>
                      <td className="nowrap">{fmtBytes(a.size)}</td>
                      <td className="nowrap">{a.duration_ms ? fmtMs(a.duration_ms) : '—'}</td>
                      <td className="mono" title={a.sha256}>
                        {shortHash(a.sha256, 10)}
                      </td>
                      <td className="nowrap">{fmtDateTime(a.created_at, tz)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
      </div>
    </section>
  );
}
