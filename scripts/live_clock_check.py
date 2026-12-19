"""Live end-to-end check of the judge demo clock against a RUNNING stack (real API + real
worker process + real local SMTP sink). Black-box over HTTP only: it never calls the worker
or delivery functions. This is exactly the judge's click path:
"推进演示时钟 → 查看本地信箱".

  1. optional backlog: N extra demo spaces whose clocks stay at 12-20, i.e. N×20 reminders that
     are queued but NOT due (reproduces the dev-stack head-of-line bug when N×20 > 500)
  2. preset reminder  → the local inbox shows 20 reminders (unique Message-IDs, 20 unique targets)
  3. preset event_end → in a fresh space, all 20 due reminders are skipped, none sent; registration closes
  4. preset retention → personal data of that space is purged by the worker; aggregates stay

    backend/.venv/bin/python scripts/live_clock_check.py --base http://127.0.0.1:8124
    backend/.venv/bin/python scripts/live_clock_check.py --base http://127.0.0.1:9124 --backlog 27
"""
import argparse
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8124")
    ap.add_argument("--backlog", type=int, default=0, help="extra demo spaces to create first (20 queued reminders each)")
    ap.add_argument("--timeout", type=float, default=60)
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base + "/api/v1", timeout=60)
    env = c.get("/health").json().get("env", "unknown")
    checks, timings = [], {}

    def check(name, ok, actual, expected):
        checks.append({"check": name, "pass": bool(ok), "actual": actual, "expected": expected})
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {actual} (expected {expected})", flush=True)

    def session():
        r = c.post("/demo/sessions")
        r.raise_for_status()
        d = r.json()
        return d, {"Authorization": f"Bearer {d['token']}"}

    def stats(d, h):
        return c.get(f"/events/{d['event_id']}/notifications", params={"page_size": 1}, headers=h).json()["stats"]["reminder"]

    def wait(fn, done):
        t0 = time.time()
        v = fn()
        while not done(v) and time.time() - t0 < a.timeout:
            time.sleep(0.5)
            v = fn()
        return v, round(time.time() - t0, 1)

    t0 = time.time()
    for _ in range(a.backlog):
        session()
    timings["backlog_spaces"] = a.backlog
    timings["backlog_seconds"] = round(time.time() - t0, 1)

    # 2. reminder preset → 20 reminders in the local inbox
    d, h = session()
    _, _ = wait(lambda: stats(d, h), lambda s: s["queued"] == 20)
    clk = c.post(f"/demo/sessions/{d['demo_id']}/clock", json={"preset": "reminder"}, headers=h).json()
    check("时钟推进到前一天 14:00", clk.get("now", "").startswith("2026-12-25T14:00"), clk.get("now"), "2026-12-25T14:00+08:00")

    def inbox():
        items = c.get(f"/demo/sessions/{d['demo_id']}/mailbox", headers=h).json()["items"]
        return [m for m in items if "明天" in m["body"]]
    rem, secs = wait(inbox, lambda xs: len(xs) >= 20)
    timings["reminder_inbox_seconds"] = secs
    check("本地信箱出现行前提醒", len(rem) == 20, len(rem), 20)
    check("提醒 Message-ID 唯一", len({m["message_id"] for m in rem}) == len(rem), len({m["message_id"] for m in rem}), len(rem))
    s = stats(d, h)
    check("发件箱：行前提醒已送达且无排队", s["delivered"] == 20 and s["queued"] == 0, {k: s[k] for k in ("queued", "accepted", "delivered")}, "queued 0 / delivered 20")
    check("唯一收件目标", s["unique_targets"] == 20, s["unique_targets"], 20)
    time.sleep(2)  # repeat trigger: nothing more is sent
    check("重复轮询不重复投递", len(inbox()) == 20, len(inbox()), 20)

    # 3. event_end preset on a fresh space → due reminders skipped, never sent; registration closed
    e, he = session()
    c.post(f"/demo/sessions/{e['demo_id']}/clock", json={"preset": "event_end"}, headers=he).raise_for_status()
    se, secs = wait(lambda: stats(e, he), lambda s: s["skipped"] == 20)
    timings["event_end_skip_seconds"] = secs
    check("活动结束后：行前提醒全部跳过", se["skipped"] == 20 and se["delivered"] == 0 and se["queued"] == 0,
          {k: se[k] for k in ("queued", "skipped", "delivered")}, "skipped 20 / delivered 0")
    em = [m for m in c.get(f"/demo/sessions/{e['demo_id']}/mailbox", headers=he).json()["items"] if "明天" in m["body"]]
    check("活动结束后：信箱无行前提醒", len(em) == 0, len(em), 0)
    pub = c.get(f"/public/events/{e['slug']}").json()
    check("活动结束后：报名关闭", pub["registration_open"] is False, pub["registration_open"], False)
    rr = c.post(f"/public/events/{e['slug']}/registrations", json={"alias": "迟到", "contact": "late@example.invalid", "consent": True},
                headers={"Idempotency-Key": f"late-{e['slug']}"})
    check("活动结束后：报名被拒", rr.status_code == 409, f"{rr.status_code} {rr.json().get('error', {}).get('code')}", "409 CLOSED/DEADLINE_PASSED")

    # 4. retention preset → worker purges personal data of this space; aggregates remain
    c.post(f"/demo/sessions/{e['demo_id']}/clock", json={"preset": "retention"}, headers=he).raise_for_status()

    def regs():
        return c.get(f"/events/{e['event_id']}/registrations", params={"page_size": 100}, headers=he).json()["items"]
    items, secs = wait(regs, lambda xs: xs and all(x["status"] in ("purged", "deleted") for x in xs))
    timings["retention_purge_seconds"] = secs
    check("保留期满：个人信息被清理", bool(items) and all(x["status"] in ("purged", "deleted") for x in items),
          sorted({x["status"] for x in items}), ["purged"])
    leaked = [x for x in items if "@" in (x.get("contact_masked") or "")]
    check("保留期满：名单不再含联系方式", not leaked, len(leaked), 0)
    rep = c.get(f"/events/{e['event_id']}/report", headers=he).json()["stats"]
    check("保留期满：汇总数字保留", rep["registered"] == 20, rep["registered"], 20)

    ok = all(x["pass"] for x in checks)
    out = ROOT / "evidence" / f"live-clock-check-{env}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"env": env, "base": a.base, "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ok": ok,
                               "note": "黑盒 HTTP + 真实 worker 进程 + 本地收件器；不直接调用投递函数",
                               "timings": timings, "checks": checks}, ensure_ascii=False, indent=1))
    print("LIVE_CLOCK", json.dumps({"total": len(checks), "passed": sum(x["pass"] for x in checks)}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
