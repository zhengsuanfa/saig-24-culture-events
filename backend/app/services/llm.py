"""Unified model gateway service (OpenAI-compatible chat-completions; server side only).

Every model call in the app goes through ``chat`` / ``chat_json``:

* configuration lives in one place (``config.Settings``: SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL,
  SAIG_VISION_MODEL, SAIG_TIMEOUT, SAIG_MAX_CONCURRENCY, SAIG_MAX_RETRIES, SAIG_MAX_REPAIRS,
  SAIG_RATE_PER_MIN, SAIG_MAX_TOKENS); the key never leaves this module (not logged, not returned);
* custom system prompt + multi-turn ``messages``; ``images=`` switches to the vision model;
* timeout, a per-process concurrency cap and a cross-process rate limit (counted in ``llm_calls``);
* failures are classified: 401/403 → no retry; 429 / 5xx / timeout / network → bounded retries with
  exponential backoff (Retry-After honoured, capped); other 4xx → no retry;
* every HTTP attempt is recorded in ``llm_calls`` (outcome, HTTP status, our requestId, the gateway's
  request id, latency, token usage) — never prompt/response text;
* ``chat_json`` asks for JSON mode, validates with a caller-supplied schema/consistency validator and,
  on failure, sends the errors back as a follow-up turn — at most SAIG_MAX_REPAIRS times, then raises
  LLM_INVALID_OUTPUT. Nothing silently falls back to templates;
* a guard refuses to send anything that looks like personal contact data (报名信息只用于本活动).

Unconfigured → ``Unconfigured`` (503). Tests inject an ``httpx.MockTransport`` via ``set_transport``.
"""
from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import func, select

from ..config import get_settings
from ..db import session_scope, utcnow
from ..errors import AppError, RateLimited, Unconfigured, Upstream

log = logging.getLogger("saig24.llm")

PROVIDER = "SAIG 模型网关（OpenAI 兼容）"
_transport: Optional[httpx.BaseTransport] = None
_sem_lock = threading.Lock()
_sem: Optional[threading.BoundedSemaphore] = None
_sem_size = 0
_probe: Dict[str, Any] = {"at": 0.0, "result": None}
_sleep = time.sleep  # patched in tests

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")


@dataclass
class ChatResult:
    content: str
    model: str
    request_id: str
    upstream_request_id: str
    latency_ms: int
    attempts: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str = ""

    def public(self) -> dict:
        return {"model": self.model, "request_id": self.request_id, "upstream_request_id": self.upstream_request_id,
                "latency_ms": self.latency_ms, "attempts": self.attempts, "finish_reason": self.finish_reason,
                "usage": {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens}}


@dataclass
class Trace:
    """Aggregated record of one structured generation (initial call + repairs)."""
    model: str = ""
    calls: List[dict] = field(default_factory=list)
    repairs: List[dict] = field(default_factory=list)

    def add(self, r: ChatResult, purpose: str) -> None:
        self.model = r.model
        self.calls.append({"purpose": purpose, **r.public()})

    def as_dict(self) -> dict:
        return {"provider": PROVIDER, "model": self.model, "calls": len(self.calls),
                "prompt_tokens": sum(c["usage"]["prompt_tokens"] for c in self.calls),
                "completion_tokens": sum(c["usage"]["completion_tokens"] for c in self.calls),
                "request_ids": [c["request_id"] for c in self.calls],
                "upstream_request_ids": [c["upstream_request_id"] for c in self.calls],
                "latency_ms": sum(c["latency_ms"] for c in self.calls), "repairs": self.repairs}


def set_transport(t: Optional[httpx.BaseTransport]) -> None:
    global _transport
    _transport = t
    _probe.update(at=0.0, result=None)


def _semaphore() -> threading.BoundedSemaphore:
    global _sem, _sem_size
    n = max(1, get_settings().llm_max_concurrency)
    with _sem_lock:
        if _sem is None or _sem_size != n:
            _sem, _sem_size = threading.BoundedSemaphore(n), n
        return _sem


def _client(timeout: float) -> httpx.Client:
    s = get_settings()
    return httpx.Client(transport=_transport, timeout=httpx.Timeout(timeout, connect=s.llm_connect_timeout))


def _require_configured():
    s = get_settings()
    if not s.llm_configured:
        missing = [n for n, v in (("SAIG_BASE_URL", s.llm_base_url), ("SAIG_API_KEY", s.llm_api_key), ("SAIG_MODEL", s.llm_model)) if not v]
        raise Unconfigured(f"大模型未配置：缺少 {', '.join(missing)}（服务端 .env）", code="UNCONFIGURED")
    return s


def _texts(messages: List[dict]) -> List[str]:
    out = []
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, list):
            out += [p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text"]
    return out


def guard_no_personal_data(messages: List[dict]) -> None:
    """Red line: registrants' personal information is never sent to a model."""
    for t in _texts(messages):
        for rx, what in ((EMAIL_RE, "邮箱"), (MOBILE_RE, "手机号"), (ID_RE, "身份证号")):
            if rx.search(t):
                raise AppError(f"已拦截：发往大模型的内容含疑似{what}。报名人信息只用于本活动，不发送给模型", code="PII_BLOCKED", status=422)


def _record(**kw) -> None:
    from ..models import LlmCall
    try:
        with session_scope() as db:
            db.add(LlmCall(**kw))
    except Exception as e:  # noqa: BLE001 — the call log must never break the call itself
        log.warning("llm call log failed: %s", type(e).__name__)


def _rate_check() -> None:
    from ..models import LlmCall
    limit = get_settings().llm_rate_per_min
    with session_scope() as db:
        n = db.scalar(select(func.count()).select_from(LlmCall).where(
            LlmCall.created_at >= utcnow() - timedelta(seconds=60), LlmCall.purpose != "probe")) or 0
    if n >= limit:
        raise RateLimited(f"大模型调用过于频繁：最近 60 秒已 {n} 次（上限 SAIG_RATE_PER_MIN={limit}），请稍后重试", code="LLM_RATE_LIMITED")


def _backoff(attempt: int, retry_after: Optional[str]) -> float:
    s = get_settings()
    if retry_after:
        try:
            return min(float(retry_after), s.llm_backoff_max)
        except ValueError:
            pass
    return min(s.llm_backoff_base * 2 ** (attempt - 1) + random.random() * 0.5, s.llm_backoff_max)


def _usage(j: dict) -> Tuple[int, int]:
    u = j.get("usage") or {}
    return int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)


def chat(messages: List[dict], *, purpose: str, system: Optional[str] = None, space_id: Optional[str] = None,
         model: Optional[str] = None, json_mode: bool = False, max_tokens: Optional[int] = None, temperature: float = 0.4,
         images: Optional[List[str]] = None, timeout: Optional[float] = None) -> ChatResult:
    """One logical chat call (with bounded retries). ``images`` are data:/https: URLs → vision model."""
    s = _require_configured()
    msgs = ([{"role": "system", "content": system}] if system else []) + [dict(m) for m in messages]
    if images:
        model = model or s.llm_vision_model
        if not model:
            raise Unconfigured("需要图片理解，但未配置视觉模型 SAIG_VISION_MODEL", code="UNCONFIGURED")
        last = msgs[-1]
        last["content"] = [{"type": "text", "text": last["content"]}] + [{"type": "image_url", "image_url": {"url": u}} for u in images]
    model = model or s.llm_model
    guard_no_personal_data(msgs)
    body: Dict[str, Any] = {"model": model, "messages": msgs, "temperature": temperature, "max_tokens": max_tokens or s.llm_max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    rid = "llmreq_" + uuid.uuid4().hex[:16]
    headers = {"Authorization": f"Bearer {s.llm_api_key}", "X-Request-ID": rid}
    url = f"{s.llm_base_url}/chat/completions"
    tmo = timeout or s.llm_timeout
    attempts = s.llm_max_retries + 1
    last_err: Optional[AppError] = None
    for attempt in range(1, attempts + 1):
        _rate_check()
        sem = _semaphore()
        if not sem.acquire(timeout=tmo):
            raise RateLimited("大模型并发已满（SAIG_MAX_CONCURRENCY），请稍后重试", code="LLM_BUSY")
        t0 = time.time()
        status_code, up_rid, outcome, retry_after, timeout_kind = None, "", "ok", None, ""
        try:
            with _client(tmo) as c:
                r = c.post(url, json=body, headers=headers)
            status_code = r.status_code
            up_rid = (r.headers.get("x-request-id") or "")[:160]
            retry_after = r.headers.get("retry-after")
        except (httpx.ConnectTimeout, httpx.PoolTimeout):
            outcome, timeout_kind = "timeout", "connect"
        except httpx.TimeoutException:
            outcome, timeout_kind = "timeout", "read"
        except httpx.HTTPError:
            outcome = "network"
        finally:
            sem.release()
        ms = int((time.time() - t0) * 1000)
        pt = ct = 0
        content, finish = None, ""
        if outcome == "ok":
            if status_code in (401, 403):
                outcome = "auth"
            elif status_code == 429:
                outcome = "rate_limited"
            elif status_code >= 500:
                outcome = "upstream"
            elif status_code >= 400:
                outcome = "rejected"
            else:
                try:
                    j = r.json()
                    content = j["choices"][0]["message"]["content"]
                    finish = str(j["choices"][0].get("finish_reason") or "")
                    pt, ct = _usage(j)
                    up_rid = up_rid or str(j.get("id", ""))[:160]
                    if not isinstance(content, str) or not content.strip():
                        raise ValueError("empty content")
                except (KeyError, IndexError, TypeError, ValueError):
                    outcome = "bad_response"
        _record(space_id=space_id, purpose=purpose, model=model, outcome=outcome, http_status=status_code, attempt=attempt,
                request_id=rid, upstream_request_id=up_rid, latency_ms=ms, prompt_tokens=pt, completion_tokens=ct)
        log.info("llm purpose=%s model=%s attempt=%d outcome=%s http=%s ms=%d req=%s upstream=%s tokens=%d+%d",
                 purpose, model, attempt, outcome, status_code, ms, rid, up_rid, pt, ct)
        if outcome == "ok":
            return ChatResult(content=content, model=model, request_id=rid, upstream_request_id=up_rid, latency_ms=ms,
                              attempts=attempt, prompt_tokens=pt, completion_tokens=ct, finish_reason=finish)
        details = {"request_id": rid, "upstream_request_id": up_rid, "http_status": status_code, "attempt": attempt}
        if outcome == "auth":  # never retried: a bad key does not get better
            raise Upstream(f"大模型网关鉴权失败（HTTP {status_code}），请检查服务端 SAIG_API_KEY；未重试", code="UPSTREAM_AUTH", details=details)
        if outcome == "rejected":
            raise Upstream(f"大模型网关拒绝请求（HTTP {status_code}，可能是模型名 {model} 不可用）；未重试", code="UPSTREAM_REJECTED", details=details)
        if outcome == "rate_limited":
            last_err = AppError(f"大模型网关限流（HTTP 429），已重试 {attempt - 1} 次", code="UPSTREAM_RATE_LIMITED", status=429, details=details)
        elif outcome == "timeout":
            what = (f"连接大模型网关超时（>{s.llm_connect_timeout:g} s，SAIG_CONNECT_TIMEOUT）" if timeout_kind == "connect"
                    else f"等待大模型回复超时（>{tmo:g} s，SAIG_TIMEOUT）")
            last_err = AppError(f"{what}，已重试 {attempt - 1} 次", code="UPSTREAM_TIMEOUT", status=504, details={**details, "timeout": timeout_kind})
        elif outcome == "bad_response":
            last_err = Upstream("大模型网关返回了无法解析的响应", code="UPSTREAM_FAILED", details=details)
        else:
            last_err = Upstream(f"大模型网关故障（{'HTTP ' + str(status_code) if status_code else '连接失败'}），已重试 {attempt - 1} 次",
                                code="UPSTREAM_FAILED", details=details)
        if attempt < attempts:
            _sleep(_backoff(attempt, retry_after))
    assert last_err is not None
    raise last_err


def extract_json(text: str) -> Any:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("没有 JSON 对象")
    return json.loads(text[start:end + 1])


TRUNCATED_PROMPT = ("上一版输出过长被截断，JSON 不完整。请重新输出完整 JSON，并大幅精简：每个文字字段不超过 40 字，"
                    "列表只保留最必要的条目（执行节点不超过 10 个、准备事项不超过 8 项、设备与预算各不超过 8 项）。只输出 JSON。")
REPAIR_PROMPT = ("你上一版输出未通过服务端校验，问题如下：\n{errors}\n"
                 "请只修正这些问题，保持其余内容不变，重新输出完整 JSON（只输出 JSON，不要解释）。")


def chat_json(messages: List[dict], *, validate: Callable[[Any], Tuple[Any, List[str]]], purpose: str,
              max_repairs: Optional[int] = None, **kw) -> Tuple[Any, Trace]:
    """JSON-mode generation + server-side validation + bounded multi-turn repair."""
    s = get_settings()
    repairs = s.llm_max_repairs if max_repairs is None else max_repairs
    history = [dict(m) for m in messages]
    trace = Trace()
    errors: List[str] = []
    for rnd in range(repairs + 1):
        p = purpose if rnd == 0 else f"{purpose}.repair"
        r = chat(history, purpose=p, json_mode=True, **kw)
        trace.add(r, p)
        if r.finish_reason == "length":  # truncated at max_tokens: the JSON is incomplete by construction
            errors = [f"输出超过长度上限（{r.completion_tokens} tokens）被截断"]
            trace.repairs.append({"round": rnd + 1, "errors": errors})
            history += [{"role": "assistant", "content": "（上一版输出过长，已被截断）"}, {"role": "user", "content": TRUNCATED_PROMPT}]
            continue
        try:
            data = extract_json(r.content)
        except (ValueError, json.JSONDecodeError) as e:
            obj, errors = None, [f"输出不是合法 JSON：{type(e).__name__}"]
        else:
            obj, errors = validate(data)
        if not errors:
            return obj, trace
        trace.repairs.append({"round": rnd + 1, "errors": errors[:10]})
        history += [{"role": "assistant", "content": r.content},
                    {"role": "user", "content": REPAIR_PROMPT.format(errors="\n".join(f"- {e}" for e in errors[:10]))}]
    raise AppError(f"模型输出经 {repairs} 次修复仍未通过校验：" + "；".join(errors[:4]), code="LLM_INVALID_OUTPUT", status=502,
                   details={"errors": errors[:20], "llm": trace.as_dict()})


def ping(space_id: Optional[str] = None) -> dict:
    """Real round trip: ask the configured model to reply exactly 'SAIG OK'."""
    prompt = "只回复 SAIG OK"
    r = chat([{"role": "user", "content": prompt}], purpose="ping", space_id=space_id, max_tokens=20, temperature=0, timeout=30)
    reply = r.content.strip()
    return {"prompt": prompt, "reply": reply[:200], "ok": reply == "SAIG OK", "provider": PROVIDER, **r.public()}


# ---- status ---------------------------------------------------------------------

def _probe_models(s) -> dict:
    """GET /models (no token cost): verifies key, reachability and model name. Cached per process:
    a good result for SAIG_PROBE_TTL_OK seconds, a failed one only SAIG_PROBE_TTL_FAIL seconds, so one
    transient timeout does not keep the model marked 上游故障 for minutes."""
    now = time.time()
    if _probe["result"] is not None:
        ttl = s.llm_probe_ttl_ok if _probe["result"]["outcome"] == "ok" else s.llm_probe_ttl_fail
        if now - _probe["at"] < ttl:
            return _probe["result"]
    t0 = time.time()
    status_code, outcome, ids = None, "ok", []
    try:
        with _client(s.llm_probe_timeout) as c:
            r = c.get(f"{s.llm_base_url}/models", headers={"Authorization": f"Bearer {s.llm_api_key}"})
        status_code = r.status_code
        if status_code in (401, 403):
            outcome = "auth"
        elif status_code >= 400:
            outcome = "upstream"
        else:
            ids = [m.get("id") for m in (r.json().get("data") or []) if isinstance(m, dict)]
    except httpx.TimeoutException:
        outcome = "timeout"
    except (httpx.HTTPError, ValueError):
        outcome = "network"
    ms = int((time.time() - t0) * 1000)
    log.info("llm probe outcome=%s http=%s ms=%d", outcome, status_code, ms)
    res = {"outcome": outcome, "http_status": status_code, "model_listed": (s.llm_model in ids) if ids else None, "latency_ms": ms,
           "checked_at": utcnow().isoformat()}
    _probe.update(at=now, result=res)
    return res


def _reading(db, fn):
    """Reuse the caller's session inside a request (SQLite: a nested BEGIN IMMEDIATE would wait on it)."""
    if db is not None:
        return fn(db)
    with session_scope() as own:
        return fn(own)


def usage_since(hours: int = 24, space_id: Optional[str] = None, db=None) -> dict:
    from ..models import LlmCall

    def run(db):
        q = select(func.count(), func.coalesce(func.sum(LlmCall.prompt_tokens), 0), func.coalesce(func.sum(LlmCall.completion_tokens), 0)).where(
            LlmCall.created_at >= utcnow() - timedelta(hours=hours), LlmCall.purpose != "probe")
        if space_id:
            q = q.where(LlmCall.space_id == space_id)
        n, pt, ct = db.execute(q).one()
        return {"calls": int(n), "prompt_tokens": int(pt), "completion_tokens": int(ct)}
    return _reading(db, run)


def _last_call(db=None) -> Optional[dict]:
    from ..models import LlmCall

    def run(db):
        c = db.scalar(select(LlmCall).where(LlmCall.purpose != "probe").order_by(LlmCall.created_at.desc()).limit(1))
        if c is None:
            return None
        return {"outcome": c.outcome, "http_status": c.http_status, "purpose": c.purpose, "at": c.created_at.isoformat(),
                "request_id": c.request_id, "latency_ms": c.latency_ms}
    return _reading(db, run)


def status(probe: bool = True, db=None) -> dict:
    """真实可用 / 未配置 / 上游故障 — as shown by /ready, the plan page and /judge."""
    s = get_settings()
    base = {"provider": PROVIDER, "model": s.llm_model or None, "vision_model": s.llm_vision_model or None}
    if not s.llm_configured:
        missing = [n for n, v in (("SAIG_BASE_URL", s.llm_base_url), ("SAIG_API_KEY", s.llm_api_key), ("SAIG_MODEL", s.llm_model)) if not v]
        return {**base, "status": "unconfigured", "label": "未配置", "detail": f"未配置：缺少 {', '.join(missing)}；方案与文案只能用规则引擎（已标注）"}
    last = _last_call(db)
    usage = usage_since(24, db=db)
    out = {**base, "last_call": last, "usage_24h": usage}
    if not probe:
        ok = last is None or last["outcome"] == "ok"
        return {**out, "status": "ok" if ok else "error", "label": "真实可用" if ok else "上游故障",
                "detail": "已配置（服务端适配，密钥不下发前端）"}
    p = _probe_models(s)
    out["probe"] = p
    if p["outcome"] == "auth":
        return {**out, "status": "error", "label": "上游故障", "detail": f"网关鉴权失败（HTTP {p['http_status']}），请检查服务端 SAIG_API_KEY"}
    if p["outcome"] != "ok":
        return {**out, "status": "error", "label": "上游故障", "detail": f"网关不可达或故障（{p['outcome']}{' HTTP ' + str(p['http_status']) if p['http_status'] else ''}）"}
    if p["model_listed"] is False:
        return {**out, "status": "error", "label": "上游故障", "detail": f"网关模型列表中没有 {s.llm_model}（SAIG_MODEL）"}
    detail = f"网关连通、模型 {s.llm_model} 可用（{p['latency_ms']} ms）；密钥只在服务端"
    if last and last["outcome"] not in ("ok",):
        detail += f"；最近一次调用失败：{last['outcome']}{' HTTP ' + str(last['http_status']) if last['http_status'] else ''}"
    return {**out, "status": "ok", "label": "真实可用", "detail": detail}


# ---- prompts (event facts only — never registrant data) ----------------------------

PLAN_SYSTEM = """你是武汉江岸区文化机构的活动策划助手。根据给定的活动约束输出一份可执行的活动策划 JSON，只输出 JSON，不要解释。
字段：
facts{date:"YYYY-MM-DD",start:"HH:MM",end:"HH:MM",location,fee_cents,capacity}（必须与约束逐字一致，用于核对）,
summary(string), objectives(string[]), groups{count,size,note}, roles[{role,owner,duty}],
timeline[{time:"HH:MM",title,owner,detail}]（按时间排序，首项为签到且时间等于签到时间，全部落在签到时间至结束时间之间）,
prep[{id,title,owner,due:"MM-DD",done:false}]（活动前的准备事项，至少 5 项）, equipment[{name,qty,unit,owner,note}],
budget{limit_cents,total_cents,items[{name,qty,unit_cents,subtotal_cents,note}]}（金额单位为分，合计不超过预算上限）,
rain_plan(string[]，至少 2 条), safety_plan(string[]，至少 3 条)。（校验结果由服务端计算，不要输出 checks。）
规则：负责人只能从给定名单中选择；分组数×每组人数必须覆盖名额；若有录音等关键设备，组数不超过设备数；
文中提到日期、费用、名额时必须与约束一致；不得出现任何个人手机号、邮箱。
篇幅：objectives ≤3 条，roles ≤6 个，timeline 6–10 个节点，prep 5–8 项，equipment ≤8 项，budget.items ≤8 项，
rain_plan 2–4 条，safety_plan 3–5 条；每个文字字段不超过 60 字；summary 不超过 120 字。输出紧凑 JSON，不要缩进。"""


def plan_messages(ev, instructions: str) -> List[dict]:
    from ..clock import local
    st, en = local(ev.start_at, ev.timezone), local(ev.end_at, ev.timezone)
    facts = {
        "活动标题": ev.title, "副标题": ev.subtitle, "主题说明": ev.theme, "日期": f"{st:%Y-%m-%d}",
        "开始": f"{st:%H:%M}", "结束": f"{en:%H:%M}", "签到时间": ev.checkin_time or f"{(st - timedelta(minutes=20)):%H:%M}",
        "地点": ev.location, "集合点": ev.meet_point, "费用(分)": ev.fee_cents, "名额": ev.capacity,
        "预算上限(分)": ev.budget_cents, "设备": ev.equipment, "负责人名单": ev.owners,
    }
    user = "活动约束：\n" + json.dumps(facts, ensure_ascii=False, indent=1)
    if instructions:
        user += f"\n补充要求：{instructions}"
    return [{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": user}]


COPY_SYSTEM = """你是武汉江岸区文化机构的新媒体编辑，为一场小型文化活动写宣传文案和海报标语。
只输出 JSON：{"wechat": string, "moments": string, "poster": {"slogan": string, "subtitle": string, "art": string}}。
wechat：公众号推文正文，250–600 字，有标题行、导语、活动亮点、活动信息块（时间/地点/费用与名额/报名方式）和用途告知。
moments：朋友圈文案，60–140 字，口语化。
硬性要求：两段文案都必须原样包含给定的「必须原样出现」各项文字和报名链接；不得编造嘉宾、奖品、赞助或与约束不同的时间地点费用名额；
不得出现任何手机号、邮箱、二维码以外的联系方式；公众号文末写明“报名信息仅用于本次活动签到与通知”。
poster：海报上的创意文字（标题、时间、地点、费用和二维码由系统按活动数据排版，不要写进 poster）。
slogan 是海报底部横幅上的一句号召语，6–16 个字，不含数字、日期、价格和链接；
subtitle 只在活动没有副标题时使用，0–16 个字，不含数字；art 从给定的「可选插画」里选一个 key，带地名的插画只能用于在该地点举办的活动。"""


def copy_messages(ev, must: Dict[str, str], url: str, instructions: str = "") -> List[dict]:
    from .render import POSTER_ART
    art = {k: a["label"] for k, a in POSTER_ART.items()}
    user = ("活动：" + json.dumps({"标题": ev.title, "副标题": ev.subtitle, "主题说明": ev.theme, "集合点": ev.meet_point},
                                 ensure_ascii=False) +
            "\n必须原样出现：" + json.dumps(must, ensure_ascii=False) + f"\n报名链接：{url}" +
            "\n可选插画：" + json.dumps(art, ensure_ascii=False))
    if instructions:
        user += f"\n补充要求：{instructions}"
    return [{"role": "system", "content": COPY_SYSTEM}, {"role": "user", "content": user}]


SUMMARY_SYSTEM = """你是文化活动的复盘助手。根据给定的活动统计，写一页活动小结里的「现场回顾」和「改进建议」。只输出 JSON：
{"review_text": string, "suggestions": [{"text": string, "basis": string}]}。
review_text：80–200 字，客观复述报名、到场、到场率、提醒送达和归档情况，必须写明到场人数和到场率（如 90%）。
suggestions：2–4 条，每条 text 是下次可执行的具体改进（不超过 40 字），basis 写出依据的统计数字（不超过 40 字）。
统计里注明「还没到发送时间」的提醒是按计划尚未发出，不是失败，不要据此提改进建议；
硬性要求：只能使用给定的统计数字，不得编造人数、比例、时长或任何新数字；不写嘉宾、天气等没有给出的事实；
不得出现任何人名、手机号、邮箱。"""


def summary_messages(facts: Dict[str, Any], instructions: str = "") -> List[dict]:
    user = "活动统计（只含汇总数字，不含任何报名人信息）：\n" + json.dumps(facts, ensure_ascii=False, indent=1)
    if instructions:
        user += f"\n补充要求：{instructions}"
    return [{"role": "system", "content": SUMMARY_SYSTEM}, {"role": "user", "content": user}]
