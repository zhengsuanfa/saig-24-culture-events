import '../styles/llm.css';
import { useState } from 'react';
import { api, ApiError } from '../api/client';
import type { LlmPing, LlmStatus, LlmTrace } from '../api/types';
import { toApiError } from '../lib/hooks';
import { Button, ErrorBanner, Tag } from './ui';

/** 真实可用 / 未配置 / 上游故障 — exactly what the backend reports, never guessed in the browser. */
export function LlmStatusTag({ st }: { st: LlmStatus | undefined }) {
  if (!st) return <Tag>状态未知</Tag>;
  const label = st.label || (st.status === 'ok' ? '真实可用' : st.status === 'unconfigured' ? '未配置' : '上游故障');
  const tone = st.status === 'ok' ? 'teal' : st.status === 'unconfigured' ? 'amber' : 'red';
  return (
    <span data-testid="llm-status" data-status={st.status}>
      <Tag tone={tone} title={st.detail}>
        {label}
      </Tag>
    </span>
  );
}

/** One real round trip: browser → this app's backend → model gateway, prompt「只回复 SAIG OK」. */
export function LlmPingButton({ disabled }: { disabled?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<LlmPing | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const run = async () => {
    setBusy(true);
    setErr(null);
    setRes(null);
    try {
      setRes(await api.llmPing());
    } catch (e) {
      setErr(toApiError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        <Button size="sm" icon="sparkle" onClick={run} busy={busy} disabled={disabled} data-testid="llm-ping">
          真实连通测试
        </Button>
        <span className="field__hint">发送「只回复 SAIG OK」，约 70–90 tokens，会产生少量调用费用</span>
      </div>
      <div aria-live="polite">
        {res ? (
          <div className={`banner ${res.ok ? 'banner--ok' : 'banner--warn'}`} data-testid="llm-ping-result" data-ok={res.ok ? '1' : '0'}>
            <div className="banner__body">
              <div className="banner__title">
                模型回复「{res.reply}」{res.ok ? '' : '（与预期 SAIG OK 不符）'}
              </div>
              真实往返：浏览器 → 本应用后端 → {res.model} · {res.latency_ms} ms · tokens {res.usage.prompt_tokens}+{res.usage.completion_tokens} · requestId{' '}
              <span className="mono">{res.request_id}</span>
            </div>
          </div>
        ) : null}
        {err ? <ErrorBanner error={err} title="连通测试失败" compact /> : null}
      </div>
    </div>
  );
}

/** Source + trace line for model output (plan revision / copy). */
export function LlmTraceLine({ trace }: { trace: LlmTrace | null | undefined }) {
  if (!trace) return null;
  if (trace.fallback_from) {
    return (
      <p className="field__hint" data-testid="llm-trace">
        模型调用失败（{trace.fallback_reason?.code}），本版由规则引擎生成并已标注；原因：{trace.fallback_reason?.message}
      </p>
    );
  }
  return (
    <p className="field__hint" data-testid="llm-trace">
      AI 生成 · {trace.model} · {trace.calls} 次调用{trace.repairs.length ? `（含 ${trace.repairs.length} 次校验修复）` : ''} · tokens {trace.prompt_tokens}+
      {trace.completion_tokens} · requestId <span className="mono">{trace.request_ids[trace.request_ids.length - 1]}</span> · 已通过结构与一致性校验，可编辑后另存版本
    </p>
  );
}
