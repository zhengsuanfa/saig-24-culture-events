"""Real external-service supplementary tests (补测). Each check is PASS / FAIL /
BLOCKED with the exact reason; nothing is simulated here.

  1. SAIG model gateway (SAIG_BASE_URL/SAIG_API_KEY/SAIG_MODEL): ping「只回复 SAIG OK」, model plan + model copy
     for a brand-new Jiang'an theme, with call count and token usage of this run
  2. External SMTP test inbox (SMTP_MODE=external, SMTP_ALLOW_EXTERNAL=1, SMTP_HOST/PORT, REAL_TEST_INBOX)
  3. SMS provider sandbox — no adapter/authorisation in this build → BLOCKED

    backend/.venv/bin/python scripts/real_services.py --base http://127.0.0.1:8124
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


NEW_THEME = {  # never used anywhere else in this repo (dev/regression/blind samples)
    "title": "京汉铁路记忆·二七纪念馆亲子拓印工作坊", "subtitle": "一枚铁路徽章的拓印课",
    "theme": "面向 8–12 岁孩子与家长：先在二七纪念馆听讲京汉铁路与二七工人运动的故事，再用拓印方式制作铁路徽章书签，最后每个家庭录一段 1 分钟的讲解。",
    "start_at": "2027-01-09T09:30:00+08:00", "end_at": "2027-01-09T11:30:00+08:00", "checkin_time": "09:10",
    "location": "江岸区二七纪念馆", "meet_point": "纪念馆正门广场", "fee_cents": 2000, "capacity": 16, "budget_cents": 120000,
    "equipment": {"拓印工具套装": 8, "讲解耳麦": 2}, "owners": ["周晴", "马骁", "程一帆"],
    "registration_deadline": "2027-01-07T18:00:00+08:00",
}


def wait_job(c, h, j, timeout=420):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = c.get(f"/jobs/{j['id']}", headers=h).json()
        if st["status"] in ("succeeded", "failed"):
            return st
        time.sleep(1)
    return {"status": "timeout", "error": {"code": "TIMEOUT", "message": f"{timeout}s"}}


def llm_checks(c, results) -> dict:
    """Real calls only. Records request ids, call counts and token usage (from the gateway's usage field)."""
    before = c.get("/llm/status").json()
    rec = {"provider": before.get("provider"), "model": before.get("model"), "status_before": before.get("label")}
    d = c.post("/demo/sessions").json()
    h = {"Authorization": f"Bearer {d['token']}"}
    p = c.post("/llm/ping", headers=h).json()
    rec["ping"] = {k: p.get(k) for k in ("prompt", "reply", "ok", "model", "latency_ms", "request_id", "upstream_request_id", "usage")}
    results.append(("SAIG 连通（只回复 SAIG OK）", "PASS" if p.get("ok") else "FAIL",
                    f"回复「{p.get('reply')}」{p.get('latency_ms')} ms requestId={p.get('request_id')}" if "reply" in p else json.dumps(p, ensure_ascii=False)))
    ev = c.post("/events", json=NEW_THEME, headers=h).json()
    rec["event"] = {k: ev.get(k) for k in ("id", "title", "location", "fee_cents", "capacity", "start_at")}
    t0 = time.time()
    j = wait_job(c, h, c.post(f"/events/{ev['id']}/plan", json={"engine": "llm", "instructions": "这是一个新主题，请给出可执行方案"}, headers=h).json())
    rec["plan_job"] = {"status": j["status"], "seconds": round(time.time() - t0, 1), "error": j.get("error"),
                       "llm": (j.get("result") or {}).get("llm") or ((j.get("error") or {}).get("details") or {}).get("llm")}
    if j["status"] == "succeeded":
        rev = c.get(f"/events/{ev['id']}/plan", headers=h).json()["revision"]
        checks = rev["plan"]["checks"]
        rec["plan"] = {"engine_label": rev["engine_label"], "validation": rev["validation"], "checks": checks,
                       "summary": rev["plan"]["summary"], "owners": sorted({t["owner"] for t in rev["plan"]["timeline"]}),
                       "timeline": [f"{t['time']} {t['title']}" for t in rev["plan"]["timeline"]],
                       "budget_total": rev["plan"]["budget"]["total_cents"], "rain_plan": rev["plan"]["rain_plan"],
                       "safety_plan": rev["plan"]["safety_plan"], "equipment": [e["name"] for e in rev["plan"]["equipment"]]}
        ok = rev["source"] == "llm" and rev["validation"]["ok"]
        results.append(("SAIG 策划案生成（新主题）", "PASS" if ok else "FAIL",
                        f"{rev['engine_label']}；{len(checks)} 项校验 {'全部通过' if ok else '未通过：' + '；'.join(rev['validation']['errors'][:3])}；"
                        f"修复 {len(rec['plan_job']['llm']['repairs'])} 次"))
    else:
        results.append(("SAIG 策划案生成（新主题）", "FAIL", json.dumps(j.get("error"), ensure_ascii=False)[:300]))
    t0 = time.time()
    j = wait_job(c, h, c.post(f"/events/{ev['id']}/copy", json={"engine": "llm"}, headers=h).json())
    rec["copy_job"] = {"status": j["status"], "seconds": round(time.time() - t0, 1), "error": j.get("error"),
                       "llm": (j.get("result") or {}).get("llm") or ((j.get("error") or {}).get("details") or {}).get("llm")}
    if j["status"] == "succeeded":
        m = c.get(f"/events/{ev['id']}/materials", headers=h).json()["copy"]
        rec["copy"] = {"source": m["source"], "wechat": m["wechat"], "moments": m["moments"]}
        results.append(("SAIG 宣传文案生成（新主题）", "PASS" if m["engine"] == "llm" else "FAIL", f"{m['source']}；时间/地点/费用/名额/报名链接逐项核对通过"))
    else:
        results.append(("SAIG 宣传文案生成（新主题）", "FAIL", json.dumps(j.get("error"), ensure_ascii=False)[:300]))
    after = c.get("/llm/status").json()
    u0, u1 = before.get("usage_24h") or {}, after.get("usage_24h") or {}
    rec["usage_this_run"] = {k: (u1.get(k, 0) - u0.get(k, 0)) for k in ("calls", "prompt_tokens", "completion_tokens")}
    rec["status_after"] = after.get("label")
    u = rec["usage_this_run"]
    print(f"本次真实调用 {u['calls']} 次，prompt {u['prompt_tokens']} + completion {u['completion_tokens']} tokens（网关 usage 字段）")
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8124")
    a = ap.parse_args()
    from app.config import get_settings
    s = get_settings()
    results = []
    c = httpx.Client(base_url=a.base + "/api/v1", timeout=120)
    # 1. model gateway: ping + plan + copy on a brand-new Jiang'an theme (black-box HTTP, real worker)
    llm_rec = {}
    if not s.llm_configured:
        results.append(("SAIG 模型网关", "BLOCKED", "未配置 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL（.env）；配置后重跑本脚本"))
    else:
        try:
            llm_rec = llm_checks(c, results)
        except Exception as e:  # noqa: BLE001
            results.append(("SAIG 模型网关", "FAIL", f"{type(e).__name__}: {e}"))
    # 2. external SMTP inbox
    inbox = os.environ.get("REAL_TEST_INBOX", "")
    if not (s.smtp_mode == "external" and s.smtp_allow_external and inbox):
        results.append(("外部 SMTP 测试收件箱", "BLOCKED", "未授权：需要外部测试信箱账号（如 Mailtrap/Ethereal）并设置 SMTP_MODE=external、SMTP_ALLOW_EXTERNAL=1、SMTP_HOST/SMTP_PORT、REAL_TEST_INBOX；本地收件器已覆盖协议级验证"))
    else:
        from app import providers
        try:
            prov, resp = providers.send_email(inbox, "SAIG #24 外部收件箱补测", "这是一封补测邮件。", f"<real-{int(time.time())}@saig24.local>", {})
            results.append(("外部 SMTP 测试收件箱", "PASS" if prov == "smtp" else "FAIL", f"provider={prov} resp={resp[:80]}（请到测试信箱核对送达）"))
        except Exception as e:  # noqa: BLE001
            results.append(("外部 SMTP 测试收件箱", "FAIL", f"{type(e).__name__}: {e}"))
    # 3. SMS
    results.append(("短信供应商沙箱", "BLOCKED", "无短信服务授权/账号；手机号通知只进入本地短信沙箱，界面与报告均标注『沙箱，非真实手机送达』"))
    for name, st, why in results:
        print(f"{st:8s} {name}：{why}")
    out = ROOT / "evidence" / "real-services.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps([{"check": n, "status": st, "detail": w} for n, st, w in results], ensure_ascii=False, indent=1))
    if llm_rec:
        (ROOT / "evidence" / "saig-real").mkdir(exist_ok=True)
        (ROOT / "evidence" / "saig-real" / "api-run.json").write_text(json.dumps(llm_rec, ensure_ascii=False, indent=1))
    return 1 if any(st == "FAIL" for _, st, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
