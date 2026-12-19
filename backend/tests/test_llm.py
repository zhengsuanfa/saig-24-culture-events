"""Model gateway service: classification, bounded retries, structured repair, labelled fallback, red line.

The upstream here is a local fake (httpx.MockTransport) injected only in tests — the real gateway is
exercised by scripts/test-real.sh. No test in this file can reach the network.
"""
import dataclasses
import json

import httpx
import pytest

from conftest import worker_drain

V = "/api/v1"


class FakeGateway:
    """Scripted OpenAI-compatible upstream. Each item: (status, body_or_exception, headers)."""

    def __init__(self, script=None, models=("fake-model",)):
        self.script = list(script or [])
        self.requests = []
        self.models = models

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})
        self.requests.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        status, body, headers = self.script.pop(0) if self.script else (500, {"error": "script exhausted"}, {})
        if isinstance(body, Exception):
            raise body
        return httpx.Response(status, json=body, headers=headers or {"x-request-id": f"up-{len(self.requests)}"})


def reply(content, pt=100, ct=50, finish="stop"):
    return (200, {"id": "resp_x", "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}],
                  "usage": {"prompt_tokens": pt, "completion_tokens": ct}}, {"x-request-id": "up-ok"})


@pytest.fixture()
def gateway(monkeypatch):
    from app import config
    from app.services import llm
    s = dataclasses.replace(config.get_settings(), llm_base_url="http://gateway.test/v1", llm_api_key="sk-test-not-a-secret",
                            llm_model="fake-model", llm_max_retries=2, llm_max_repairs=2, llm_rate_per_min=1000,
                            llm_vision_model="")
    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    monkeypatch.setattr(llm, "_sleep", lambda sec: None)
    gw = FakeGateway()
    llm.set_transport(httpx.MockTransport(gw.handler))
    gw.settings = s
    yield gw
    llm.set_transport(None)


def calls_for(request_id):
    from sqlalchemy import select
    from app.db import session_scope
    from app.models import LlmCall
    with session_scope() as db:
        return [(c.outcome, c.http_status, c.attempt) for c in db.scalars(select(LlmCall).where(LlmCall.request_id == request_id).order_by(LlmCall.attempt))]


def test_errors_are_classified_and_retries_bounded(client, gateway):
    from app.errors import AppError
    from app.services import llm
    msgs = [{"role": "user", "content": "hi"}]
    # 401: never retried
    gateway.script = [(401, {"error": "bad key"}, {})]
    with pytest.raises(AppError) as e:
        llm.chat(msgs, purpose="t")
    assert e.value.code == "UPSTREAM_AUTH" and len(gateway.requests) == 1
    assert calls_for(e.value.details["request_id"]) == [("auth", 401, 1)]
    # 403: never retried
    gateway.script, gateway.requests = [(403, {}, {})], []
    with pytest.raises(AppError) as e:
        llm.chat(msgs, purpose="t")
    assert e.value.code == "UPSTREAM_AUTH" and len(gateway.requests) == 1
    # 429 then success: retried once, Retry-After honoured
    gateway.script, gateway.requests = [(429, {}, {"retry-after": "1"}), reply("ok")], []
    r = llm.chat(msgs, purpose="t")
    assert r.content == "ok" and r.attempts == 2 and len(gateway.requests) == 2
    assert calls_for(r.request_id) == [("rate_limited", 429, 1), ("ok", 200, 2)]
    # 5xx: 1 + SAIG_MAX_RETRIES attempts, then a classified error
    gateway.script, gateway.requests = [(503, {}, {})] * 3, []
    with pytest.raises(AppError) as e:
        llm.chat(msgs, purpose="t")
    assert e.value.code == "UPSTREAM_FAILED" and e.value.status == 502 and len(gateway.requests) == 3
    # timeout: bounded too
    gateway.script, gateway.requests = [(0, httpx.ReadTimeout("slow"), {})] * 3, []
    with pytest.raises(AppError) as e:
        llm.chat(msgs, purpose="t")
    assert e.value.code == "UPSTREAM_TIMEOUT" and e.value.status == 504 and len(gateway.requests) == 3
    assert [o for o, _, _ in calls_for(e.value.details["request_id"])] == ["timeout"] * 3
    assert "等待大模型回复超时" in e.value.message and "SAIG_TIMEOUT" in e.value.message and e.value.details["timeout"] == "read"
    # real finding: a 10 s connect timeout was reported as ">120 s"; connect and read timeouts are now named apart
    gateway.script, gateway.requests = [(0, httpx.ConnectTimeout("no connection"), {})] * 3, []
    with pytest.raises(AppError) as e:
        llm.chat(msgs, purpose="t")
    s = llm.get_settings()
    assert e.value.code == "UPSTREAM_TIMEOUT" and e.value.details["timeout"] == "connect" and len(gateway.requests) == 3
    assert f"连接大模型网关超时（>{s.llm_connect_timeout:g} s" in e.value.message and "SAIG_CONNECT_TIMEOUT" in e.value.message
    # other 4xx (e.g. unknown model): not retried
    gateway.script, gateway.requests = [(404, {"error": "model not found"}, {})], []
    with pytest.raises(AppError) as e:
        llm.chat(msgs, purpose="t")
    assert e.value.code == "UPSTREAM_REJECTED" and len(gateway.requests) == 1
    # every attempt carried our requestId; the call log holds no key and no prompt text
    from sqlalchemy import select
    from app.db import session_scope
    from app.models import LlmCall
    with session_scope() as db:
        dumped = json.dumps([{k: getattr(c, k) for k in ("purpose", "model", "outcome", "request_id", "upstream_request_id")}
                             for c in db.scalars(select(LlmCall))], ensure_ascii=False)
    assert "sk-test-not-a-secret" not in dumped


def test_system_prompt_multi_turn_and_vision_routing(client, gateway):
    from app.errors import AppError
    from app.services import llm
    gateway.script = [reply("第二轮回答")]
    turns = [{"role": "user", "content": "第一问"}, {"role": "assistant", "content": "第一答"}, {"role": "user", "content": "第二问"}]
    r = llm.chat(turns, purpose="t", system="你是策划助手")
    body = gateway.requests[-1]["body"]
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]
    assert body["messages"][0]["content"] == "你是策划助手" and r.content == "第二轮回答"
    assert gateway.requests[-1]["headers"]["x-request-id"] == r.request_id
    # image understanding needs the vision model; unconfigured → explicit error, no request
    n = len(gateway.requests)
    with pytest.raises(AppError) as e:
        llm.chat([{"role": "user", "content": "这张照片是什么"}], purpose="t", images=["data:image/png;base64,AAAA"])
    assert e.value.code == "UNCONFIGURED" and len(gateway.requests) == n
    gateway.settings.llm_vision_model = "fake-vl"
    gateway.script = [reply("一条老街")]
    llm.chat([{"role": "user", "content": "这张照片是什么"}], purpose="t", images=["data:image/png;base64,AAAA"])
    body = gateway.requests[-1]["body"]
    assert body["model"] == "fake-vl" and body["messages"][-1]["content"][1]["type"] == "image_url"


def test_rate_limit_and_pii_guard_block_before_any_request(client, gateway):
    from app.errors import AppError
    from app.services import llm
    gateway.script = [(401, {}, {})]
    # personal contact data is refused before anything is sent
    for text in ("请联系 someone@example.com", "电话 13812345678"):
        with pytest.raises(AppError) as e:
            llm.chat([{"role": "user", "content": text}], purpose="t")
        assert e.value.code == "PII_BLOCKED"
    assert gateway.requests == []
    gateway.settings.llm_rate_per_min = 0
    with pytest.raises(AppError) as e:
        llm.chat([{"role": "user", "content": "hi"}], purpose="t")
    assert e.value.code == "LLM_RATE_LIMITED" and e.value.status == 429 and gateway.requests == []


def _event(event_id):
    from app.db import session_scope
    from app.models import Event
    with session_scope() as db:
        ev = db.get(Event, event_id)
        db.expunge(ev)
        return ev


def _model_plan(ev, **fact_overrides):
    from app.clock import local
    from app.services import planner
    raw = planner.rules_plan(ev)
    st, en = local(ev.start_at, ev.timezone), local(ev.end_at, ev.timezone)
    raw["facts"] = {"date": f"{st:%Y-%m-%d}", "start": f"{st:%H:%M}", "end": f"{en:%H:%M}", "location": ev.location,
                    "fee_cents": ev.fee_cents, "capacity": ev.capacity, **fact_overrides}
    raw["summary"] = "模型版：" + raw["summary"]
    raw["checks"] = ["模型自填的校验结论（服务端不采信）"]  # real-gateway finding: must not cost a repair turn
    return json.dumps(raw, ensure_ascii=False)


def _job(client, h, j):
    worker_drain(3)
    return client.get(f"{V}/jobs/{j['id']}", headers=h).json()


def test_model_plan_is_validated_repaired_and_labelled(client, demo, gateway):
    h, eid = demo["h"], demo["event_id"]
    ev = _event(eid)
    # first answer contradicts the event (capacity), the repair turn fixes it
    gateway.script = [reply(_model_plan(ev, capacity=30), 900, 1200), reply(_model_plan(ev), 2100, 1150)]
    j = client.post(f"{V}/events/{eid}/plan", json={"engine": "llm", "instructions": "结尾留出集体回听"}, headers=h).json()
    j = _job(client, h, j)
    assert j["status"] == "succeeded", j
    second = gateway.requests[1]["body"]["messages"]
    assert second[-2]["role"] == "assistant" and "facts.capacity" in second[-1]["content"]  # multi-turn repair
    assert all(r["body"]["response_format"] == {"type": "json_object"} for r in gateway.requests)
    plan = client.get(f"{V}/events/{eid}/plan", headers=h).json()
    rev = plan["revision"]
    assert rev["source"] == "llm" and rev["engine_label"] == "模型生成 · fake-model" and rev["validation"]["ok"]
    assert rev["plan"]["summary"].startswith("模型版")
    meta = j["result"]["llm"]
    assert meta["calls"] == 2 and meta["prompt_tokens"] == 3000 and meta["completion_tokens"] == 2350
    assert len(meta["repairs"]) == 1 and meta["request_ids"][0].startswith("llmreq_")
    assert "facts" not in rev["plan"]
    # the plan stays editable and versioned like any other
    edited = dict(rev["plan"])
    edited["summary"] = rev["plan"]["summary"] + "（人工微调）"
    r = client.put(f"{V}/events/{eid}/plan", json={"plan": edited, "note": "人工编辑"}, headers=h)
    assert r.status_code == 200 and r.json()["source"] == "manual" and r.json()["no"] == rev["no"] + 1


def test_model_output_that_never_validates_fails_or_degrades_with_a_label(client, demo, gateway):
    h, eid = demo["h"], demo["event_id"]
    ev = _event(eid)
    bad = _model_plan(ev, fee_cents=9900)
    n0 = len(client.get(f"{V}/events/{eid}/plan", headers=h).json()["revisions"])
    gateway.script = [reply(bad)] * 3 + [reply("这不是 JSON")]
    j = _job(client, h, client.post(f"{V}/events/{eid}/plan", json={"engine": "llm"}, headers=h).json())
    assert j["status"] == "failed" and j["error"]["code"] == "LLM_INVALID_OUTPUT"
    assert len(gateway.requests) == 3  # 1 + SAIG_MAX_REPAIRS, then stop
    assert j["error"]["details"]["llm"]["calls"] == 3 and "facts.fee_cents" in j["error"]["details"]["errors"][0]
    assert len(client.get(f"{V}/events/{eid}/plan", headers=h).json()["revisions"]) == n0  # nothing saved silently
    # explicit opt-in fallback: rules plan, labelled as a degradation, with the reason recorded
    gateway.script, gateway.requests = [(503, {}, {})] * 3, []
    j = _job(client, h, client.post(f"{V}/events/{eid}/plan", json={"engine": "llm", "fallback_rules": True}, headers=h).json())
    assert j["status"] == "succeeded" and j["result"]["engine_label"] == "规则引擎（模型失败后降级）"
    assert j["result"]["llm"]["fallback_reason"]["code"] == "UPSTREAM_FAILED"
    rev = client.get(f"{V}/events/{eid}/plan", headers=h).json()["revision"]
    assert rev["source"] == "rules" and rev["engine_label"] == "规则引擎（模型失败后降级）"


def test_registrant_data_never_reaches_the_model(client, demo, gateway):
    """Red line: the demo event has 20 registrations; nothing of theirs is in any model request."""
    from sqlalchemy import select
    from app.db import session_scope
    from app.models import Registration
    h, eid = demo["h"], demo["event_id"]
    with session_scope() as db:
        regs = [(r.alias, r.contact_norm) for r in db.scalars(select(Registration).where(Registration.event_id == eid))]
    assert len(regs) == 20
    ev = _event(eid)
    gateway.script = [reply(_model_plan(ev))]
    assert _job(client, h, client.post(f"{V}/events/{eid}/plan", json={"engine": "llm"}, headers=h).json())["status"] == "succeeded"
    sent = json.dumps([r["body"] for r in gateway.requests], ensure_ascii=False)
    assert not [c for _, c in regs if c and c in sent]
    assert not [a for a, _ in regs if a and a in sent]


def _model_copy(ev, drop_fee=False, poster=None):
    from app.services import materials
    view = materials.draft_view(ev)
    rules = materials.generate_copy(ev, view)
    wechat = rules["wechat"] + "\n\n街巷的声音每天都在变化，这次我们带上录音设备，一起把它们留下来，做成一张可以回听的声音地图。" * 2
    if drop_fee:
        wechat = wechat.replace(materials.fee_text(ev.fee_cents), "")
    poster = poster if poster is not None else {"slogan": "带上耳朵，去听老街的声音", "subtitle": "", "art": "street"}
    return json.dumps({"wechat": wechat, "moments": rules["moments"], "poster": poster}, ensure_ascii=False)


def test_model_copy_is_checked_against_event_facts_and_labelled(client, demo, gateway):
    h, eid = demo["h"], demo["event_id"]
    ev = _event(eid)
    gateway.script = [reply(_model_copy(ev, drop_fee=True)), reply(_model_copy(ev))]
    j = _job(client, h, client.post(f"{V}/events/{eid}/copy", json={"engine": "llm"}, headers=h).json())
    assert j["status"] == "succeeded", j
    assert "费用" in gateway.requests[1]["body"]["messages"][-1]["content"]  # repair named the missing fact
    m = client.get(f"{V}/events/{eid}/materials", headers=h).json()
    assert m["copy"]["source"] == "模型生成 · fake-model" and m["copy"]["engine"] == "llm"
    assert m["copy"]["llm"]["calls"] == 2
    # the same call gave the poster's banner line + art; the copy job re-rendered the poster with it
    worker_drain(3)
    png = next(i for i in client.get(f"{V}/events/{eid}/materials", headers=h).json()["items"] if i["kind"] == "poster_png")
    assert png["meta"]["poster_copy"]["source"] == "llm" and "带上耳朵，去听老街的声音" in png["meta"]["texts"]
    # regenerating poster files keeps consistent model copy (no new model call) …
    r = client.post(f"{V}/events/{eid}/materials", headers=h).json()
    assert r["copy_job"] is None
    assert _job(client, h, r)["status"] == "succeeded"
    assert client.get(f"{V}/events/{eid}/materials", headers=h).json()["copy"]["engine"] == "llm"
    # … but once the time changes the model copy no longer matches → at once replaced by the labelled rules
    # template, and (model configured) a new model copy job is queued
    r = client.patch(f"{V}/events/{eid}", json={"start_at": "2026-12-27T14:00:00+08:00", "end_at": "2026-12-27T17:00:00+08:00"}, headers=h)
    assert r.status_code == 200, r.text
    ev = _event(eid)
    gateway.script = [(500, {"error": "down"}, {})] * 3  # that model call fails → the rules copy stays, labelled
    r = client.post(f"{V}/events/{eid}/materials", headers=h).json()
    assert r["copy_job"] and r["copy_job"]["kind"] == "copy.generate"
    assert _job(client, h, r)["status"] == "succeeded"
    worker_drain(3)
    m = client.get(f"{V}/events/{eid}/materials", headers=h).json()
    assert m["copy"]["engine"] == "rules" and m["copy"]["source"].startswith("规则模板") and "12.27" in m["copy"]["moments"]
    assert m["copy_job"]["status"] == "failed" and m["copy_job"]["error"]["code"] == "UPSTREAM_FAILED"
    png = next(i for i in m["items"] if i["kind"] == "poster_png")
    assert png["meta"]["poster_copy"]["source"] == "rules"


def test_model_poster_lines_are_validated(client, demo, gateway):
    """The model's poster line may not carry numbers/prices/links, and a place-bound picture only fits its place."""
    from app.services import materials
    h, eid = demo["h"], demo["event_id"]
    ev = _event(eid)
    bad = _model_copy(ev, poster={"slogan": "12月26日免费听老街", "subtitle": "", "art": "nowhere"})
    gateway.script = [reply(bad), reply(_model_copy(ev))]
    j = _job(client, h, client.post(f"{V}/events/{eid}/copy", json={"engine": "llm"}, headers=h).json())
    assert j["status"] == "succeeded", j
    repair = gateway.requests[1]["body"]["messages"][-1]["content"]
    assert "poster.slogan" in repair and "poster.art" in repair
    # a street sign of 黎黄陂路 is refused for an event held elsewhere
    view = {**materials.draft_view(ev), "title": "江滩夜听", "location": "汉口江滩", "meet_point": ""}
    assert materials.art_allowed("street", ev, view) is False and materials.art_allowed("waveform", ev, view) is True
    assert materials.rules_art(ev, view) == "waveform"


def test_status_states_and_ping_endpoint(client, demo, gateway):
    from app.services import llm
    st = client.get(f"{V}/llm/status").json()
    assert st["status"] == "ok" and st["label"] == "真实可用" and "sk-test" not in json.dumps(st)
    gateway.script = [reply("SAIG OK", 63, 3)]
    r = client.post(f"{V}/llm/ping", headers=demo["h"]).json()
    assert r["ok"] is True and r["reply"] == "SAIG OK" and r["usage"] == {"prompt_tokens": 63, "completion_tokens": 3}
    assert r["request_id"].startswith("llmreq_") and gateway.requests[-1]["body"]["messages"][-1]["content"] == "只回复 SAIG OK"
    assert client.post(f"{V}/llm/ping").status_code == 401  # public visitors cannot spend model calls
    # a model name the gateway does not list, or a rejected key, is reported as 上游故障
    llm.set_transport(httpx.MockTransport(FakeGateway(models=("other",)).handler))
    st = client.get(f"{V}/llm/status").json()
    assert st["status"] == "error" and st["label"] == "上游故障" and "fake-model" in st["detail"]
    llm.set_transport(httpx.MockTransport(lambda req: httpx.Response(401, json={})))
    st = client.get(f"{V}/ready").json()["checks"]["llm"]
    assert st["label"] == "上游故障" and "鉴权失败" in st["detail"]


def test_unconfigured_is_explicit_everywhere(client, demo):
    st = client.get(f"{V}/llm/status").json()
    assert st["status"] == "unconfigured" and st["label"] == "未配置"
    for path, body in ((f"/events/{demo['event_id']}/plan", {"engine": "llm"}), (f"/events/{demo['event_id']}/copy", {"engine": "llm"}),
                       ("/llm/ping", None)):
        r = client.post(V + path, json=body, headers=demo["h"])
        assert r.status_code == 503 and r.json()["error"]["code"] == "UNCONFIGURED", path


def test_truncated_output_is_detected_and_retried_concisely(client, demo, gateway):
    """Real gateway finding: a long plan hit max_tokens (finish_reason=length) → incomplete JSON.
    The truncation is named, the truncated text is not resent, and a concise retry is requested."""
    h, eid = demo["h"], demo["event_id"]
    ev = _event(eid)
    full = _model_plan(ev)
    gateway.script = [reply(full[: len(full) // 2], 800, 8000, finish="length"), reply(full, 900, 3000)]
    j = _job(client, h, client.post(f"{V}/events/{eid}/plan", json={"engine": "llm"}, headers=h).json())
    assert j["status"] == "succeeded", j
    assert "被截断" in j["result"]["llm"]["repairs"][0]["errors"][0]
    retry = gateway.requests[1]["body"]["messages"]
    assert retry[-2]["content"] == "（上一版输出过长，已被截断）" and "精简" in retry[-1]["content"]
    assert len(json.dumps(retry, ensure_ascii=False)) < len(full)  # the truncated half is not resent


def test_failed_probe_is_retried_soon_and_good_probe_is_reused(client, gateway, monkeypatch):
    """Real finding (dev restart): one GET /models timeout kept the model at 上游故障 for 5 minutes although
    the gateway answered in <1 s right after. A failure is now reused only SAIG_PROBE_TTL_FAIL seconds,
    a success SAIG_PROBE_TTL_OK seconds (both from settings, not constants)."""
    import types

    from app.services import llm

    clock = [1_000_000.0]
    monkeypatch.setattr(llm, "time", types.SimpleNamespace(time=lambda: clock[0]))
    probes, state = [], {"fail": True}

    def handler(req):
        if req.url.path.endswith("/models"):
            probes.append(clock[0])
            if state["fail"]:
                raise httpx.ReadTimeout("slow gateway", request=req)
            return httpx.Response(200, json={"data": [{"id": "fake-model"}]})
        return httpx.Response(500, json={})

    llm.set_transport(httpx.MockTransport(handler))
    s = llm.get_settings()
    assert s.llm_probe_ttl_fail < s.llm_probe_ttl_ok
    st = client.get(f"{V}/llm/status").json()
    assert st["label"] == "上游故障" and "timeout" in st["detail"]
    state["fail"] = False
    clock[0] += s.llm_probe_ttl_fail - 1
    assert client.get(f"{V}/llm/status").json()["label"] == "上游故障" and len(probes) == 1  # still the cached failure
    clock[0] += 2
    assert client.get(f"{V}/llm/status").json()["label"] == "真实可用" and len(probes) == 2  # re-probed after the short TTL
    state["fail"] = True
    clock[0] += s.llm_probe_ttl_ok - 1
    assert client.get(f"{V}/llm/status").json()["label"] == "真实可用" and len(probes) == 2  # a good result is reused
    clock[0] += 2
    assert client.get(f"{V}/llm/status").json()["label"] == "上游故障" and len(probes) == 3


def test_backoff_comes_from_settings(gateway, monkeypatch):
    """Backoff base and cap are settings (SAIG_BACKOFF_BASE / SAIG_BACKOFF_MAX), not constants; Retry-After is capped too."""
    import dataclasses

    from app.services import llm
    s = dataclasses.replace(llm.get_settings(), llm_backoff_base=3.0, llm_backoff_max=7.0)
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    monkeypatch.setattr(llm.random, "random", lambda: 0.0)
    assert [llm._backoff(a, None) for a in (1, 2, 3)] == [3.0, 6.0, 7.0]
    assert llm._backoff(1, "30") == 7.0 and llm._backoff(1, "2") == 2.0


# ---- engines: the model by default when configured, rules only as a labelled fallback ---------------------

def _with(gateway, monkeypatch, **kw):
    """Replace the patched settings with extra fields (engine switches etc.)."""
    from app import config
    from app.services import llm
    s = dataclasses.replace(gateway.settings, **kw)
    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(llm, "get_settings", lambda: s)
    gateway.settings = s
    return s


def _checked_in_demo(client, demo):
    h = demo["h"]
    r = client.post(f"{V}/demo/sessions/{demo['demo_id']}/fixture-checkins", headers=h)
    assert r.status_code == 200, r.text
    # let confirmations and their receipts settle: an AI summary is tied to these exact numbers (later receipts
    # would correctly mark it stale)
    import time
    eid = demo["event_id"]
    for _ in range(40):
        worker_drain(1)
        c = client.get(f"{V}/events/{eid}/report", headers=h).json()["stats"]["reminders"]["confirmation"]
        if c["targets"] and c["delivered"] == c["targets"]:
            break
        time.sleep(0.25)
    return h, eid


def test_engine_settings_resolve_and_are_reported(client, gateway, monkeypatch):
    from app.config import _engine, resolve_engine
    assert resolve_engine("auto") == "llm" and resolve_engine("rules") == "rules"
    with pytest.raises(ValueError):
        _engine("gpt")
    st = client.get(f"{V}/llm/status").json()
    assert st["engines"] == {"default": "llm", "demo": "llm", "judge_plan": "llm", "auto_copy": True}
    _with(gateway, monkeypatch, llm_api_key="")  # unconfigured → auto falls back to the (labelled) rules engine
    assert client.get(f"{V}/llm/status").json()["engines"]["default"] == "rules"


def test_summary_is_written_by_model_from_aggregates_and_numbers_are_checked(client, demo, gateway):
    h, eid = _checked_in_demo(client, demo)
    rep = client.get(f"{V}/events/{eid}/report", headers=h).json()
    assert rep["summary_source"]["engine"] == "rules" and rep["summary_source"]["label"].startswith("规则模板")
    st = rep["stats"]
    rate = round(st["attendance_rate"] * 100)
    invented = {"review_text": f"本次共有 {st['registered']} 人报名，{st['arrived']} 人到场，到场率 {rate}%，平均停留 47 分钟，大家都很投入，现场采集十分顺利。",
                "suggestions": [{"text": "提前一天再发一次提醒", "basis": f"未到 {st['absent']} 人"},
                                {"text": "为成果分享多留时间", "basis": f"归档 {st['sounds']['total']} 份"}]}
    good = {**invented, "review_text": invented["review_text"].replace("平均停留 47 分钟，", "")}
    gateway.script = [reply(json.dumps(invented, ensure_ascii=False)), reply(json.dumps(good, ensure_ascii=False))]
    j = client.post(f"{V}/events/{eid}/report/generate", json={}, headers=h)
    assert j.status_code == 202, j.text
    assert _job(client, h, j.json())["status"] == "succeeded"
    sent = json.dumps(gateway.requests[0]["body"], ensure_ascii=False)
    assert "@" not in sent and "invalid" not in sent  # aggregates only: no contacts or names reach the model
    assert "还没到发送时间" in sent  # demo clock is before the day-before-14:00 reminder: say so, so 0/20 is not read as a failure
    assert "47" in gateway.requests[1]["body"]["messages"][-1]["content"]  # invented number named in the repair turn
    rep = client.get(f"{V}/events/{eid}/report", headers=h).json()
    assert rep["summary_source"]["engine"] == "llm" and rep["summary_source"]["label"] == "AI 生成 · fake-model"
    assert rep["review_text"] == good["review_text"] and rep["suggestions"] == good["suggestions"]
    # the numbers change (one more cancellation) → the model text is stale → rules template again, labelled
    from app.db import session_scope
    from app.models import Registration
    with session_scope() as db:
        r = db.query(Registration).filter(Registration.event_id == eid, Registration.status == "active").first()
        r.status = "cancelled"
    rep = client.get(f"{V}/events/{eid}/report", headers=h).json()
    assert rep["summary_source"]["engine"] == "rules" and rep["summary_source"]["stale_ai"] is True


def test_summary_failure_falls_back_to_labelled_template_in_pdf(client, demo, gateway):
    h, eid = _checked_in_demo(client, demo)
    gateway.script = [(500, {"error": "down"}, {})] * 3
    j = client.post(f"{V}/events/{eid}/report/pdf", headers=h).json()
    j = _job(client, h, j)
    assert j["status"] == "succeeded", j  # the PDF is still produced …
    assert j["result"]["summary_source"]["engine"] == "rules" and "HTTP 500" in j["result"]["ai_error"]
    rep = client.get(f"{V}/events/{eid}/report", headers=h).json()
    assert rep["summary_source"]["ai_error"] and "HTTP 500" in rep["summary_source"]["ai_error"]  # … and says why
    pdf = client.get(f"{V}{j['result']['material']['download_url']}", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    from app.judge.runner import pdf_text
    assert "规则模板" in pdf_text(pdf.content)


def test_report_pdf_skips_model_when_rules_engine_configured(client, demo, gateway, monkeypatch):
    h, eid = _checked_in_demo(client, demo)
    _with(gateway, monkeypatch, engine_default="rules")
    j = _job(client, h, client.post(f"{V}/events/{eid}/report/pdf", headers=h).json())
    assert j["status"] == "succeeded" and gateway.requests == []


def test_publish_queues_model_copy_and_rules_engine_does_not(client, demo, gateway, monkeypatch):
    h, eid = demo["h"], demo["event_id"]
    r = client.patch(f"{V}/events/{eid}", json={"start_at": "2026-12-26T15:00:00+08:00"}, headers=h)
    assert r.status_code == 200
    r = client.post(f"{V}/events/{eid}/publish", headers=h).json()
    assert r["copy_job"] and r["copy_job"]["kind"] == "copy.generate"
    ev = _event(eid)
    gateway.script = [reply(_model_copy(ev))]
    worker_drain(4)
    m = client.get(f"{V}/events/{eid}/materials", headers=h).json()
    assert m["copy"]["engine"] == "llm" and "15:00" in m["copy"]["wechat"]
    _with(gateway, monkeypatch, engine_default="rules")
    client.patch(f"{V}/events/{eid}", json={"start_at": "2026-12-26T16:00:00+08:00"}, headers=h)
    assert client.post(f"{V}/events/{eid}/publish", headers=h).json()["copy_job"] is None


def test_demo_load_uses_model_and_falls_back_labelled(client, gateway):
    gateway.script = [(500, {"error": "down"}, {})] * 3 + [(500, {"error": "down"}, {})] * 3
    d = client.post(f"{V}/demo/sessions").json()
    h = {"Authorization": f"Bearer {d['token']}"}
    worker_drain(4)
    plan = client.get(f"{V}/events/{d['event_id']}/plan", headers=h).json()
    rev = plan["revision"]
    assert rev["source"] == "rules" and "降级" in rev["engine_label"]  # the model was asked first, failure labelled
    assert rev["llm"]["fallback_reason"]["code"] == "UPSTREAM_FAILED"
    m = client.get(f"{V}/events/{d['event_id']}/materials", headers=h).json()
    assert m["copy_job"]["status"] == "failed" and m["copy"]["source"].startswith("规则模板")


def test_model_jobs_do_not_block_fast_jobs(client, demo, gateway):
    from app.services import jobs as jobsvc
    h, eid = demo["h"], demo["event_id"]
    slow = client.post(f"{V}/events/{eid}/plan", json={"engine": "llm"}, headers=h).json()
    fast = client.post(f"{V}/events/{eid}/materials", headers=h).json()
    assert jobsvc.claim_next("t-fast", lane="fast") == fast["id"]  # the queued model job is skipped by the fast lane
    assert jobsvc.claim_next("t-model", lane="model") == slow["id"]
    assert jobsvc.is_model_job("report.pdf", {"ai": True}) and not jobsvc.is_model_job("plan.generate", {"engine": "rules"})
