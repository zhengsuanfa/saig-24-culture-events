# 验收矩阵 · SAIG #24

题目要求 → 控件 → 方法+URL → 持久化（表/文件） → 异常 → 测试编号 → 实测证据。
测试编号前缀：`U` = `backend/tests/test_unit.py`，`M` = `test_llm.py`（统一模型服务，测试环境注入的本地假网关，不调付费接口），`R` = `scripts/test-real.sh`（真实 SAIG：`real_services.py` 服务端黑盒 + `frontend/e2e-real/saig-real.spec.ts` 浏览器真实链路），`I` = `test_integration.py`（真实 SQLite + 真实 worker + 真实本地 SMTP 收件器），`A` = `test_api.py`（HTTP 契约），`B` = `test_blind.py`（随机种子盲测），`E` = `frontend/e2e/*.spec.ts`（Playwright + Google Chrome 真实点击/下载），`J` = 评委用例 24-01…24-08 经 HTTP 实跑（`scripts/run_cases.py`），`L` = 实时栈时钟回归（`scripts/live_clock_check.py`，运行中的 API + worker + 本地收件器）。
证据文件在 `evidence/`；数字以 `evidence/test-summary.json` 与 `evidence/judge-run-*.json` 的实跑结果为准，汇总见 `evidence/README.md`。

## 一、评分项

| 题目要求 | 控件（data-testid） | 方法 + URL | 持久化 | 异常 / 边界 | 测试 | 证据 |
| --- | --- | --- | --- | --- | --- | --- |
| 输入主题与日期、地点、费用、人数、预算生成可执行方案（负责人、节点、设备、预算、雨天/安全预案） | `new-event` → `event-form` → `event-form-submit`；`plan-generate` / `plan-generate-start` | POST /api/v1/events；POST /events/{id}/plan → GET /jobs/{id} | events、revisions、tasks、jobs | 422 VALIDATION（结束早于开始、负费用、超长地点）；503 UNCONFIGURED（大模型未配置，不回退）；模型输出不合结构或与活动设置不一致 → 修复上限后 LLM_INVALID_OUTPUT；401/403 UPSTREAM_AUTH 不重试；429/5xx/超时有上限退避 | U rules_plan_*、validator_*；A test_event_validation、test_new_theme_plan_generation_and_llm_unconfigured；M model_plan_validated_repaired_labelled、invalid_output_fails_or_degrades_labelled、truncated_output；R 新主题 2 个；E ops 策划；J 24-01 | evidence/01-plan.png、judge-run-test.json |
| 方案结构化校验、可编辑、保存版本、切换新题 | `plan-edit` `plan-save` `plan-history` `plan-checks` `duplicate-event` | PUT /events/{id}/plan；POST …/plan/revisions/{no}/restore；POST /events/{id}/duplicate | revisions（no 递增）、tasks 重建 | 校验失败 422 并列出原因 | U validator_catches_unexecutable_plan；A new_theme_plan | evidence/01-plan.png |
| 公众号与朋友圈文案 | `copy-tab-*` `copy-edit-toggle` `copy-save` | GET/PUT /events/{id}/materials/copy | events.copy_* | 删掉时间/地点/费用/人数 → 422 | A test_materials_download_real_bytes | evidence/02-materials.png |
| 可下载无错字海报 PNG/PDF，标题/日期/二维码确定性排版，二维码指向有效报名路由 | `download-png` `download-pdf` `download-qr` `poster-img` | POST /events/{id}/materials → GET …/materials/{mid}/download | materials（sha256、fields_hash）+ `.data/<env>/files/` | 缺字形 / 越过安全边距 → 渲染失败（不出残图）；过期海报标记 `poster-stale` | U poster_render_checks_glyphs_and_margins、poster_pdf_embeds_each_weight_as_its_own_font、poster_missing_glyph_detected；A materials_download；E ops（jsQR 解码 PNG、pdf.js 抽 PDF 文字）；J 24-02 | evidence/02-materials.png |
| 改时间后需重新发布，旧提醒作废，二维码与报名页一致 | `republish-banner` `republish-btn` | PATCH /events/{id} → POST /events/{id}/publish | events.schedule_version、published_snapshot；message_outbox.status=superseded | 未发布前公开页仍显示旧版本 | I test_reschedule_supersedes_old_reminders；E ops 改期；J 24-02 | judge-run-test.json |
| 独立手机报名页、用途告知与明确同意 | `/events/:slug/register`：`register-consent` `register-submit` | GET /public/events/{slug}；POST …/registrations | registrations、consents（同意文本哈希与时间） | 未勾选 422 CONSENT_REQUIRED，不建记录不发通知 | A test_public_registration_rules；E register；J 24-03 | evidence/03-register.png |
| 必填、格式、容量、截止、重复、取消与重新报名 | `register-error` `cancel-registration` `register-again` | POST …/registrations、POST …/cancel | 部分唯一索引 uq_active_registration(event_id, contact_norm) WHERE status='active' | 409 DUPLICATE / FULL / DEADLINE_PASSED / CLOSED | U normalize_contact*；I cancel_and_reregister_releases_seat；B blind_registration_oracle；E register；J 24-03 | judge-run-test.json |
| 事务内预留名额，幂等键防重复提交 | （网络层） | POST …/registrations + `Idempotency-Key` | events.seats_taken 条件更新；idempotency_records | 同键不同体 409 IDEMPOTENCY_CONFLICT；重放 200 idempotent_replay | I fifty_concurrent_requests_one_seat、concurrent_same_contact_creates_one、idempotent_retry_and_conflict；B blind_concurrency_never_oversells；J 24-04 | judge-run-test.json |
| 回执、剩余名额与管理员名单一致 | `receipt-code` `receipt-remaining` / `stat-registered` `stat-remaining` | POST …/registrations；GET /events/{id}/registrations | registrations | — | E register、ops；J 24-03 | evidence/04-registrations.png |
| 签到幂等，禁止越权读取另一个活动 | `checkin-btn-*` `checkin-code` | POST /events/{id}/checkins | checkins（registration_id 唯一） | 重复签到返回 already；跨空间 404、他人演示 403 | A test_checkin_idempotent_and_report、test_cross_space_isolation；E ops 越权 | judge-run-test.json |
| 只收必需信息、脱敏显示、组织者鉴权、导出审计、到期清理与删除、公开端看不到名单 | `export-csv` `export-reason` `audit-log` `purge-btn` | GET /events/{id}/export?reason=；GET …/audit；POST …/purge；DELETE …/registrations/{rid} | audit_logs；registrations.status=purged/deleted | 缺 reason 422；保留期未到 409；未登录 401 | A export_audit_and_masking、public_summary_has_no_pii；I retention_purge_after_clock；E ops 导出 CSV 无明文；J 24-08 | judge-run-test.json |
| 事务内创建 outbox；真实 worker 调度“报名确认”与“活动前一天 14:00 (Asia/Shanghai)” | `open-outbox` `outbox-status` `reminders-panel` | GET /events/{id}/notifications | message_outbox（dedupe_key=event:registration:kind:version）、receipts、worker_heartbeats | 取消报名的通知作废；活动结束后不补发 | U reminder_due_is_day_before_1400_shanghai；I outbox_dedupe_and_delivery_and_receipts、cancelled_registration_never_contacted；J 24-05 | evidence/04-registrations.png |
| 改期、取消、重试、退避、失败队列、重启恢复、提供商回执；已排队/已接受/已送达分开 | `outbox-retry-*` `receipts-*` | POST …/notifications/{nid}/retry；GET …/receipts | message_outbox.attempts/next_attempt_at/last_error；receipts | 451 临时失败 → 指数退避；5 次后 dead；收件器宕机后恢复；崩溃租约回收按 Message-ID 对账不重发 | I temporary_failure_backoff_then_success、injected_fault_is_bound_to_one_message_not_shared_address、permanent_failure_goes_to_dead_letter_and_manual_retry、sink_down_then_recovers、crash_recovery_does_not_resend、restart_persistence；J 24-06 | judge-run-test.json |
| `.invalid` 只进本地收件器，严禁外发；短信写明沙箱 | 评委页 `judge-mailbox` | GET /demo/sessions/{id}/mailbox；本地收件器 http://127.0.0.1:7241/ | `.data/<env>/mailbox.sqlite` | 保留域名一律本地；外部 SMTP 需 SMTP_ALLOW_EXTERNAL=1 | U local_only_domains；J 24-05 | evidence/real-services.json（外部通道 BLOCKED） |
| 可注入时钟，不改系统时钟；推进后真实 worker 按空间时钟投递 | 评委页 `judge-clock-*` → `judge-mailbox` | POST /demo/sessions/{id}/clock → GET /demo/sessions/{id}/mailbox | spaces.clock_value；到期判断在 SQL 里按各空间时钟过滤（未到期积压不占扫描窗口） | 只能前进；正式空间不可设 | I retention_purge_after_clock、not_yet_due_backlog_never_blocks_a_space_whose_clock_advanced；L `scripts/live_clock_check.py`（27 空间积压 + reminder/event_end/retention 三个 preset，黑盒 HTTP + 真实 worker 进程）；E judge | evidence/live-clock-check-test.json |
| 签到、作品/声音归档与统计，自动得出报名/到场/未到/到场率/提醒成功/改进建议，零分母 | `archive-upload` `report-*` | POST /events/{id}/archives；GET /events/{id}/report | archives + 文件；summaries | 文件头识别：伪装文件 415、过大 413；零报名显示 “—”/分母为 0 | U report_pdf_zero_denominator、suggestions_are_data_driven；A archive_upload_sniffing、checkin_idempotent_and_report；J 24-07 | evidence/05-report.png |
| 一页预览并导出 PDF；海报与小结中文字体、打印边界 | `report-pdf` | POST /events/{id}/report/pdf → 下载 | materials(kind=report_pdf) | 长文本自动换行，超出则拒绝渲染；PDF 字距不外溢、各字重独立嵌入 | U poster_render_checks_glyphs_and_margins、poster_pdf_embeds_each_weight_as_its_own_font、report_pdf_zero_denominator；E ops（pdf.js 读页数=1、文字） | evidence/05-report.png |
| 大模型：统一服务端调用、结构化输出校验与修复上限、错误分类与重试、限流/并发、requestId、日志脱敏 | 生成对话框 `llm-status` `plan-fallback` `llm-ping`；素材页 `copy-ai-generate` `copy-source`；策划页 `plan-source` `llm-trace` | POST /events/{id}/plan {"engine":"llm"}；POST /events/{id}/copy；GET /llm/status；POST /llm/ping；GET /ready | llm_calls（只存用途/模型/结果/状态码/requestId/耗时/tokens）、revisions.meta、events.copy_meta | UNCONFIGURED 503；UPSTREAM_AUTH/REJECTED/RATE_LIMITED/TIMEOUT/FAILED；LLM_RATE_LIMITED 429；LLM_BUSY；LLM_INVALID_OUTPUT；PII_BLOCKED 422 | M 10 项；A test_health_ready_openapi；R ping + 2 个新主题 | evidence/saig-real/（api-run.json、browser-run.json、01–05 截图、poster.png/pdf） |
| 红线：报名信息不发给模型 | — | 发送前扫描手机号/邮箱/身份证号 | — | PII_BLOCKED，请求不发出 | M registrant_data_never_reaches_the_model | — |
| 长标题海报（真实联调发现） | `poster-job-failed` | POST /events/{id}/materials → GET /jobs/{id} | materials | 两行仍排不下 → RENDER_CHECK_FAILED，素材页显示原因 | U long_poster_title_breaks_into_two_lines…；A failed_poster_job_is_reported… | evidence/saig-real/poster.png |
| 海报生成中不误报「旧版本」（录评审视频时抽帧发现） | `poster-pending`、`poster-stale` | POST /events/{id}/publish → GET /events/{id}/materials | materials | 没有海报时只显示「正在后台生成」，有海报且过期才显示「海报基于旧版本」 | E 新活动尚无海报…海报出现后可下载 | — |
| 动效（three.js，按需加载，WebGL 不可用静态回退，减少动态，隐藏暂停，卸载释放，不挡点击与焦点，不进海报/小结 PDF） | Hero `data-motion`；报名页 `.m-art-wrap` | — | — | WebGL 不可用 → 静态帧；reduced-motion → 不加载 three | E motion.spec.ts 7 项 | evidence/motion/01–05 |

## 二、系统工程

| 要求 | 实现 | 测试 |
| --- | --- | --- |
| GET /health、/ready、任务状态 | system router；/ready 汇总数据库、worker 心跳、收件器、字体、大模型 | A test_health_ready_openapi |
| 统一错误体 + requestId | errors.py + 中间件 | A test_error_envelope_and_request_id |
| 过载时写锁排队超时 → 503 BUSY（可重试），不是 500 | main.py `OperationalError` 处理器：`database is locked` → 503 BUSY + `Retry-After: 2`；不超卖由 BEGIN IMMEDIATE 保证 | A test_db_write_lock_timeout_is_busy_and_retryable_not_internal；J 24-04（机器负载约 100 时曾出现 42 个 500，见 evidence/README） |
| 视频配音密钥不进产品进程 | `config._load_dotenv` 跳过 `VOLC_TTS_*` / `DOUBAO_TTS_*`；只有 `scripts/video/q24.mjs` 读取，用于评审视频旁白 | U test_dotenv_never_loads_voice_over_credentials；`grep -rn VOLC backend/app frontend/src` 为空 |
| 限流；演示空间模型调用不设额度 | ratelimit.py；jobs.count_llm_call 只计数不拦截 | A test_rate_limit_and_demo_llm_calls_are_not_capped（429 RATE_LIMITED；演示空间连续多次模型调用都受理） |
| 去硬编码：配置了 SAIG 就默认用模型（策划、文案、海报标语、小结、演示载入、用例 24-01），规则只作标注过的降级；引擎可配 | config.resolve_engine（ENGINE_DEFAULT / DEMO_ENGINE / JUDGE_PLAN_ENGINE / AUTO_AI_COPY）；jobs.queue_ai_copy、generate_ai_summary；report.summary_validator；materials.poster_copy / art_allowed | M test_engine_settings_resolve_and_are_reported、test_publish_queues_model_copy_and_rules_engine_does_not、test_model_poster_lines_are_validated、test_summary_is_written_by_model_from_aggregates_and_numbers_are_checked、test_summary_failure_falls_back_to_labelled_template_in_pdf、test_report_pdf_skips_model_when_rules_engine_configured、test_demo_load_uses_model_and_falls_back_labelled；R 真实网关：演示载入走模型 + AI 小结 2 轮（evidence/saig-real/dehardcode-run.md） |
| 模型任务不堵塞通知与渲染 | worker.ModelLane：调用模型的任务在 SAIG_MAX_CONCURRENCY 个线程里跑，主循环继续投递通知、渲染海报和 PDF | M test_model_jobs_do_not_block_fast_jobs |
| 主办方、单价、归档分类是配置而不是代码 | ORG_NAME / ORG_FOOTER / MAIL_FROM；PLAN_UNIT_PRICES_FILE（backend/app/data/unit_prices.json）；events.archive_categories（演示活动取自素材 sounds） | U test_organiser_identity_is_configuration、test_rules_unit_prices_come_from_config_file、test_rules_copy_and_summary_have_no_theme_specific_text、test_suggestions_are_data_driven |
| 模型状态探测：一次失败不长时间挂「上游故障」 | llm._probe_models：失败结果只复用 SAIG_PROBE_TTL_FAIL 秒，成功复用 SAIG_PROBE_TTL_OK 秒，超时 SAIG_PROBE_TIMEOUT | M test_failed_probe_is_retried_soon_and_good_probe_is_reused |
| 模型调用超时分清「连不上网关」和「等回复超时」；重试退避可配 | llm.chat：ConnectTimeout/PoolTimeout 报 SAIG_CONNECT_TIMEOUT，其余超时报 SAIG_TIMEOUT；退避 SAIG_BACKOFF_BASE×2^(n−1)，上限 SAIG_BACKOFF_MAX（Retry-After 也受此上限） | M test_errors_are_classified_and_retries_bounded（两种超时文案）、test_backoff_comes_from_settings |
| 海报二维码服务端解码不因插画误检而失败 | qrscan.decode_qr：依次试 QRCodeDetector、QRCodeDetectorAruco、0.75/1.5 倍缩放；返回原值，仍须与报名 URL 完全相等（演示「模拟扫码」与评委 runner 共用） | U test_qr_decode_falls_back_when_classic_detector_misses |
| 开发与测试隔离 | dev 8124/5124/7240-7241、`.data/dev`；test 9124/6124/7242-7243、`.data/test`；pytest 临时目录 + 7244-7245；评审视频 video 6144/9144/7248-7249、`.data/video` | scripts/env.sh |
| 文件真实字节、名称、类型、哈希，重启后可查 | `X-Content-SHA256` + materials 表 | A materials_download；I restart_persistence |
| 评审答案不注入业务算法 | 只有 `backend/app/judge/verdict.py` 读取 expected.json；业务服务不读取 | `grep -rn expected.json backend/app --include=*.py` |

## 三、评委用例 → 自动判定

| 用例 | 自动执行内容（新沙箱、真实 HTTP） | 判定 |
| --- | --- | --- |
| 24-01 策划 | 24 人/录音笔 6 支生成方案，检查负责人、物资、节点、雨天预案、分组 6×4 | 自动检查全过仍标 **人工复核**（“可执行”需老师判断） |
| 24-02 联动 | 副本改 15:00 → 重新发布 → 解码新海报二维码、抽 PDF 文字、比对公开页与提醒版本 | 自动 |
| 24-03 报名 | 20 条基础 + challenge 前三行 | 自动 |
| 24-04 并发 | 并发提交最后 5 条 | 自动 |
| 24-05 提醒 | 推进时钟到前一天 14:00，重复触发 worker | 自动 |
| 24-06 重试 | 收件器对一个收件人拒收 2 次后恢复 | 自动 |
| 24-07 复盘 | 18 签到 + 16/12/8 段声音 | 自动 |
| 24-08 隐私 | 公开小结页/PDF 无联系方式与名单；删除与到期清理 | 自动 |
