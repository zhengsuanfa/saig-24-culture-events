# 测试证据（脱敏）· SAIG #24

本目录全部来自 2026-12-19 本地实跑，不是设计图（设计图在 `docs/design/`，未改动）。所有联系人为 `.invalid` 合成数据，报告中联系方式已脱敏（如 `te***@example.invalid`），不含令牌或密钥。

## 5 张关键截图（真实应用，Google Chrome 无头渲染）

| 文件 | 画面 | 尺寸 |
| --- | --- | --- |
| [01-plan.png](01-plan.png) | 活动策划案：规则引擎方案、负责人、执行节点、准备事项 | 1586×992 |
| [02-materials.png](02-materials.png) | 宣传文案（公众号/朋友圈）与服务端渲染海报（二维码指向报名页） | 1586×992 |
| [03-register.png](03-register.png) | 公众手机报名页：余位、只收称呼+联系方式、提醒开关、用途告知 | 456×864 @2x |
| [04-registrations.png](04-registrations.png) | 报名管理与自动提醒：脱敏名单、确认/行前提醒已送达本地收件器（已排队/提供商已接受/已送达分开） | 1586×992 |
| [05-report.png](05-report.png) | 活动小结：报名 20、签到 18、未到 2、到场率 90%、声音 16+12+8=36、数据驱动建议 | 1586×992 |

`screens/` 另有整页截图与评委页（06-judge）。截图由 `node scripts/capture_evidence.mjs` 在新建演示空间里生成，过程记录（演示 ID、页面地址、浏览器报错数 = 0）见 [screenshots.json](screenshots.json)。

## 分层测试实跑结果（`scripts/test-all.sh`，2026-12-19 上午，全新 test 数据目录）

| 层 | 总数 | 通过 | 失败 | 跳过 | 阻塞 | 说明 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 静态交接检查 | 1 | 1 | 0 | 0 | 0 | `python3 tests/verify.py` |
| 单元 | 21 | 21 | 0 | 0 | 0 | 联系方式规范化、脱敏、提醒时刻、方案推导与校验、海报字形/边距/PDF 字体与字距、零分母 |
| 真实数据库集成 | 16 | 16 | 0 | 0 | 0 | 真实 SQLite + 真实 worker + 真实本地 SMTP 收件器：50 抢 1、并发同人、幂等、改期作废、退避、死信、收件器宕机、崩溃恢复、到期清理、重启持久化、故障隔离、未到期积压不阻塞已推进时钟的空间 |
| API 契约 | 14 | 14 | 0 | 0 | 0 | 错误体与 requestId、鉴权与跨空间、文件真实字节与哈希、导出审计、上传类型识别、限流与额度 |
| 独立未见样本 | 4 | 4 | 0 | 0 | 0 | 运行时随机种子生成新主题/名额/联系方式变体，独立集合运算判定（不读 expected.json） |
| 浏览器 E2E | 9 | 9 | 0 | 0 | 0 | Playwright 真实点击/填写/下载；jsQR 解码海报 PNG、pdf.js 读海报/策划/小结 PDF；390/320 宽度；控制台与 5xx 监听 |
| 评委用例（HTTP 实跑） | 8 | 7 | 0 | 0 | 0 | 24-01 自动核验 9/9 后标「人工复核」（可执行性需老师判断），不计为自动通过 |
| 实时栈时钟回归 | 13 | 13 | 0 | 0 | 0 | 运行中的 API + 真实 worker 进程 + 本地收件器，只经 HTTP：先造 27 个未到期演示空间积压，再按 reminder / event_end / retention 推进；提醒 1.1 s 进信箱、结束后 0.5 s 全部跳过、保留期满 4.8 s 清理。开发栈同样 13/13，见 [live-clock-check-test.json](live-clock-check-test.json)、[live-clock-check-dev.json](live-clock-check-dev.json) |
| 真实外部服务 | 3 | 0 | 0 | 0 | 3 | 大模型网关、外部 SMTP 测试信箱、短信沙箱：均未授权，见 [real-services.json](real-services.json) |

原始结果：[test-results/live-clock.txt](test-results/live-clock.txt)、[test-results/pytest.xml](test-results/pytest.xml)、[test-results/e2e.xml](test-results/e2e.xml)、[test-results/judge-cases.txt](test-results/judge-cases.txt)、汇总 [test-summary.json](test-summary.json)。

## 评委用例报告

[judge-run-test.json](judge-run-test.json) · [judge-run-test.csv](judge-run-test.csv) · [judge-run-test.html](judge-run-test.html)（可打印）。每题包含输入、请求步骤（时间、耗时、脱敏响应）、原始结果、预期与逐项判定依据、产物哈希、`evidence: real` 标识。表头注明：示例分不是老师打分。

送达口径：「已送达」= 本地收件器回执（项目内 SMTP 收件器/短信沙箱），**不是**外部邮件或短信提供商回执，也不代表真实手机或邮箱已收到。

## 自动与人工的分界

- 自动：上表各层。
- 人工（已做）：5 个主画面与 `docs/design/01–05.png` 逐屏目视对照（布局、配色、插画、字体层级一致；差异：设计图里的头像/真实地名为示意，实现用首字头像与虚构集合点）。
- 人工（待老师）：24-01 方案可执行性；海报实际打样。
- 阻塞：真实外部服务三项（需授权），补测命令 `scripts/test-real.sh`。
