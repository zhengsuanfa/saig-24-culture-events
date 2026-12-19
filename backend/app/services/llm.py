"""OpenAI-compatible chat-completions adapter for plan/copy generation.
Configured only through SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL (server side).
When unconfigured every call raises Unconfigured — there is no silent fallback."""
from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List

import httpx

from ..config import get_settings
from ..errors import AppError, Unconfigured, Upstream

_last_status: Dict[str, Any] = {"status": None, "detail": "", "at": 0.0}


def status() -> dict:
    s = get_settings()
    if not s.llm_configured:
        missing = [n for n, v in (("SAIG_BASE_URL", s.llm_base_url), ("SAIG_API_KEY", s.llm_api_key), ("SAIG_MODEL", s.llm_model)) if not v]
        return {"status": "unconfigured", "detail": f"未配置：缺少 {', '.join(missing)}", "provider": "openai-compatible", "model": s.llm_model or None}
    if _last_status["status"] == "error":
        return {"status": "error", "detail": _last_status["detail"], "provider": "openai-compatible", "model": s.llm_model}
    return {"status": "ok", "detail": "已配置（服务端适配，密钥不下发前端）" + ("；最近一次调用成功" if _last_status["status"] == "ok" else ""),
            "provider": "openai-compatible", "model": s.llm_model}


def _extract_json(text: str) -> Any:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < 0:
        raise AppError("模型未返回 JSON", code="LLM_INVALID_OUTPUT", status=502)
    return json.loads(text[start:end + 1])


def chat_json(messages: List[dict], max_tokens: int = 3000) -> Any:
    s = get_settings()
    if not s.llm_configured:
        raise Unconfigured("大模型未配置：需要在 .env 设置 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL", code="UNCONFIGURED")
    url = f"{s.llm_base_url}/chat/completions"
    body = {"model": s.llm_model, "messages": messages, "temperature": 0.4, "max_tokens": max_tokens}
    t0 = time.time()
    try:
        r = httpx.post(url, json=body, headers={"Authorization": f"Bearer {s.llm_api_key}"}, timeout=s.llm_timeout)
    except httpx.TimeoutException:
        _last_status.update(status="error", detail="上游超时", at=time.time())
        raise Upstream("大模型网关超时", code="UPSTREAM_FAILED")
    except httpx.HTTPError as e:
        _last_status.update(status="error", detail=f"连接失败：{type(e).__name__}", at=time.time())
        raise Upstream(f"大模型网关连接失败：{type(e).__name__}", code="UPSTREAM_FAILED")
    if r.status_code >= 400:
        _last_status.update(status="error", detail=f"HTTP {r.status_code}", at=time.time())
        raise Upstream(f"大模型网关返回 HTTP {r.status_code}", code="UPSTREAM_FAILED")
    try:
        content = r.json()["choices"][0]["message"]["content"]
        data = _extract_json(content)
    except (KeyError, IndexError, ValueError, json.JSONDecodeError) as e:
        _last_status.update(status="error", detail="输出无法解析", at=time.time())
        raise AppError(f"模型输出无法解析为 JSON：{type(e).__name__}", code="LLM_INVALID_OUTPUT", status=502)
    _last_status.update(status="ok", detail=f"{int((time.time() - t0) * 1000)} ms", at=time.time())
    return data


PLAN_SYSTEM = """你是武汉江岸区文化机构的活动策划助手。根据给定的活动约束输出一份可执行的活动策划 JSON，只输出 JSON，不要解释。
字段：summary(string), objectives(string[]), groups{count,size,note}, roles[{role,owner,duty}],
timeline[{time:"HH:MM",title,owner,detail}] (按时间排序，首项为签到，全部落在签到时间至结束时间之间),
prep[{id,title,owner,due:"MM-DD",done:false}], equipment[{name,qty,unit,owner,note}],
budget{limit_cents,total_cents,items[{name,qty,unit_cents,subtotal_cents,note}]} (金额单位为分，合计不超过上限),
rain_plan(string[]), safety_plan(string[]), checks([])。
负责人只能从给定名单中选择；分组数×每组人数必须覆盖名额，若有录音等关键设备，组数不超过设备数。"""


def plan_messages(ev, instructions: str) -> List[dict]:
    from ..clock import local
    st, en = local(ev.start_at, ev.timezone), local(ev.end_at, ev.timezone)
    facts = {
        "活动标题": ev.title, "副标题": ev.subtitle, "主题说明": ev.theme, "日期": f"{st:%Y-%m-%d}",
        "开始": f"{st:%H:%M}", "结束": f"{en:%H:%M}", "签到时间": ev.checkin_time or "开始前20分钟",
        "地点": ev.location, "集合点": ev.meet_point, "费用(分)": ev.fee_cents, "名额": ev.capacity,
        "预算上限(分)": ev.budget_cents, "设备": ev.equipment, "负责人名单": ev.owners,
    }
    user = "活动约束：\n" + json.dumps(facts, ensure_ascii=False, indent=1)
    if instructions:
        user += f"\n补充要求：{instructions}"
    return [{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": user}]
