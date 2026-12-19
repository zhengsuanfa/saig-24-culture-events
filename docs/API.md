# API 参考 · SAIG #24 听见黎黄陂路

- 前缀：除说明外所有接口以 `/api/v1` 为前缀。
- 机器可读契约：`GET /api/v1/openapi.json`；交互文档：`http://127.0.0.1:8124/api/docs`（Swagger UI）。
- 每个响应都带 `X-Request-ID`（可在请求里自带）；错误体统一为
  `{"error": {"code": "...", "message": "...", "details": {...}, "requestId": "..."}}`。
- 角色：**公开**（无令牌，只能读已发布活动与提交/取消自己的报名）、**组织者**（`Authorization: Bearer <token>`，只能访问自己空间里的活动）、**评委演示**（`POST /demo/sessions` 发放的令牌，只作用于该隔离空间，24 小时过期）。
- 时间：接口返回带时区偏移的 ISO-8601（`+08:00`，Asia/Shanghai）；演示空间使用冻结的可注入时钟，从不修改系统时钟。

## 错误码

| code | HTTP | 含义 |
| --- | --- | --- |
| VALIDATION | 422 | 请求字段不合法，`details` 给出逐字段原因 |
| CONSENT_REQUIRED | 422 | 未勾选用途告知同意 |
| IDEMPOTENCY_KEY_REQUIRED | 400 | 公开报名必须带 `Idempotency-Key` 头 |
| IDEMPOTENCY_CONFLICT | 409 | 同一幂等键对应了不同的请求体 |
| UNAUTHORIZED | 401 | 缺少或无效的组织者令牌 |
| FORBIDDEN | 403 | 令牌无权操作该资源（如另一个演示空间） |
| NOT_FOUND | 404 | 资源不存在或不属于当前空间（跨空间读取一律 404，不泄露存在性） |
| DUPLICATE | 409 | 该联系方式已有本活动的有效报名（规范化后比较：邮箱大小写、手机号 +86/空格/横线） |
| FULL | 409 | 名额已满 |
| CLOSED | 409 | 活动未发布、已取消或已结束 |
| DEADLINE_PASSED | 409 | 已过报名截止时间 |
| NOT_ACTIVE | 409 | 报名已取消或已清理 |
| CONFLICT | 409 | 状态冲突（如保留期未到就清理、旧版本海报） |
| RATE_LIMITED | 429 | 请求过于频繁（公开报名按 IP 每分钟限额） |
| UNCONFIGURED | 503 | 外部服务未配置（大模型网关），**不会**回退为模板冒充生成 |
| UPSTREAM_FAILED | 502 | 模型网关 5xx / 连接失败 / 响应无法解析，已按退避重试到上限（`SAIG_MAX_RETRIES`） |
| UPSTREAM_AUTH | 502 | 模型网关鉴权失败（上游 401/403），**不重试**；检查服务端 `SAIG_API_KEY` |
| UPSTREAM_REJECTED | 502 | 模型网关拒绝请求（上游其他 4xx，如模型名不可用），不重试 |
| UPSTREAM_RATE_LIMITED | 429 | 模型网关限流（上游 429），按 Retry-After / 指数退避重试到上限 |
| UPSTREAM_TIMEOUT | 504 | 模型网关超时（`SAIG_TIMEOUT`），重试到上限 |
| LLM_RATE_LIMITED | 429 | 本服务对模型调用的跨进程限流（`SAIG_RATE_PER_MIN`，按 `llm_calls` 计数） |
| LLM_BUSY | 429 | 模型调用并发已满（`SAIG_MAX_CONCURRENCY`） |
| LLM_INVALID_OUTPUT | 502 | 模型输出经 `SAIG_MAX_REPAIRS` 次修复仍未通过结构/一致性校验；不保存任何结果，`details.llm` 给出调用次数、tokens、requestId |
| PII_BLOCKED | 422 | 发往模型的内容含疑似手机号/邮箱/身份证号，已拦截（报名信息只用于本活动） |
| UNSUPPORTED_MEDIA | 415 | 上传文件的实际类型（按文件头识别）不被接受 |
| TOO_LARGE | 413 | 上传文件过大（默认 8 MB） |
| BUSY | 503 | 数据库写锁排队超过 `busy_timeout`（30 s，高并发或机器过载）：本次请求未生效，按 `Retry-After` 稍后重试；不是 500 |
| INTERNAL | 500 | 服务器内部错误（已记录 requestId） |

## 接口一览

| 方法 | 路径 | 角色 | 说明 |
| --- | --- | --- | --- |
| GET | /health | 公开 | 存活 |
| GET | /ready | 公开 | 数据库、worker 心跳、本地收件器、字体、大模型（真实/未配置）状态 |
| POST | /auth/login | 公开 | 组织者登录 → 令牌 |
| GET | /auth/me | 组织者/演示 | 当前身份与空间 |
| GET | /clock | 组织者/演示 | 当前空间时钟 |
| GET | /jobs/{id} | 组织者/演示 | 异步任务状态（queued/running/succeeded/failed，含 error 与 result） |
| GET/POST | /events | 组织者 | 列表 / 新建草稿 |
| GET/PATCH | /events/{id} | 组织者 | 读取 / 修改（已发布活动改时间地点费用人数后需重新发布） |
| POST | /events/{id}/duplicate | 组织者 | 复制为新草稿（不复制报名） |
| POST | /events/{id}/publish | 组织者 | 发布 / 重新发布：重绘海报与二维码，改期时作废旧提醒并按新时间重排；模型为引擎且 `AUTO_AI_COPY=1` 时同时排模型文案任务，响应 `copy_job`（无则 null） |
| GET/POST/PUT | /events/{id}/plan | 组织者 | 当前方案与历史 / 生成（`engine=rules\|llm`，异步；`fallback_rules=true` 时模型失败显式降级为规则引擎并标注）/ 人工编辑保存新版本（同一结构化校验）。版本带 `engine_label`（模型生成 · 模型名 / 规则引擎 / 规则引擎（模型失败后降级）/ 人工编辑）与 `llm` 调用记录 |
| POST | /events/{id}/copy | 组织者 | 模型生成公众号与朋友圈文案和海报标语 `poster{slogan,subtitle,art}`（异步）；时间、地点、费用、名额、报名链接逐项原样核对，标语不得含数字/价格/链接，插画须与地点相符；不通过则修复或报错；成功后自动重绘海报 |
| GET | /llm/status | 公开 | 模型网关状态：`真实可用 / 未配置 / 上游故障`、模型名、24 小时调用次数与 tokens（不含密钥） |
| POST | /llm/ping | 组织者/演示 | 真实往返：浏览器 → 本服务 → 模型网关，提示词「只回复 SAIG OK」；返回回复、耗时、requestId、tokens（演示空间每小时 5 次） |
| POST | /events/{id}/plan/revisions/{no}/restore | 组织者 | 恢复旧版本为新版本 |
| PATCH | /events/{id}/plan/prep/{prep_id} | 组织者 | 勾选物资准备 |
| POST | /events/{id}/plan/pdf | 组织者 | 导出策划案 PDF（异步） |
| GET/POST | /events/{id}/materials | 组织者 | 文案 + 最新海报/二维码（海报 `meta.poster_copy` 标出标语来源）+ 最近一次模型文案任务 `copy_job` / 重新生成（异步；文案已过期且模型为引擎时附带 `copy_job`） |
| PUT | /events/{id}/materials/copy | 组织者 | 保存编辑后的文案（缺时间/地点/费用/人数会被拒） |
| GET | /events/{id}/materials/{mid}/download | 组织者 | 真实字节，`Content-Disposition` 文件名、`X-Content-SHA256` |
| GET | /events/{id}/registrations | 组织者 | 名单（只返回脱敏联系方式） |
| POST | /events/{id}/registrations/{rid}/cancel | 组织者 | 代取消并释放名额 |
| DELETE | /events/{id}/registrations/{rid} | 组织者 | 删除该条个人信息（不可恢复，写审计） |
| GET | /events/{id}/export?reason=… | 组织者 | 仅本活动的 CSV（脱敏），必须填写用途，写审计 |
| GET | /events/{id}/audit | 组织者 | 审计日志 |
| POST | /events/{id}/purge | 组织者 | 保留期满后清理个人信息（未到期 409） |
| GET/POST | /events/{id}/checkins | 组织者 | 签到列表 / 幂等签到（报名 ID 或回执码） |
| DELETE | /events/{id}/checkins/{rid} | 组织者 | 撤销签到 |
| GET/POST | /events/{id}/archives | 组织者 | 声音/作品归档（按文件头识别 WAV/MP3/M4A/OGG/FLAC/JPG/PNG/PDF，限大小） |
| GET | /events/{id}/notifications | 组织者 | 发件箱与分类型统计（已排队/提供商接受/已送达/失败/作废 分开） |
| GET | /events/{id}/notifications/{nid}/receipts | 组织者 | 回执 |
| POST | /events/{id}/notifications/{nid}/retry | 组织者 | 失败队列手动重排 |
| GET/PUT | /events/{id}/report | 组织者 | 一页小结（由数据计算，零分母显示“—”） / 编辑复盘文字 |
| POST | /events/{id}/report/pdf | 组织者 | 导出一页 PDF（异步）；模型为引擎且当前数字还没有 AI 小结时先请模型写回顾与建议，失败则用规则模板并在结果 `ai_error` 与 PDF 上标明 |
| POST | /events/{id}/report/generate | 组织者 | `{"instructions": ""}` → 模型只凭汇总数字写现场回顾与改进建议（异步 `summary.generate`）；文中每个数字须来自统计，否则修复或报错；未配置 503 UNCONFIGURED；已有排队中的同类任务则直接返回它 |
| GET | /public/events/{slug} | 公开 | 已发布活动、余量、用途告知（不含名单） |
| POST | /public/events/{slug}/registrations | 公开 | 报名，必须带 `Idempotency-Key` |
| POST | /public/events/{slug}/cancel | 公开 | 凭回执取消令牌取消 |
| POST | /public/events/{slug}/receipt | 公开 | 凭取消令牌查回执 |
| GET | /public/events/{slug}/summary(.pdf) | 公开 | 只含汇总数字的公开小结 |
| GET | /public/events/{slug}/poster.png | 公开 | 已发布海报 |
| POST | /demo/sessions | 公开（限流） | 新建隔离演示空间并载入虚构样本，返回演示令牌 |
| GET | /demo/sessions/{id} | 演示 | 状态 |
| POST | /demo/sessions/{id}/reset | 演示 | 只清本演示空间并重载（`{"confirm": true}`） |
| POST | /demo/sessions/{id}/clock | 演示 | 推进演示时钟（preset reminder/event_end/retention 或 to） |
| GET | /demo/sessions/{id}/mailbox | 演示 | 本地收件器中本空间的消息（脱敏） |
| POST | /demo/sessions/{id}/scan | 演示 | 服务端解码海报 PNG 里的二维码并比对报名地址 |
| POST | /demo/sessions/{id}/fault | 演示 | 让本地收件器对一个收件人临时拒收 N 次 |
| POST | /demo/sessions/{id}/fixture-checkins | 演示 | 按 registrations.csv 签到列签到并归档样例声音 |
| POST | /demo/sessions/{id}/materials | 演示 | 导入评委新材料（只进本演示空间） |
| GET | /judge/cases | 公开 | cases.json 与评分表 |
| POST | /judge/runs | 演示 | 在新沙箱里经真实 HTTP 执行用例（异步） |
| GET | /judge/runs/{id}(/export?format=json\|csv\|html) | 运行 ID 即凭据 | 结果与导出 |
| GET | /kit.zip | 公开 | 评委测试材料 |

## 可运行示例（dev 后端 8124）

```bash
B=http://127.0.0.1:8124/api/v1
curl -s $B/health
curl -s $B/ready | python3 -m json.tool
```

```bash
# 新建隔离演示空间（虚构活动 + 20 条合成报名），取令牌与活动
B=http://127.0.0.1:8124/api/v1
D=$(curl -s -X POST $B/demo/sessions); echo "$D" | python3 -m json.tool
TOKEN=$(echo "$D" | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
EV=$(echo "$D" | python3 -c 'import json,sys;print(json.load(sys.stdin)["event_id"])')
SLUG=$(echo "$D" | python3 -c 'import json,sys;print(json.load(sys.stdin)["slug"])')
curl -s $B/public/events/$SLUG | python3 -m json.tool
curl -s -H "Authorization: Bearer $TOKEN" "$B/events/$EV/registrations?page_size=5" | python3 -m json.tool
```

```bash
# 公开报名（幂等键重放返回同一条报名）；未同意 → 422 CONSENT_REQUIRED
curl -s -X POST $B/public/events/$SLUG/registrations -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-key-001' \
  -d '{"alias":"示例访客","contact":"sample@example.invalid","consent":true,"remind":true}'
curl -s -X POST $B/public/events/$SLUG/registrations -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: demo-key-002' -d '{"alias":"未同意","contact":"no@example.invalid","consent":false}'
```

```bash
# 推进演示时钟到“活动前一天 14:00”，worker 投递行前提醒；查看本地信箱与发件箱统计
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  $B/demo/sessions/$(echo "$D" | python3 -c 'import json,sys;print(json.load(sys.stdin)["demo_id"])')/clock -d '{"preset":"reminder"}'
sleep 5
curl -s -H "Authorization: Bearer $TOKEN" "$B/events/$EV/notifications?page_size=1" | python3 -m json.tool
```

```bash
# 生成海报并下载真实字节（任务 → 下载 → 校验哈希）
J=$(curl -s -X POST -H "Authorization: Bearer $TOKEN" $B/events/$EV/materials | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
sleep 3; curl -s -H "Authorization: Bearer $TOKEN" $B/jobs/$J | python3 -m json.tool
curl -s -H "Authorization: Bearer $TOKEN" $B/events/$EV/materials | python3 -c '
import json,sys
for m in json.load(sys.stdin)["items"]: print(m["kind"], m["download_url"], m["sha256"])'
```

完整契约以 OpenAPI 为准；请求/响应类型的前端镜像在 `frontend/src/api/types.ts`。

## 生成来源字段（本次去硬编码新增）

- `GET /llm/status` 多了 `engines`：`{"default","demo","judge_plan": "llm"|"rules", "auto_copy": bool}`，由 `ENGINE_DEFAULT`、`DEMO_ENGINE`、`JUDGE_PLAN_ENGINE`、`AUTO_AI_COPY` 决定（`auto` = 配置了 SAIG 就用模型）。
- `GET /events/{id}/plan` 的 `engines.default`：生成对话框默认选中的引擎。
- `GET /events/{id}/report` 多了 `summary_source`：`{"engine":"llm"|"rules","label","llm","stale_ai","ai_error"}`，以及 `review_edited`。
- 活动的 `archive_categories`（字符串数组，最多 8 项，每项 1–20 字）：现场归档分类，按活动配置；创建、PATCH、复制活动都带上。

