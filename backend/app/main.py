"""FastAPI application: /api/v1 (OpenAPI at /api/v1/openapi.json, docs at /api/docs)."""
from __future__ import annotations

import logging
import time
import traceback
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy.exc import OperationalError

from .config import REPO_ROOT, VERSION, get_settings
from .errors import ERROR_CODES, AppError
from .routers import demo, events, judge, manage, public, system
from .security import mask_text

log = logging.getLogger("saig24")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DESCRIPTION = """「听见黎黄陂路」文化活动策划与报名助手 API。

* 组织者接口需要 `Authorization: Bearer <token>`（`POST /api/v1/auth/login` 或评委演示会话获得）；令牌只属于一个空间，跨空间访问返回 404。
* 公开报名接口 `/api/v1/public/**` 无需登录，报名必须带 `Idempotency-Key` 头。
* 所有错误统一为 `{"error": {"code", "message", "requestId", "details"}}`，响应头带 `X-Request-ID`。

错误码：
""" + "\n".join(f"* `{k}` — HTTP {v[0]}：{v[1]}" for k, v in ERROR_CODES.items())

app = FastAPI(title="SAIG #24 文化活动策划和报名助手", version=VERSION, description=DESCRIPTION,
              openapi_url="/api/v1/openapi.json", docs_url="/api/docs", redoc_url=None)


def err(status: int, code: str, message: str, rid: str, details=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "requestId": rid, "details": details}}, status_code=status,
                        headers={"X-Request-ID": rid})


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    request.state.request_id = rid
    t0 = time.time()
    try:
        response = await call_next(request)
    except Exception as e:  # noqa: BLE001
        log.error("rid=%s unhandled %s", rid, mask_text(traceback.format_exc()[-800:]))
        return err(500, "INTERNAL", f"服务器内部错误（{type(e).__name__}）", rid)
    response.headers["X-Request-ID"] = rid
    # access log without query strings (export reasons, tokens never logged)
    log.info("rid=%s %s %s %s %dms", rid, request.method, request.url.path, response.status_code, (time.time() - t0) * 1000)
    return response


@app.exception_handler(AppError)
async def app_error(request: Request, e: AppError):
    return err(e.status, e.code, e.message, getattr(request.state, "request_id", ""), e.details)


@app.exception_handler(OperationalError)
async def db_operational_error(request: Request, e: OperationalError):
    rid = getattr(request.state, "request_id", "")
    if "database is locked" in str(e.orig if e.orig is not None else e).lower():
        # SQLite busy_timeout elapsed while queueing for the write lock: nothing was written (the
        # transaction never started or was rolled back). Tell the client it is retryable, not an internal bug.
        log.warning("rid=%s db busy: write-lock wait timed out on %s %s", rid, request.method, request.url.path)
        r = err(503, "BUSY", ERROR_CODES["BUSY"][1], rid)
        r.headers["Retry-After"] = "2"
        return r
    log.error("rid=%s db error %s", rid, mask_text(str(e)[:300]))
    return err(500, "INTERNAL", "服务器内部错误（OperationalError）", rid)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, e: RequestValidationError):
    details = {}
    for er in e.errors():
        loc = [str(x) for x in er["loc"] if x not in ("body", "query", "path", "header")]
        details[".".join(loc) or "body"] = er["msg"]
    return err(422, "VALIDATION", "请求字段不合法", getattr(request.state, "request_id", ""), details)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, e: StarletteHTTPException):
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 401: "UNAUTHORIZED", 403: "FORBIDDEN"}.get(e.status_code, f"HTTP_{e.status_code}")
    return err(e.status_code, code, str(e.detail), getattr(request.state, "request_id", ""))


for r in (system.router, events.router, manage.router, public.router, demo.router, judge.router):
    app.include_router(r, prefix="/api/v1")


@app.get("/kit.zip", include_in_schema=False)
@app.get("/api/v1/kit.zip", tags=["judge"], summary="Download the judge test materials (docs/kit.zip)")
def kit():
    return FileResponse(REPO_ROOT / "docs" / "kit.zip", media_type="application/zip", filename="saig24-kit.zip")


@app.get("/", include_in_schema=False)
def root():
    s = get_settings()
    return {"service": "saig-24 api", "env": s.env, "docs": "/api/docs", "openapi": "/api/v1/openapi.json", "health": "/api/v1/health"}
