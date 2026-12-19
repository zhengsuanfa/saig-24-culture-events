# 测试证据（脱敏）· SAIG #24

本目录全部来自 2026-12-19 本地实跑，不是设计图（设计图在 `docs/design/`，未改动）。所有联系人为 `.invalid` 合成数据，报告中联系方式已脱敏（如 `te***@example.invalid`），不含令牌或密钥。

## 5 张关键截图（真实应用，Google Chrome 无头渲染；2026-12-19 下午拍摄，含 three.js 主视觉与报名页波纹，浏览器报错 0）

> 这 5 张截图拍于本次「去硬编码、默认调用真实 AI」改动之前（按用户决定不重拍）：01 里的策划案标「规则引擎」，05 里的现场回顾是当时写死的「回到起点后…拼成一张声音地图」、建议标「系统建议」。现在配置了 SAIG 时这些位置由模型生成并标「AI 生成」，没配置或失败时显示只复述数字的「规则模板」。

| 文件 | 画面 | 尺寸 |
| --- | --- | --- |
| [01-plan.png](01-plan.png) | 活动策划案：规则引擎方案、负责人、执行节点、准备事项 | 1586×992 |
| [02-materials.png](02-materials.png) | 宣传文案（公众号/朋友圈）与服务端渲染海报（二维码指向报名页） | 1586×992 |
| [03-register.png](03-register.png) | 公众手机报名页：余位、只收称呼+联系方式、提醒开关、用途告知 | 456×864 @2x |
| [04-registrations.png](04-registrations.png) | 报名管理与自动提醒：脱敏名单、确认/行前提醒已送达本地收件器（已排队/提供商已接受/已送达分开） | 1586×992 |
| [05-report.png](05-report.png) | 活动小结：报名 20、签到 18、未到 2、到场率 90%、声音 16+12+8=36、数据驱动建议 | 1586×992 |

`screens/` 另有整页截图与评委页（06-judge）。截图由 `node scripts/capture_evidence.mjs` 在新建演示空间里生成，过程记录（演示 ID、页面地址、浏览器报错数 = 0）见 [screenshots.json](screenshots.json)。

## 分层测试实跑结果（`scripts/test-all.sh`，2026-12-19 18:0x，去硬编码改动后，全新 test 数据目录；真实外部服务另由 `scripts/test-real.sh` 实跑）

| 层 | 总数 | 通过 | 失败 | 跳过 | 阻塞 | 说明 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 静态交接检查 | 1 | 1 | 0 | 0 | 0 | `python3 tests/verify.py` |
| 单元 | 27 | 27 | 0 | 0 | 0 | 估算单价来自配置文件、主办方名称来自配置、规则模板不含主题化描述、海报二维码多解码器兜底（江滩海报实测发现）、联系方式规范化、脱敏、提醒时刻、方案推导与校验、海报字形/边距/PDF 字体与字距、长标题两行排版、零分母、视频配音密钥不进产品进程 |
| 真实数据库集成 | 16 | 16 | 0 | 0 | 0 | 真实 SQLite + 真实 worker + 真实本地 SMTP 收件器：50 抢 1、并发同人、幂等、改期作废、退避、死信、收件器宕机、崩溃恢复、到期清理、重启持久化、故障隔离、未到期积压不阻塞已推进时钟的空间 |
| API 契约 | 16 | 16 | 0 | 0 | 0 | 错误体与 requestId、鉴权与跨空间、文件真实字节与哈希、导出审计、上传类型识别、限流（演示空间模型调用不设额度）、海报任务失败明确上报、写锁排队超时返回 503 BUSY（可重试，不写入） |
| 模型服务（本地假网关） | 20 | 20 | 0 | 0 | 0 | `test_llm.py`：引擎开关（auto/llm/rules）、发布后自动请模型写文案与海报标语、标语与插画校验、小结只发汇总数字且数字逐项核对、小结失败降级并标注、演示载入走模型并降级、模型任务不堵塞通知与渲染、连接超时与回复超时分开报错、退避参数可配、401/403 不重试、429/5xx/超时有上限退避、system prompt 与多轮、视觉模型路由、限流与 PII 拦截、结构校验 + 修复上限、截断识别、显式降级标注、报名人信息不进提示词、未配置/上游故障状态；不调付费接口 |
| 独立未见样本 | 4 | 4 | 0 | 0 | 0 | 运行时随机种子生成新主题/名额/联系方式变体，独立集合运算判定（不读 expected.json） |
| 浏览器 E2E | 17 | 17 | 0 | 0 | 0 | Playwright 真实点击/填写/下载；新活动海报生成中不误报「旧版本」；jsQR 解码海报 PNG、pdf.js 读海报/策划/小结 PDF；390/320 宽度；控制台与 5xx 监听；动效 7 项（WebGL 不可用静态回退、减少动态、不挡点击、隐藏暂停、释放上下文、DPR 上限、报名页 456/320 同意告知可见） |
| 评委用例（HTTP 实跑） | 8 | 7 | 0 | 0 | 0 | 24-01 自动核验 9/9 后标「人工复核」（可执行性需老师判断），不计为自动通过 |
| 实时栈时钟回归 | 13 | 13 | 0 | 0 | 0 | 运行中的 API + 真实 worker 进程 + 本地收件器，只经 HTTP：先造 27 个未到期演示空间积压，再按 reminder / event_end / retention 推进；提醒 1.1 s 进信箱、结束后 0.5 s 全部跳过、保留期满 4.8 s 清理。开发栈同样 13/13，见 [live-clock-check-test.json](live-clock-check-test.json)、[live-clock-check-dev.json](live-clock-check-dev.json) |
| 真实外部服务（`scripts/test-real.sh`，单独运行，会产生模型费用） | 6 | 4 | 0 | 0 | 2 | SAIG：服务端「只回复 SAIG OK」、新主题策划案、新主题文案 3 项通过；浏览器 → 本应用后端 → SAIG 新主题全链路 1 项通过（生成 → 编辑 → 存版本 → 发布 → 海报 → 扫码报名）。外部 SMTP 测试信箱、短信沙箱未授权 → 阻塞。见 [real-services.json](real-services.json)、[saig-real/](saig-real/) |

同日 15:0x 有一轮在机器负载约 100 时跑出 24-04 失败：50 人抢 1 席里，1 人成功、7 人满员、42 个返回 500。原因是 SQLite 写锁排队超过 30 秒 busy_timeout，抛出 `database is locked`，被当成内部错误。没有超卖，抢位后余位仍是 0。修复：该异常改为返回 503 `BUSY`，并带 `Retry-After`。新增契约测试 `test_db_write_lock_timeout_is_busy_and_retryable_not_internal`。24-04 的断言没有改，仍要求其余 49 个返回满员；在正常负载下重跑通过，即上表。

原始结果：[test-results/live-clock.txt](test-results/live-clock.txt)、[test-results/pytest.xml](test-results/pytest.xml)、[test-results/e2e.xml](test-results/e2e.xml)、[test-results/judge-cases.txt](test-results/judge-cases.txt)、汇总 [test-summary.json](test-summary.json)。

## SAIG 大模型真实联调（`scripts/test-real.sh`，开发栈，qwen4-max）

- [saig-real/api-run.json](saig-real/api-run.json)：服务端黑盒。「只回复 SAIG OK」→ `SAIG OK`，2032 ms；新主题「京汉铁路记忆·二七纪念馆亲子拓印工作坊」策划案：模型生成，1 次调用，725+4435 tokens，修复 0 次，9 项校验全部通过；文案：1 次调用，405+1641 tokens，逐项核对通过。
- [saig-real/browser-run.json](saig-real/browser-run.json) 与截图 01–05：浏览器 → 本应用后端 → SAIG。新主题「江岸老照片里的“汉口之夏”·一元街社区夜话会」：连通测试 → 模型策划案（10/10 校验）→ 编辑并另存版本 → 发布 → 海报（[poster.png](saig-real/poster.png)、[poster.pdf](saig-real/poster.pdf)，二维码解码为报名页）→ 模型文案 → 456×864 扫码报名，回执剩余 19；浏览器报错 0。
- 记录只含 requestId、模型名、耗时、tokens 与业务结果；不含密钥、网关地址或报名人信息。

## 动效截图（three.js）

[motion/](motion/)：01 策划页 1440、02 素材页 1280、03 报名页 456、04 报名页 320、05 WebGL 不可用时的静态回退。

## 依赖安全审计

[dependency-audit.json](dependency-audit.json)：前端 npm audit 0 个漏洞；后端 pip-audit 5 个包 73 条公告，修复版本都要求 Python ≥ 3.10，属于破坏性升级，本次未升级。暴露面与上线前的处理见根目录 README「依赖安全审计与风险」。复测：`scripts/audit-deps.sh`。

## 评委用例报告

[judge-run-test.json](judge-run-test.json) · [judge-run-test.csv](judge-run-test.csv) · [judge-run-test.html](judge-run-test.html)（可打印）。每题包含输入、请求步骤（时间、耗时、脱敏响应）、原始结果、预期与逐项判定依据、产物哈希、`evidence: real` 标识。表头注明：示例分不是老师打分。

送达口径：「已送达」= 本地收件器回执（项目内 SMTP 收件器/短信沙箱），**不是**外部邮件或短信提供商回执，也不代表真实手机或邮箱已收到。

## 自动与人工的分界

- 自动：上表各层。
- 人工（已做）：5 个主画面与 `docs/design/01–05.png` 逐屏目视对照（布局、配色、插画、字体层级一致；差异：设计图里的头像/真实地名为示意，实现用首字头像与虚构集合点）。
- 人工（待老师）：24-01 方案可执行性；海报实际打样。
- 阻塞：真实外部服务三项（需授权），补测命令 `scripts/test-real.sh`。
