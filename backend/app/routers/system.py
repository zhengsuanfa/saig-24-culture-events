from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import providers
from ..clock import iso, space_now
from ..config import VERSION, get_settings
from ..db import get_db, utcnow
from ..deps import Principal, issue_token, principal
from ..errors import Unauthorized
from ..models import User, WorkerHeartbeat
from ..ratelimit import check
from ..schemas import LoginIn
from ..security import verify_password
from ..services import jobs as jobsvc
from ..services import llm
from ..services.render import fonts_ready

router = APIRouter()


@router.get("/health", tags=["system"], summary="Liveness")
def health():
    s = get_settings()
    return {"status": "ok", "version": VERSION, "env": s.env}


@router.get("/ready", tags=["system"], summary="Readiness of database, worker, local mail sink, LLM, fonts")
def ready(db: Session = Depends(get_db)):
    s = get_settings()
    checks = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"status": "ok", "detail": f"SQLite WAL · {s.env}"}
    except Exception as e:  # noqa: BLE001
        checks["database"] = {"status": "error", "detail": type(e).__name__}
    try:
        rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        checks["migrations"] = {"status": "ok", "detail": f"alembic {rev}"}
    except Exception:  # noqa: BLE001
        checks["migrations"] = {"status": "error", "detail": "未执行迁移（scripts/init.sh）"}
    hb = db.scalar(select(WorkerHeartbeat).order_by(WorkerHeartbeat.beat_at.desc()).limit(1))
    if hb and utcnow() - hb.beat_at < timedelta(seconds=15):
        checks["worker"] = {"status": "ok", "detail": f"心跳 {iso(hb.beat_at)}"}
    else:
        checks["worker"] = {"status": "error" if not hb else "stale", "detail": "worker 未运行或心跳超时" + (f"（最后 {iso(hb.beat_at)}）" if hb else "")}
    ok, detail = providers.sink_health()
    checks["mailbox"] = {"status": "local" if ok else "error", "detail": detail}
    checks["llm"] = llm.status(db=db)
    checks["sms"] = {"status": "sandbox", "detail": "无短信授权：手机号通知走本地短信沙箱，不会发到真实手机"}
    fok, fdetail = fonts_ready()
    checks["fonts"] = {"status": "ok" if fok else "error", "detail": fdetail}
    try:
        p = s.files_dir / ".probe"
        p.write_text("ok")
        p.unlink()
        checks["storage"] = {"status": "ok", "detail": "文件目录可写"}
    except OSError as e:
        checks["storage"] = {"status": "error", "detail": str(e)}
    core = all(checks[k]["status"] == "ok" for k in ("database", "migrations", "worker", "fonts", "storage")) and checks["mailbox"]["status"] == "local"
    return {"ready": core, "env": s.env, "version": VERSION, "checks": checks}


def me_payload(p: Principal, token: str = "") -> dict:
    return {"token": token, "user": {"id": p.user.id, "name": p.user.name, "role": p.user.role, "username": p.user.username},
            "space": {"id": p.space.id, "kind": p.space.kind, "name": p.space.name}}


@router.post("/auth/login", tags=["auth"], summary="Organiser login → bearer token")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    check(f"login:{request.client.host if request.client else '-'}", 10, 60)
    u = db.scalar(select(User).where(User.username == body.username))
    if u is None or not u.password_hash or not verify_password(body.password, u.password_hash):
        raise Unauthorized("用户名或密码错误")
    tok = issue_token(db, u)
    db.commit()
    from ..models import Space
    return me_payload(Principal(user=u, space=db.get(Space, u.space_id), token_hash=""), tok)


@router.get("/auth/me", tags=["auth"])
def me(p: Principal = Depends(principal)):
    return me_payload(p)


@router.get("/clock", tags=["system"], summary="Clock of the caller's space (frozen for demo spaces)")
def clock(p: Principal = Depends(principal)):
    return {"now": iso(space_now(p.space)), "mode": p.space.clock_mode, "timezone": "Asia/Shanghai"}


@router.get("/jobs/{job_id}", tags=["jobs"], summary="Job status")
def job(job_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)):
    return jobsvc.serialize_job(jobsvc.get_job(db, p.space.id, job_id))


@router.get("/llm/status", tags=["system"], summary="Model gateway status: 真实可用 / 未配置 / 上游故障 (+ 24 h usage, no secrets)")
def llm_status(db: Session = Depends(get_db)):
    from ..config import get_settings, resolve_engine
    s = get_settings()
    # which engine each flow uses (auto = the model when SAIG is configured); the rules engine is a labelled fallback
    engines = {"default": resolve_engine(s.engine_default), "demo": resolve_engine(s.demo_engine),
               "judge_plan": resolve_engine(s.judge_plan_engine), "auto_copy": s.auto_ai_copy}
    return {**llm.status(db=db), "engines": engines}


@router.post("/llm/ping", tags=["system"], summary="Real round trip browser → backend → model: '只回复 SAIG OK' (organizer/demo token)")
def llm_ping(p: Principal = Depends(principal), db: Session = Depends(get_db)):
    st = llm.status(probe=False, db=db)
    if st["status"] == "unconfigured":
        from ..errors import Unconfigured
        raise Unconfigured(st["detail"], code="UNCONFIGURED")
    space_id = p.space.id
    db.commit()  # release the request transaction: the call log is written in its own short transaction
    return llm.ping(space_id=space_id)
