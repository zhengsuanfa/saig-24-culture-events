"""Uniform error envelope: {"error": {code, message, requestId, details}}."""
from __future__ import annotations

from typing import Any, Optional


class AppError(Exception):
    status = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str, code: Optional[str] = None, status: Optional[int] = None, details: Any = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status:
            self.status = status
        self.details = details


class ValidationFailed(AppError):
    status, code = 422, "VALIDATION"


class Unauthorized(AppError):
    status, code = 401, "UNAUTHORIZED"


class Forbidden(AppError):
    status, code = 403, "FORBIDDEN"


class NotFound(AppError):
    status, code = 404, "NOT_FOUND"


class Conflict(AppError):
    status, code = 409, "CONFLICT"


class RateLimited(AppError):
    status, code = 429, "RATE_LIMITED"


class Upstream(AppError):
    status, code = 502, "UPSTREAM_FAILED"


class Unconfigured(AppError):
    status, code = 503, "UNCONFIGURED"


ERROR_CODES = {
    "VALIDATION": (422, "请求字段不合法，details 给出逐字段原因"),
    "CONSENT_REQUIRED": (422, "未勾选用途告知同意"),
    "IDEMPOTENCY_KEY_REQUIRED": (400, "公开报名必须带 Idempotency-Key 头"),
    "IDEMPOTENCY_CONFLICT": (409, "同一幂等键对应了不同的请求体"),
    "UNAUTHORIZED": (401, "缺少或无效的组织者令牌"),
    "FORBIDDEN": (403, "令牌无权操作该资源（跨空间/跨活动）"),
    "NOT_FOUND": (404, "资源不存在或不属于当前空间"),
    "DUPLICATE": (409, "该联系方式已有本活动的有效报名"),
    "FULL": (409, "名额已满"),
    "CLOSED": (409, "活动未发布、已取消或已结束"),
    "DEADLINE_PASSED": (409, "已过报名截止时间"),
    "NOT_ACTIVE": (409, "报名已取消或已清理"),
    "CONFLICT": (409, "状态冲突"),
    "RATE_LIMITED": (429, "请求过于频繁"),
    "QUOTA_EXCEEDED": (429, "演示空间的高成本动作额度已用完"),
    "UNCONFIGURED": (503, "外部服务未配置（如大模型网关）"),
    "UPSTREAM_FAILED": (502, "外部服务调用失败或超时"),
    "LLM_INVALID_OUTPUT": (502, "模型输出经有限次修复仍未通过结构/一致性校验（未保存任何结果）"),
    "UPSTREAM_AUTH": (502, "模型网关鉴权失败（上游 401/403），不重试；检查服务端 SAIG_API_KEY"),
    "UPSTREAM_REJECTED": (502, "模型网关拒绝请求（上游其他 4xx，如模型名不可用），不重试"),
    "UPSTREAM_RATE_LIMITED": (429, "模型网关限流（上游 429），已按退避重试到上限"),
    "UPSTREAM_TIMEOUT": (504, "模型网关超时，已按退避重试到上限"),
    "LLM_RATE_LIMITED": (429, "本服务对模型调用的限流（SAIG_RATE_PER_MIN）"),
    "LLM_BUSY": (429, "模型调用并发已满（SAIG_MAX_CONCURRENCY）"),
    "PII_BLOCKED": (422, "发往模型的内容含疑似手机号/邮箱/身份证号，已拦截（报名信息只用于本活动）"),
    "UNSUPPORTED_MEDIA": (415, "上传文件的实际类型不被接受"),
    "TOO_LARGE": (413, "上传文件过大"),
    "BUSY": (503, "数据库写锁排队超时（高并发或机器过载），本次请求未生效，可按 Retry-After 稍后重试"),
    "INTERNAL": (500, "服务器内部错误（已记录 requestId）"),
}
