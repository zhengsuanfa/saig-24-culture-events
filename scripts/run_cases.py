"""Run the 8 judge cases through the HTTP API of a running stack and write
evidence/judge-run-<profile>.json + a printable HTML report.

    backend/.venv/bin/python scripts/run_cases.py --base http://127.0.0.1:9124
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
    ap.add_argument("--base", default="http://127.0.0.1:9124")
    ap.add_argument("--out", default=str(ROOT / "evidence"))
    ap.add_argument("--cases", default="24-01,24-02,24-03,24-04,24-05,24-06,24-07,24-08")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base + "/api/v1", timeout=120)
    demo = c.post("/demo/sessions").json()
    h = {"Authorization": f"Bearer {demo['token']}"}
    run = c.post("/judge/runs", json={"demo_id": demo["demo_id"], "case_ids": a.cases.split(",")}, headers=h).json()
    t0 = time.time()
    while True:
        r = c.get(f"/judge/runs/{run['id']}", headers=h).json()
        if r["status"] in ("succeeded", "failed") or time.time() - t0 > 600:
            break
        time.sleep(2)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    env = r.get("env", "unknown")
    (out / f"judge-run-{env}.json").write_bytes(c.get(f"/judge/runs/{run['id']}/export", params={"format": "json"}).content)
    (out / f"judge-run-{env}.html").write_bytes(c.get(f"/judge/runs/{run['id']}/export", params={"format": "html"}).content)
    (out / f"judge-run-{env}.csv").write_bytes(c.get(f"/judge/runs/{run['id']}/export", params={"format": "csv"}).content)
    counts = {}
    for x in r["results"]:
        counts[x["verdict"]] = counts.get(x["verdict"], 0) + 1
        print(f"{x['case_id']}  {x['verdict']:7s} {x['duration_ms']:6d} ms  {x['basis'][:110]}")
    print("JUDGE_CASES", json.dumps(counts))
    return 0 if all(x["verdict"] in ("pass", "manual") for x in r["results"]) else 1


if __name__ == "__main__":
    sys.exit(main())
