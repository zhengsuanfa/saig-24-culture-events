"""Judge endpoints: case catalogue, case runs (in isolated sandboxes), exports."""
from __future__ import annotations

import csv
import html
import io
import json

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from ..clock import iso
from ..config import FIXTURES, VERSION, get_settings
from ..db import get_db
from ..deps import Principal, principal
from ..errors import Forbidden, NotFound, ValidationFailed
from ..models import JudgeRun
from ..ratelimit import check
from ..schemas import RunIn

router = APIRouter(prefix="/judge", tags=["judge"])

AUTOMATABLE = {"24-01", "24-02", "24-03", "24-04", "24-05", "24-06", "24-07", "24-08"}
MANUAL_NOTE = {"24-01": "结构与约束自动核验；“是否可执行”需老师人工复核（不会自动判通过）",
               "24-05": "送达为本地收件器回执，真实短信/邮箱送达需授权后另测",
               "24-06": "失败由本地收件器注入（451），非真实运营商故障"}
SCORES = [["策划案可执行", 35], ["报名和提醒跑通", 30], ["海报可用", 20], ["说明完整", 15]]


def cases() -> list:
    raw = json.loads((FIXTURES / "cases.json").read_text(encoding="utf-8"))
    return [{"id": c["id"], "tag": c["tag"], "input": c["input"], "expected": c["expected"], "automatable": c["id"] in AUTOMATABLE,
             "manual_note": MANUAL_NOTE.get(c["id"], "")} for c in raw]


@router.get("/cases", summary="Evaluation cases (docs/fixtures/cases.json) + rubric")
def list_cases():
    return {"cases": cases(), "scores": SCORES, "redline": ["报名信息只用于本活动"]}


def serialize_run(r: JudgeRun) -> dict:
    s = get_settings()
    return {"id": r.id, "demo_id": r.demo_id, "status": r.status, "created_at": iso(r.created_at), "finished_at": iso(r.finished_at),
            "env": s.env, "version": VERSION, "case_ids": r.case_ids, "results": r.results or []}


@router.post("/runs", status_code=202, summary="Run cases against the real API in isolated sandboxes (async)")
def create_run(body: RunIn, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    from ..judge.runner import start_run
    if p.space.kind != "demo" or p.space.id != body.demo_id:
        raise Forbidden("用例只能在自己的演示会话中运行")
    known = {c["id"]: c for c in cases()}
    bad = [c for c in body.case_ids if c not in known]
    if bad:
        raise ValidationFailed("未知用例", details={"case_ids": bad})
    # A judge may run each of the 8 cases singly and then batch-rerun: allow that comfortably
    # per demo space, with a global ceiling against abuse.
    check(f"judge:run:{p.space.id}", 30, 600)
    check("judge:run", 120, 600)
    run = JudgeRun(demo_id=body.demo_id, status="running", case_ids=body.case_ids, results=[])
    db.add(run)
    db.commit()
    start_run(run.id, p.space.id, body.case_ids, {c: known[c]["input"] for c in body.case_ids})
    return serialize_run(run)


def _run(db: Session, run_id: str) -> JudgeRun:
    r = db.get(JudgeRun, run_id)
    if r is None:
        raise NotFound("运行记录不存在")
    return r


@router.get("/runs/{run_id}")
def get_run(run_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    r = _run(db, run_id)
    if r.demo_id != p.space.id:
        raise NotFound("运行记录不存在")
    return serialize_run(r)


@router.get("/runs/{run_id}/export", summary="Export results as json / csv / printable html (run id acts as capability)")
def export_run(run_id: str, format: str = "json", db: Session = Depends(get_db)):
    r = serialize_run(_run(db, run_id))
    disclaimer = "示例分不是老师打分：表中判定为本系统自动核验结果与证据；需人工复核项不计为通过。"
    if format == "json":
        data = json.dumps({"disclaimer": disclaimer, "task": "#24 文化活动策划和报名助手", **r}, ensure_ascii=False, indent=1).encode()
        return Response(data, media_type="application/json", headers={"Content-Disposition": f'attachment; filename="saig24-{run_id}.json"'})
    if format == "csv":
        buf = io.StringIO()
        buf.write("\ufeff")
        w = csv.writer(buf)
        w.writerow([f"# {disclaimer}"])
        w.writerow(["题号", "环境", "版本", "用例", "开始", "耗时ms", "证据类型", "判定", "依据", "检查项(通过/总数)", "证据文件"])
        for x in r["results"]:
            w.writerow(["#24", r["env"], r["version"], x["case_id"], x["started_at"], x["duration_ms"], x["evidence"], x["verdict"], x["basis"],
                        f"{sum(1 for c in x['checks'] if c['pass'])}/{len(x['checks'])}", " ".join(a["name"] for a in x["artifacts"])])
        return Response(buf.getvalue().encode(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="saig24-{run_id}.csv"'})
    if format == "html":
        rows = []
        for x in r["results"]:
            checks = "".join(f"<li class={'ok' if c['pass'] else 'bad'}>{'✓' if c['pass'] else '✗'} {html.escape(c['name'])}：实际 "
                             f"<code>{html.escape(json.dumps(c['actual'], ensure_ascii=False))[:200]}</code> / 预期 <code>{html.escape(json.dumps(c['expected'], ensure_ascii=False))[:120]}</code></li>"
                             for c in x["checks"])
            rows.append(f"<section><h2>{x['case_id']} · <span class=v-{x['verdict']}>{x['verdict']}</span></h2><p>{html.escape(x['basis'])}</p>"
                        f"<p class=meta>开始 {x['started_at']} · {x['duration_ms']} ms · 证据：{x['evidence']} · 沙箱 {html.escape(str(x.get('sandbox_space')))}</p>"
                        f"<ul>{checks}</ul>{('<p class=bad>' + html.escape(x['error']) + '</p>') if x['error'] else ''}</section>")
        page = f"""<!doctype html><meta charset=utf-8><title>SAIG #24 实测报告 {run_id}</title>
<style>body{{font:13px/1.6 system-ui,'PingFang SC';max-width:920px;margin:24px auto;color:#143c36}}section{{border:1px solid #e3d6c2;border-radius:8px;padding:8px 16px;margin:12px 0;break-inside:avoid}}
.ok{{color:#127a68}}.bad{{color:#c0392b}}.meta{{color:#5b6b66}}.v-pass{{color:#127a68}}.v-fail{{color:#c0392b}}.v-manual{{color:#b8860b}}code{{font-size:12px}}.d{{background:#fff3e6;padding:8px 12px;border-radius:6px}}</style>
<h1>#24 文化活动策划和报名助手 · 实测报告</h1><p class=d>{disclaimer}</p>
<p>运行 {run_id} · 环境 {r['env']} · 版本 {r['version']} · 创建 {r['created_at']} · 完成 {r['finished_at']}</p>{''.join(rows)}"""
        return HTMLResponse(page)
    raise ValidationFailed("format 需为 json/csv/html", details={"format": format})
