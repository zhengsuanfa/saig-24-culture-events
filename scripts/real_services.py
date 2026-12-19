"""Real external-service supplementary tests (补测). Each check is PASS / FAIL /
BLOCKED with the exact reason; nothing is simulated here.

  1. LLM plan generation through the OpenAI-compatible gateway (SAIG_BASE_URL/SAIG_API_KEY/SAIG_MODEL)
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8124")
    a = ap.parse_args()
    from app.config import get_settings
    s = get_settings()
    results = []
    c = httpx.Client(base_url=a.base + "/api/v1", timeout=120)
    # 1. LLM
    if not s.llm_configured:
        results.append(("LLM 策划生成", "BLOCKED", "未配置 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL（.env）；配置后重跑本脚本。预计 1 次调用 ≈ 2–4k tokens"))
    else:
        try:
            d = c.post("/demo/sessions").json()
            h = {"Authorization": f"Bearer {d['token']}"}
            j = c.post(f"/events/{d['event_id']}/plan", json={"engine": "llm", "instructions": "补测：请输出可执行方案"}, headers=h).json()
            if "error" in j:
                results.append(("LLM 策划生成", "FAIL", json.dumps(j["error"], ensure_ascii=False)))
            else:
                for _ in range(120):
                    st = c.get(f"/jobs/{j['id']}", headers=h).json()
                    if st["status"] in ("succeeded", "failed"):
                        break
                    time.sleep(1)
                if st["status"] == "succeeded":
                    plan = c.get(f"/events/{d['event_id']}/plan", headers=h).json()["revision"]
                    results.append(("LLM 策划生成", "PASS" if plan["validation"]["ok"] else "FAIL",
                                    f"{plan['engine_label']}；校验 {'通过' if plan['validation']['ok'] else '未通过：' + '；'.join(plan['validation']['errors'][:3])}"))
                else:
                    results.append(("LLM 策划生成", "FAIL", json.dumps(st.get("error"), ensure_ascii=False)))
        except Exception as e:  # noqa: BLE001
            results.append(("LLM 策划生成", "FAIL", f"{type(e).__name__}: {e}"))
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
    return 1 if any(st == "FAIL" for _, st, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
