<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.jpg">
  <img src="docs/readme/banner-light.jpg" width="880" alt="听见黎黄陂路 · 文化活动策划和报名助手（插画为 AI 生成）">
</picture>

# 听见黎黄陂路 · 文化活动策划和报名助手

An event planning and sign-up assistant for small cultural organisers: plan, copy, poster, sign-up, reminders and a one-page recap from one event record.<br>
一个活动主题，从策划、报名到小结 · SAIG 黑客松 · 赛题 #24 · 发单方：江岸区墨以文化 · 验收导师席：T04 文化创意与内容

[![SAIG](https://img.shields.io/badge/SAIG-%E7%9C%9F%E5%AE%9E%E6%8E%A5%E5%85%A5-2ea44f?style=flat-square)](#真实接入-api-声明)
![模型](https://img.shields.io/badge/%E6%A8%A1%E5%9E%8B-qwen4--max-127a68?style=flat-square)
[![测试](https://img.shields.io/badge/%E6%B5%8B%E8%AF%95-121%20%E9%A1%B9%E9%80%9A%E8%BF%87-brightgreen?style=flat-square)](#测试)
[![线上演示](https://img.shields.io/badge/%E7%BA%BF%E4%B8%8A%E6%BC%94%E7%A4%BA-%E5%8F%AA%E8%AF%BB%E9%9D%99%E6%80%81%E7%89%88-e8692c?style=flat-square)](https://saig-24-culture-events.netlify.app)
![Python](https://img.shields.io/badge/Python-%E2%89%A5%203.9-3776AB?style=flat-square&logo=python&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-%E2%89%A5%2020-339933?style=flat-square&logo=nodedotjs&logoColor=white)
![仓库](https://img.shields.io/badge/%E4%BB%93%E5%BA%93-%E4%B8%8D%E5%90%AB%E5%AF%86%E9%92%A5-lightgrey?style=flat-square)

[在线演示](https://saig-24-culture-events.netlify.app) · [评委页面](https://saig-24-culture-events.netlify.app/judge) · [演示视频](#赛题对应) · [界面预览](#界面预览) · [快速开始](#快速开始) · [真实接入声明](#真实接入-api-声明)

</div>

> [!IMPORTANT]
> **评委 3 分钟路线**
> 1. 打开线上只读版的[评委页](https://saig-24-culture-events.netlify.app/judge)，看题目、评分表、红线和用例清单；再点开[策划案](https://saig-24-culture-events.netlify.app/manage/evt_1cdab973c67e4b1e/plan)和[手机报名页](https://saig-24-culture-events.netlify.app/events/lihuangpi-75237b/register)。线上不调用模型，策划案标「规则引擎（离线，非大模型）」，报名按钮已禁用。
> 2. 看模型真实生成的样子：[策划案截图](evidence/saig-real/02-plan-model-generated.png)标「模型生成 · qwen4-max」和 requestId；[去硬编码后的实测记录](evidence/saig-real/dehardcode-run.md)写了「载入虚构活动」走模型、AI 小结 2 轮的结果。
> 3. 本地跑完整版：运行 `scripts/init.sh`，在生成的 `.env` 里填 `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_MODEL`，再运行 `scripts/start.sh`，打开 http://127.0.0.1:5124/judge 点「载入虚构活动」。模型现场写策划案和文案，海报自动重绘，实测约 72 秒。

> [!NOTE]
> - 线上站是只读静态快照：2026-12-19 部署，构建来自提交 7cd5fa7，早于去硬编码改动。它没有后端，不调用模型，不能报名，也不能生成。
> - 本地配好 SAIG 后，策划案、文案、海报标语和小结默认实时调用模型。模型较慢：2026-12-19 实测新主题策划案单次 46.5 秒，「载入虚构活动」到策划、文案、海报全部完成约 72 秒。单次调用默认 120 秒超时（`SAIG_TIMEOUT`）；失败时按各项规则降级并标明来源（策划案标「模型失败后降级」，小结显示「规则模板」），不冒充 AI。
> - 活动、时间和人员都是虚构的，报名人用 `.invalid` 合成邮箱。界面和海报插画裁切自设计交接图，设计图是 AI 生成的。
> - `evidence/` 下 5 张关键截图、评审视频和线上版都早于去硬编码改动，画面里的策划案标「规则引擎」；模型生成的样子见 `evidence/saig-real/`。

## 一眼看懂

- **解决什么**：小型文化活动每次都要从头策划、做海报、收报名。这里输入一次活动信息，策划案、宣传文案和海报、手机报名页、报名确认和行前提醒、活动后一页小结，都用同一份活动数据生成。
- **给谁用**：小型文化机构的活动组织者（运营端），以及扫码报名的公众（手机报名页）。
- **AI 做了什么**：SAIG 大模型（实测 qwen4-max）在服务端实时写策划案、公众号和朋友圈文案、海报横幅标语，以及活动后的现场回顾和改进建议。
- **最值得看的一处**：本地启动后打开评委页 `/judge`，点「载入虚构活动」。模型现场写出策划案和文案，海报自动重绘；然后模拟扫码报名、推进演示时钟看提醒进本地信箱、签到、导出小结 PDF。线上只读版可以先浏览各页面。
- **怎么保证可靠**：模型输出要逐项核对日期、人数、费用、预算和报名链接，不对就发回修复；模型失败时退回规则并标注来源；报名人的姓名和联系方式不发给模型；名额在事务里预留，不超卖。

输入一个江岸本地文化活动的主题、日期、地点、费用、名额和预算即可开始。预置样例是「听见黎黄陂路｜街巷声音采集工作坊」，活动、时间和人员都是虚构的。

| 评审入口 | 地址 |
|---|---|
| 在线演示 | https://saig-24-culture-events.netlify.app （只读静态版，见「线上演示版」） |
| 代码仓库 | https://github.com/zhengsuanfa/saig-24-culture-events （默认分支 main；飞书表单里的 feat/saig-24 分支链接内容相同） |
| 演示视频 | 见下方「赛题对应」 |
| 评委页面 | 线上只读版 https://saig-24-culture-events.netlify.app/judge ；完整版需本地启动后打开 http://127.0.0.1:5124/judge ；评委手册 [JUDGE.md](JUDGE.md) |

## 界面预览

第一张写这道题做什么、AI 用在哪；后两张是截图拼图：一张走完真实联调的主线，一张看报名管理和版本留痕。截图都来自本仓库。标「模型生成 · qwen4-max」「AI 生成 · qwen4-max」的内容，是 2026-12-19 本地接真实 SAIG 网关时模型当场写的；线上只读版不调用模型。

<p align="center"><img src="docs/readme/preview-24.jpg" width="880" alt="#24 策划报名：左边是要点，右边是模型生成的策划案和手机报名页"></p>

<p align="center"><img src="docs/readme/preview-24-flow.jpg" width="880" alt="真实联调：连通测试回复 SAIG OK，模型写文案、服务端排版海报，扫码报名成功"></p>

<p align="center"><img src="docs/readme/preview-24-ops.jpg" width="880" alt="报名管理与自动提醒；策划案第 1 版模型生成、第 2 版人工编辑"></p>

配图由 [docs/readme/make_art.py](docs/readme/make_art.py) 生成。底图是仓库里的海报插画 `backend/assets/img/poster-street.png`，截图取自 `evidence/` 和 `evidence/saig-real/`，标题字体是马善政楷书和思源黑体（字体文件不进仓库，运行时用 `--fonts` 指定）。

<details>
<summary>原图：宣传素材页真实联调截图</summary>

<p align="center"><img src="evidence/saig-real/04-materials-ai-copy-poster.png" width="860" alt="宣传素材页：SAIG 模型为新主题写的公众号文案，旁边是服务端排版的海报"></p>
<p align="center"><sub>宣传素材页，2026-12-19 真实联调截图。画面里是真实联调时另输入的新主题「江岸老照片里的“汉口之夏”」，不是预置样例：左边公众号文案由 SAIG qwen4-max 实时生成，底部标「AI 生成 · qwen4-max」和 requestId；右边海报由服务端按活动数据排版，二维码指向报名页。</sub></p>

</details>

## 真实接入 API 声明

> 本项目接入了真实的 SAIG 大模型 API（OpenAI 兼容接口，`/chat/completions`）。界面上标「AI 生成」或「模型生成 · 模型名」的内容，都是服务端用 `.env` 里的密钥实时调用模型得到的，不是 mock，也不是预录。模型不可用时界面标「规则引擎」「规则模板」或「模型失败后降级」，不会冒充 AI。仓库里不含任何密钥，只在 `.env.example` 里列变量名。

| AI 能力 | 模型 | 调用入口 | 代码位置 | 模型不可用时 |
|---|---|---|---|---|
| 策划案：结构化 JSON（负责人、任务节点、设备、预算、雨天和安全预案） | SAIG（`SAIG_MODEL`，实测 qwen4-max） | `POST /api/v1/events/{id}/plan`，`{"engine":"llm"}` → 后台任务 `plan.generate`；评委页「载入虚构活动」、用例 24-01 也走这里 | [`llm.py`](backend/app/services/llm.py) `plan_messages`、`chat_json`；[`planner.py`](backend/app/services/planner.py) `llm_validator`、`validate_plan`；[`jobs.py`](backend/app/services/jobs.py) `_run_plan` | 修复到上限仍不通过就报 `LLM_INVALID_OUTPUT`；勾选降级时（默认勾选）保存规则引擎方案，版本上标「模型失败后降级」；未配置时标「规则引擎（离线，非大模型）」 |
| 公众号、朋友圈文案，以及海报横幅标语和插画选择 | 同上 | `POST /api/v1/events/{id}/copy`；发布、改期后重新发布、重新生成物料时自动排 `copy.generate` | [`llm.py`](backend/app/services/llm.py) `copy_messages`；[`materials.py`](backend/app/services/materials.py) `llm_copy_validator`、`poster_copy`；[`jobs.py`](backend/app/services/jobs.py) `_run_copy`、`queue_ai_copy` | 保留现有文案（改期后为「规则模板」），物料页写明失败原因；海报标语标「规则模板」 |
| 活动小结：现场回顾和改进建议 | 同上 | `POST /api/v1/events/{id}/report/generate`；导出小结 PDF 时先生成 | [`llm.py`](backend/app/services/llm.py) `summary_messages`；[`report.py`](backend/app/services/report.py) `summary_facts`、`summary_validator`；[`jobs.py`](backend/app/services/jobs.py) `generate_ai_summary` | 显示只复述统计数字的「规则模板」，并写明模型失败原因 |
| 连通测试「只回复 SAIG OK」 | 同上 | `POST /api/v1/llm/ping` | [`llm.py`](backend/app/services/llm.py) `ping` | 未配置时返回 `UNCONFIGURED` |

以下由代码确定性完成，不调用模型：海报的标题、日期、地点、费用和二维码排版（Pillow + qrcode，PDF 用 ReportLab）；方案、文案、小结与活动数据的一致性校验；报名名额、去重、幂等、取消和签到；到场率等统计；规则引擎方案和规则模板；报名确认和行前提醒——内容是本地模板（[`notify.py`](backend/app/services/notify.py) `confirmation_text`、`reminder_text`，只含活动信息），按演示时钟调度，投到本地收件器。

发给模型的只有活动信息和汇总数字，不发报名人的姓名、手机号、邮箱；发送前还会扫描手机号、邮箱和身份证号，命中就拦截（`PII_BLOCKED`）。

真实调用证据：[evidence/saig-real/dehardcode-run.md](evidence/saig-real/dehardcode-run.md)（去硬编码后：载入虚构活动走模型、AI 小结 2 轮）、[api-run.json](evidence/saig-real/api-run.json) 和 [browser-run.json](evidence/saig-real/browser-run.json)（新主题策划案、文案、浏览器全链路），以及截图 [02 模型生成的策划案](evidence/saig-real/02-plan-model-generated.png)、[04 模型文案与海报](evidence/saig-real/04-materials-ai-copy-poster.png)。

线上站当前状态：https://saig-24-culture-events.netlify.app 是只读静态快照（2026-12-19 部署，构建来自提交 7cd5fa7，早于去硬编码改动，见 [evidence/deploy/README.md](evidence/deploy/README.md)）。它没有后端，不调用模型，页面上的策划案如实标「规则引擎（离线，非大模型）」。要体验实时模型生成，在本地 `.env` 填好 `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_MODEL`，运行 `scripts/start.sh`，打开 http://127.0.0.1:5124/judge 。

## 赛题对应

| 赛题 | 做了什么 | 演示入口 | 演示视频 |
|---|---|---|---|
| #24 文化活动策划和报名助手 | 输入主题出策划案、宣传文案和海报，生成手机报名表和自动提醒，活动后出一页小结 | 评委页 `/judge`（线上只读版或本地完整版）；运营端 `/`；手机报名页 `/events/<slug>/register` | [观看](https://bcn0wztihsfk.feishu.cn/file/CeKvbUytnoGTYGxwS9xcZaK3nYf) |

题面、评分和红线见 [BRIEF.md](BRIEF.md)。评分项：策划案可执行 35 分、报名和提醒跑通 30 分、海报可用 20 分、说明完整 15 分；红线是「报名信息只用于本活动」。

## 功能亮点

### 🎙️ #24 文化活动策划和报名助手

1. 配置了 SAIG 模型时，策划案、公众号和朋友圈文案、海报标语、活动小结都默认由 SAIG 实时生成。策划案是结构化 JSON（负责人、任务节点、设备、预算、雨天和安全预案），服务端用 schema 校验，并核对日期、人数、费用和预算上限，不一致就发回模型修复。模型失败或未配置时退回规则引擎或规则模板，界面逐项标明「AI 生成」「规则模板」或「模型失败后降级」。
2. 宣传文案与活动信息逐项核对，发布或改期后自动请模型重写。海报的标题、日期、地点、费用和二维码按活动数据确定性排版，扫码直达手机报名页；只有横幅标语和插画由模型给出，并经服务端校验。
3. 并发报名不超卖：30 个并发请求抢 4 个名额，正好 4 个成功、26 个返回已满；同一联系人 10 个并发请求只成功 1 个。
4. 演示时钟驱动行前提醒：推进时钟约 1 秒内，20 封提醒全部投递到本地信箱；13 项实时时钟回归通过。
5. 报名信息只用于本次活动：公开页不显示他人信息，后台联系方式脱敏；姓名和联系方式不发给模型，活动小结只发汇总数字。自动化 121 项通过；24-01 方案可执行性待人工复核；外部 SMTP 和短信未接入，这 2 项阻塞。演示载入走模型、AI 海报标语和 AI 小结已在真实 SAIG 网关上实测通过。

补充：活动小结只把汇总数字发给模型；回顾和建议里出现的每个数字都必须来自统计，否则发回修复。

截图（真实应用，2026-12-19 下午拍摄，早于去硬编码改动，见「已知限制」；说明见 [evidence/README.md](evidence/README.md)）：

| | |
|---|---|
| <img src="evidence/01-plan.png" width="420" alt="01 策划案"><br>01 策划案 | <img src="evidence/02-materials.png" width="420" alt="02 文案与海报"><br>02 文案与海报 |
| <img src="evidence/03-register.png" width="420" alt="03 手机报名页"><br>03 手机报名页 | <img src="evidence/04-registrations.png" width="420" alt="04 报名管理与提醒"><br>04 报名管理与提醒 |
| <img src="evidence/05-report.png" width="420" alt="05 活动小结"><br>05 活动小结 | <img src="evidence/screens/06-judge.png" width="420" alt="06 评委页"><br>06 评委页 |

## 快速开始

### ⅰ. 环境要求

- macOS 或 Linux。
- Python 3.9 及以上；Node.js 20 及以上（含 npm）。
- 可选：Google Chrome，浏览器端到端测试用。没有 Chrome 时先运行 `cd frontend && npx playwright install chromium`。
- 不需要 Docker。SAIG 模型网关按调用计费，配置后策划、文案、海报标语和小结默认调用模型；不配置时界面显示「未配置」，自动改用规则引擎或规则模板并标注。

### ⅱ. 安装与启动

```bash
scripts/init.sh     # 一次性初始化
scripts/start.sh    # 启动开发环境（dev 档）
```

`scripts/init.sh` 会：建 `backend/.venv` 并按锁文件安装依赖；下载 OFL 中文字体并按 sha256 校验；运行 `npm ci`；从 `.env.example` 生成 `.env`（随机组织者密码只写进 `.env`，不打印）；迁移数据库并写入种子数据。

`scripts/start.sh` 会启动本地收件器（SMTP 7240、网页 7241）、API（8124）、worker 和前端（5124），进程号写在 `.run/dev/`。

| 入口 | 地址 |
| --- | --- |
| 运营端（组织者登录，账号和密码见 `.env` 的 `ORGANIZER_USERNAME`、`ORGANIZER_PASSWORD`） | http://127.0.0.1:5124/ |
| 公众手机报名页（运营端「报名链接」或评委页「测试报名」给出地址） | `http://127.0.0.1:5124/events/<slug>/register` |
| 评委页 | http://127.0.0.1:5124/judge |
| 健康 / 就绪 | http://127.0.0.1:8124/api/v1/health · http://127.0.0.1:8124/api/v1/ready |
| OpenAPI | http://127.0.0.1:8124/api/v1/openapi.json · 交互文档 http://127.0.0.1:8124/api/docs |
| 本地信箱（项目内收件器，不是外部提供商） | http://127.0.0.1:7241/ |

5 分钟现场演示的操作顺序见 [docs/DEMO-SCRIPT.md](docs/DEMO-SCRIPT.md)。

### ⅲ. 配置模型密钥

后端从仓库根目录的 `.env` 读取配置，真实环境变量优先。`.env` 已被 `.gitignore` 忽略，不进 Git；`.env.example` 只有变量名和无敏感意义的示例值。密钥只放本地 `.env`，只在后端读取，前端不出现密钥（静态演示版构建后还会扫描 `.env` 的值，命中必须为 0）。

最少只要在 `.env` 里填 `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_MODEL` 三项，三项都填才算已配置；其余变量在 `scripts/init.sh` 生成 `.env` 时已按 `.env.example` 填好示例值。

<details>
<summary>全部 41 个环境变量（<code>.env.example</code>），另有 6 个可选变量和 2 个脚本专用变量</summary>

| 变量 | 用途 |
| --- | --- |
| `APP_ENV` | 运行档（dev / test 等） |
| `API_PORT`、`PUBLIC_BASE_URL` | 后端端口；报名链接和海报二维码用的站点地址 |
| `SMTP_MODE`、`SMTP_HOST`、`SMTP_PORT`、`MAILBOX_API` | 邮件通道；默认 `local-sink`，投到项目内本地收件器，`MAILBOX_API` 用来拉回执 |
| `SINK_SMTP_PORT`、`SINK_HTTP_PORT` | 本地收件器的 SMTP 端口和网页端口 |
| `SMTP_ALLOW_EXTERNAL` | 是否允许外发邮件；默认 0，不设为 1 时拒绝外部 SMTP |
| `ORGANIZER_USERNAME`、`ORGANIZER_PASSWORD` | 运营端组织者账号 |
| `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_MODEL` | SAIG 模型网关（OpenAI 兼容）；三项都填才算已配置 |
| `SAIG_VISION_MODEL` | 可选，图片理解模型；本题当前没有用到 |
| `SAIG_TIMEOUT`、`SAIG_CONNECT_TIMEOUT` | 模型调用超时、连接超时 |
| `SAIG_MAX_CONCURRENCY`、`SAIG_RATE_PER_MIN` | 进程内并发上限；跨进程每分钟调用上限 |
| `SAIG_MAX_RETRIES`、`SAIG_MAX_REPAIRS`、`SAIG_MAX_TOKENS` | 重试上限；输出不合格时的修复轮数上限；单次输出 token 上限 |
| `SAIG_PROBE_TIMEOUT`、`SAIG_PROBE_TTL_OK`、`SAIG_PROBE_TTL_FAIL` | 模型状态探测的超时，以及成功、失败结果各复用多少秒 |
| `SAIG_BACKOFF_BASE`、`SAIG_BACKOFF_MAX` | 调用失败后重试的退避：第 n 次等 BASE×2^(n−1) 秒，最多 MAX 秒；网关给的 Retry-After 也不超过 MAX |
| `WORKER_POLL_SECONDS`、`MAINTENANCE_SECONDS`、`BACKOFF_BASE_SECONDS` | worker 轮询间隔；维护任务间隔；通知重试的退避基数 |
| `ENGINE_DEFAULT` | 产品内生成用哪个引擎：`auto`（默认，配置了 SAIG 就用模型，否则规则引擎）、`llm`、`rules`。决定策划对话框的默认选项、发布后是否自动请模型写文案、小结 PDF 是否先请模型写回顾 |
| `DEMO_ENGINE`、`JUDGE_PLAN_ENGINE` | 评委页「载入虚构活动」和用例 24-01 用哪个引擎，取值同上，默认 `auto`（实时调用模型，失败时降级并标注）。用例 24-02～24-08 的沙箱副本不测策划，固定用规则引擎，避免 8 个用例各等一次模型 |
| `AUTO_AI_COPY` | 1（默认）= 发布、改期重新发布、重新生成物料时自动请模型重写文案和海报标语；0 = 只在点「用模型写文案」时调用 |
| `ORG_NAME`、`ORG_FOOTER`、`MAIL_FROM` | 主办方名称（海报、PDF 作者、通知署名）、海报页脚、通知发件人 |
| `PLAN_UNIT_PRICES_FILE` | 规则引擎用的估算单价表（JSON，单位分），默认 `backend/app/data/unit_prices.json`；预算行都标「估算单价」，表里没有的物品标「单价未配置」 |
| `SAIG_KEYCHAIN_SERVICE`、`SAIG_KEYCHAIN_ACCOUNT` | 可选，macOS 开发机：`SAIG_API_KEY` 为空时 `scripts/env.sh` 从这个钥匙串条目读密钥 |

代码还读取这些可选变量（都有默认值，见 `backend/app/config.py`）：`DATA_DIR`、`DATABASE_URL`（数据目录和数据库地址，默认 `.data/<档位>/`）；`DEMO_RATE_PER_HOUR`、`DEMO_RATE_PER_IP_HOUR`（新建演示空间的限流）；`REGISTER_RATE_PER_MIN`（公开报名限流）；`MAX_UPLOAD_BYTES`（上传上限，默认 8 MB）。

只给脚本用、产品进程不读的变量：`REAL_TEST_INBOX`（`scripts/test-real.sh` 用的外部测试信箱）；`VOLC_TTS_API_KEY`（评审视频配音）。后端加载 `.env` 时会跳过 `VOLC_TTS_*` 和 `DOUBAO_TTS_*`。

</details>

`SAIG_API_KEY` 在环境变量和 `.env` 里都为空、且设置了 `SAIG_KEYCHAIN_SERVICE` 时，`scripts/env.sh`（test 档除外）会静默尝试读本机钥匙串，读不到就显示「未配置」。钥匙串条目名只来自环境变量或 `.env`，不写在仓库里。密钥不打印到终端，也不写进日志。

### ⅳ. 停止与重置

```bash
scripts/stop.sh                     # 停止开发环境（只停本项目按进程号文件启动的进程）；停测试栈用 scripts/stop.sh test
scripts/reset-demo.sh               # 删除 dev 档全部评委演示空间，组织者正式数据不动
scripts/reset-demo.sh test --wipe   # 删除隔离测试数据目录 .data/test（只允许 test 档）
```

评委页里的「重置本次演示」只清当前这个演示空间，点之前要确认。

## 测试

```bash
scripts/test-all.sh
```

一条命令跑全量，顺序是：静态交接检查（`tests/verify.py`）→ 后端 pytest（单元、真实数据库集成、API 契约、模型服务、随机种子盲测；用临时数据目录和 7244/7245 收件器）→ 用 test 档启动隔离栈（9124/6124/7242/7243，数据在 `.data/test`）→ 8 道评委用例经真实 HTTP 实跑 → 实时栈时钟回归 → Playwright 浏览器端到端 → 停止测试栈 → 汇总到 `evidence/test-summary.json`。test 档不读 `.env`，并清空 `SAIG_BASE_URL`、`SAIG_API_KEY`、`SAIG_MODEL`，默认全量测试不调用付费模型接口；模型服务的分类、重试、修复、截断、降级和红线由 `backend/tests/test_llm.py` 用本地假网关（`httpx.MockTransport`）覆盖。

最近一次全量结果（2026-12-19 18:0x，去硬编码改动后，全新 test 数据目录；数字取自 [evidence/README.md](evidence/README.md) 和 [evidence/test-summary.json](evidence/test-summary.json)）：

| 层 | 总数 | 通过 | 失败 | 说明 |
| --- | ---: | ---: | ---: | --- |
| 静态交接检查 | 1 | 1 | 0 | `python3 tests/verify.py` |
| 单元 | 27 | 27 | 0 | 联系方式规范化、脱敏、提醒时刻、方案推导与校验、海报字形和边距、长标题两行排版、零分母、海报二维码多解码器兜底、估算单价来自配置文件、主办方名称来自配置、规则模板不含主题化描述等 |
| 真实数据库集成 | 16 | 16 | 0 | 真实 SQLite + worker + 本地收件器：50 抢 1、并发同人、幂等、改期作废、退避、死信、崩溃恢复、到期清理等 |
| API 契约 | 16 | 16 | 0 | 错误体与 requestId、鉴权与跨空间、文件字节与哈希、导出审计、限流（演示空间的模型调用不设额度）、写锁超时返回 503 BUSY |
| 模型服务（本地假网关） | 20 | 20 | 0 | 401/403 不重试、429/5xx/超时有上限退避（退避参数可配）、连接超时与回复超时分开报错、结构校验与修复上限、截断识别、显式降级、报名人信息不进提示词；引擎开关、发布后自动写文案、海报标语校验、小结只发汇总数字且数字核对、小结失败降级标注、演示载入走模型并降级、模型任务不堵塞其他任务 |
| 独立未见样本 | 4 | 4 | 0 | 运行时随机种子生成新主题、名额、联系方式变体，独立判定，不读 expected.json |
| 浏览器 E2E | 17 | 17 | 0 | Playwright 真实点击、填写、下载；解码海报二维码、读 PDF 文字；390/320 宽度；动效 7 项 |
| 评委用例（HTTP 实跑） | 8 | 7 | 0 | 24-01 自动核验 9/9 后标「人工复核」，不计为自动通过 |
| 实时栈时钟回归 | 13 | 13 | 0 | 运行中的 API + 真实 worker，先造 27 个未到期空间积压再推进时钟；提醒 1.1 s 进信箱 |

合计：自动化 121 项通过、0 失败；24-01 待人工复核 1 项。test 档不配置模型，所以这轮评委用例 24-01 和演示载入走的是规则引擎（结果上有标注）；走模型的路径由上表「模型服务」用假网关覆盖。原始结果在 `evidence/test-results/`，评委用例报告见 [evidence/judge-run-test.html](evidence/judge-run-test.html)（另有 [JSON](evidence/judge-run-test.json)、[CSV](evidence/judge-run-test.csv)）。

同日 15:0x 有一轮在机器负载约 100 时跑出 24-04 失败：50 人抢 1 席里 42 个请求返回 500（SQLite 写锁排队超过 30 秒）。没有超卖。修复后该情况返回 503 `BUSY` 并带 `Retry-After`，新增了契约测试；24-04 的断言没改，正常负载下重跑通过。

开发栈上也可以复核评委演示的时钟链路（真实 worker，不直接调投递函数）：

```bash
backend/.venv/bin/python scripts/live_clock_check.py --base http://127.0.0.1:8124
```

真实外部服务补测（需要开发栈在运行，**会产生模型调用费用**，不在 `test-all.sh` 里）：

```bash
scripts/test-real.sh
```

它跑 SAIG 连通、两个新主题的模型策划案与文案（服务端黑盒 + 浏览器真实链路），并打印本次调用次数和 tokens。最近结果 6 项：4 项通过，外部 SMTP 测试信箱和短信沙箱 2 项因未授权阻塞，脚本逐项输出 BLOCKED 和所需变量，不伪造结果。详见 [evidence/real-services.json](evidence/real-services.json)。

验收矩阵（题目要求 → 控件 → 接口 → 持久化 → 异常 → 测试编号）见 [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)。

## 架构与目录

前端是 React 19 + TypeScript + Vite。运营端、公众手机报名页和评委页在同一个应用里，统一经 `frontend/src/api/client.ts` 访问后端 `/api/v1`，前端不复制业务规则，名额、校验、通知状态和统计都来自后端。后端是 FastAPI（OpenAPI 自动生成）+ SQLAlchemy 2 + Alembic 迁移。独立 worker 进程负责通知投递和后台任务（模型策划、文案、海报渲染）。项目内的本地收件器（aiosmtpd）接收邮件，并提供短信沙箱。

- 数据库用 SQLite（WAL，每个事务 `BEGIN IMMEDIATE` 串行写）。本题是单机本地交付，免安装，可以整目录隔离 dev、test 和 pytest。名额用条件更新 `seats_taken < capacity` 在事务内预留，有效报名的唯一性由部分唯一索引保证，50 并发抢 1 席已实测。
- 通知：事务内写 outbox，worker 按可注入时钟到期投递；有租约、指数退避、死信，按 Message-ID 对账，重启后继续。提醒分「报名确认」和「活动前一天 14:00（Asia/Shanghai）」两类，按活动、报名、类型、版本去重。
- 海报：同一份版面描述分别由 Pillow 出 PNG、ReportLab 出矢量 PDF；发布前检查字形覆盖和安全边距，二维码由服务端解码核对。
- 各档位端口和数据目录互相隔离：dev 8124/5124/7240-7241（`.data/dev`）；test 9124/6124/7242-7243（`.data/test`）；pytest 用临时目录和 7244-7245；评审视频 video 档 9144/6144/7248-7249（`.data/video`）；静态快照 snapshot 档 9154/6154/7250-7251（`.data/snapshot`）。见 `scripts/env.sh`。

```
.
├── backend/
│   ├── app/            FastAPI：routers/ 接口，services/ 策划、素材、报名、通知、模型服务，judge/ 评委用例判定，worker.py，mailsink.py
│   ├── migrations/     Alembic 迁移
│   ├── assets/         字体许可证与海报插画
│   └── tests/          pytest：单元、集成、API 契约、盲测、模型服务
├── frontend/
│   ├── src/pages/      ops/ 运营端，public/ 报名页与公开小结，judge/ 评委页
│   ├── e2e/            Playwright 端到端
│   └── e2e-real/       真实 SAIG 浏览器链路
├── scripts/            初始化、启停、重置、测试、静态演示构建、视频录制
├── docs/               原交接包离线评审页、设计图、测试素材、API 与验收文档
├── evidence/           测试结果、截图、真实联调与部署证据
└── tests/verify.py     交接包静态校验
```

接口和错误码见 [docs/API.md](docs/API.md)，前端说明见 [frontend/README.md](frontend/README.md)。

## SAIG 大模型与外部服务

哪些内容由模型生成、代码在哪、模型不可用时怎么办，见上方[真实接入 API 声明](#真实接入-api-声明)。本节是配置、限流和降级的细节。

| 能力 | 当前实现 | 界面上的状态 | 环境变量 | 真实联调 |
| --- | --- | --- | --- | --- |
| 策划案、文案、海报标语、小结：模型生成（默认） | SAIG 模型网关（OpenAI 兼容，模型由 `SAIG_MODEL` 指定）：JSON 模式 + 服务端结构和一致性校验 + 有上限的多轮修复 | /ready、/judge、生成对话框显示「真实可用 / 未配置 / 上游故障」；版本、文案、海报标语、小结分别标「模型生成 · 模型名」「AI 生成 · 模型名」 | `SAIG_BASE_URL` `SAIG_API_KEY` `SAIG_MODEL`；引擎开关 `ENGINE_DEFAULT` `DEMO_ENGINE` `JUDGE_PLAN_ENGINE` `AUTO_AI_COPY` | `scripts/test-real.sh`（会产生费用） |
| 同上：规则引擎 / 规则模板（降级） | 只在模型未配置、调用失败或引擎设为 `rules` 时使用：按名额、设备、时段、预算推导分组、节点、设备、预算（估算单价来自配置文件）、预案；文案和小结只复述活动数据与统计数字，不写主题化描述；和模型输出走同一套校验 | 标「规则引擎（离线，非大模型）」「规则模板」；模型失败后降级时标「模型失败后降级」并显示失败原因 | `PLAN_UNIT_PRICES_FILE` | — |
| 邮件通知 | 项目内本地 SMTP 收件器（aiosmtpd），返回 250 并提供回执拉取 | 「本地收件器（沙箱）」 | `SMTP_MODE=local-sink` `SMTP_HOST` `SMTP_PORT` `MAILBOX_API` | 外部测试信箱需授权：`SMTP_MODE=external`、`SMTP_ALLOW_EXTERNAL=1`、`REAL_TEST_INBOX` |
| 短信通知 | 本地短信沙箱（收件器的 `/api/sms`） | 「短信沙箱，非真实手机送达」 | — | 没有短信供应商授权，未接入 |

**调用链**：浏览器只调本应用后端（`/api/v1`）→ 后端统一模型服务 `backend/app/services/llm.py` → SAIG 网关 `/chat/completions`。所有模型调用都经过这个服务，配置集中在 `backend/app/config.py`。

**统一模型服务**：

- 支持自定义 system prompt 和多轮 `messages`。需要图片理解时传 `images=`，自动改用 `SAIG_VISION_MODEL`；未配置则明确报 `UNCONFIGURED`。
- 超时、并发上限、跨进程限流（按 `llm_calls` 表计数）都可配置，变量见「配置」。演示空间的模型调用不设额度，可以直接调用。
- 状态探测用 `GET /models`，不耗 token。成功结果复用 `SAIG_PROBE_TTL_OK` 秒，失败结果只复用 `SAIG_PROBE_TTL_FAIL` 秒，网关偶发一次超时后几十秒内会重新探测。
- 错误分类：401/403 → `UPSTREAM_AUTH`，不重试；429 → 按 Retry-After 或指数退避重试；5xx、超时、连接失败 → 退避重试；其他 4xx → `UPSTREAM_REJECTED`，不重试。
- 每次 HTTP 尝试在 `llm_calls` 记一行：用途、模型、结果分类、HTTP 状态、我方 requestId（同时作为 `X-Request-ID` 发给网关）、网关 request id、耗时、tokens。不存提示词和回复正文，不存密钥；日志也只有这些字段。
- 结构化输出：实测该网关 `response_format: json_object` 返回干净 JSON，`json_schema` 被接受但不强制，所以用 JSON 模式 + pydantic 结构校验 + 业务一致性校验。不通过就把问题清单作为下一轮对话发回模型修复，最多 `SAIG_MAX_REPAIRS` 次。输出被截断（`finish_reason=length`）时不回传残缺正文，要求精简重出。

**出错时怎么降级**：修复到上限仍不通过，任务失败并返回 `LLM_INVALID_OUTPUT`。策划案：生成对话框里「模型失败时改用规则引擎」默认勾选，演示载入和用例 24-01 也带这个选项，降级后在版本上标注原因；取消勾选则失败即报错，不保存结果。文案：模型失败时保留现有文案（改期后为规则模板），物料页显示失败原因。小结：页面和 PDF 显示「规则模板」并写明模型失败原因。模型未配置时返回 `UNCONFIGURED`，不会拿模板冒充模型生成。

**模型任务不堵塞其他任务**：worker 把调用模型的任务放到单独的线程（数量为 `SAIG_MAX_CONCURRENCY`），通知投递、海报和 PDF 渲染在主循环继续，不会因为模型慢而延迟报名确认邮件。

**本题怎么用**：

- 策划案：`POST /events/{id}/plan {"engine":"llm"}`。模型必须回显日期、起止时间、地点、费用、名额，并与活动设置逐项比对；负责人只能来自名单；分组覆盖名额，节点按时间排且落在时段内，预算不超上限，雨天和安全预案不能为空。`checks` 由服务端计算，不采信模型自填。生成后可编辑、另存版本、恢复旧版、复制为新题。
- 宣传文案：`POST /events/{id}/copy`；发布、改期后重新发布、重新生成物料时也会自动排一个（`AUTO_AI_COPY=1`，响应里的 `copy_job`）。公众号和朋友圈两段都必须原样包含日期、开始时间、地点、名额、费用和报名链接，不能出现联系方式，公众号须有用途告知。改期后旧文案不再一致，先换回规则模板并标注来源，模型写好后替换。人工改过且仍与活动信息一致的文案不会被覆盖。
- 海报：同一次文案调用还返回 `poster{slogan, subtitle, art}`。横幅标语 6–16 字，不能含数字、价格、链接、联系方式；插画只能从素材清单里选，带地名的插画（黎黄陂路路牌街景）只能用于在该地点办的活动，其他活动用通用声波图。标题、日期、地点、费用、二维码不交给模型，按活动数据排版。模型写完文案后海报自动重新渲染，海报卡片标出标语来源。
- 活动小结：`POST /events/{id}/report/generate`，或导出小结 PDF 时（模型为引擎）先生成。发给模型的只有活动标题、时间、地点和汇总数字（报名、到场、未到、到场率、提醒送达、归档分类计数），没有姓名和联系方式。回顾必须写明到场人数和到场率，建议 2–5 条且带依据；出现统计里没有的数字就发回修复。统计数字变化后旧的 AI 小结失效，页面改显规则模板并提示。
- 连通测试：生成对话框和 /judge 状态卡上的「真实连通测试」→ `POST /llm/ping`，提示词是「只回复 SAIG OK」。

**默认关闭或未接入的能力**：图片理解（本题未用）；用图像模型生成海报底图（未接入）；外部 SMTP（默认 `SMTP_ALLOW_EXTERNAL=0`）；真实短信（只有沙箱）。

**切换模型**：改服务端 `.env` 的 `SAIG_MODEL`（网关 `/models` 当前列出 qwen4-max、qwen3.8-max、deepseek-v4-pro、glm-5.4、kimi-k3.1-pro 等），然后 `scripts/stop.sh && scripts/start.sh`。/ready 会用 `/models` 核对模型名，不存在就显示「上游故障」。

**真实联调结果**（2026-12-19，开发栈，模型 qwen4-max，`scripts/test-real.sh`）：

| 项目 | 结果 |
| --- | --- |
| 兼容性探测 | `GET /models` 200，列出 17 个模型；`json_object` 返回干净 JSON，`json_schema` 不强制 |
| 「只回复 SAIG OK」 | 服务端和浏览器两条路径都回复 `SAIG OK`，约 2 s，tokens 63+20 |
| 新主题策划案（服务端）：京汉铁路记忆·二七纪念馆亲子拓印工作坊 | 1 次调用，725+4435 tokens，46.5 s，修复 0 次，9 项校验全过，预算合计 ¥868 |
| 新主题文案（服务端） | 1 次调用，405+1641 tokens，18.2 s，时间、地点、费用、名额、报名链接逐项核对通过 |
| 新主题全链路（浏览器）：江岸老照片里的“汉口之夏”·一元街社区夜话会 | 生成（10/10 校验）→ 编辑 → 另存第 2 版 → 发布 → 海报 PNG/PDF（二维码解码为报名页）→ 模型文案 → 456×864 扫码报名，剩余 19；全程 57 s，浏览器报错 0 |
| 去硬编码后（18:1x–18:3x）：载入虚构活动走模型 | 策划案「模型生成 · qwen4-max」校验全过、6×4 分组；文案和海报标语由模型给出，海报自动重绘；约 72 s。见 [dehardcode-run.md](evidence/saig-real/dehardcode-run.md) |
| 去硬编码后：AI 小结 2 轮 | 都成功，数字全部来自统计；第 1 轮模型把「提醒还没到发送时间」误读成失败，已修复（统计里写明尚未到时间），第 2 轮回顾和建议正确 |
| 外部 SMTP 收件箱 / 短信沙箱 | 阻塞（未授权） |

证据：[evidence/saig-real/api-run.json](evidence/saig-real/api-run.json)、[evidence/saig-real/browser-run.json](evidence/saig-real/browser-run.json)、[海报 PNG](evidence/saig-real/poster.png)、[海报 PDF](evidence/saig-real/poster.pdf)。完整跑一次 `scripts/test-real.sh` 约 6 次模型调用、约 2.4k prompt + 11k completion tokens；含调试在内近 24 小时累计 23 次调用、21,420 + 46,027 tokens。

真实联调中发现并已修复的问题（都有回归测试）：

1. 首轮 `max_tokens=4000` 截断，策划案 3 次都不完整 → 识别 `finish_reason=length`，精简提示，上限改为 8000。
2. 模型自填 `checks` 字段导致 2 次无效修复 → 校验器丢弃模型自填的 `checks`。
3. 21 字的新主题标题单行排不下，海报安全边距检查失败 → 标题按分隔符自动分两行，仍排不下就明确报错，素材页显示失败原因。

模型相关代码：`backend/app/services/llm.py`（统一模型服务）、`planner.py`（一致性校验）、`materials.py`（文案校验和来源标注）、`jobs.py`（模型任务和降级）、`render.py`（长标题排版），迁移 `backend/migrations/versions/0002_llm_calls.py`，前端 `frontend/src/components/Llm.tsx`。

## 线上演示版

https://saig-24-culture-events.netlify.app 是用 `VITE_STATIC_DEMO=1` 构建的只读静态副本，没有后端，不调用模型。2026-12-19 部署（部署 6b2640f2513920f776c8680a，构建来自提交 7cd5fa7），线上验收 13/13，见 [evidence/deploy/README.md](evidence/deploy/README.md)。每页顶部都有固定横幅：「线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）」。

- 数据来源：`scripts/static-demo/export.mjs` 在本地隔离的 snapshot 档（不读 `.env`，不接模型）里建一个虚构演示空间，经真实 worker 推进提醒、签到和小结，再用 Chrome 打开各页面，把前端实际发出的 GET 结果原样录下。快照只去掉令牌和本地地址，不手写数据。海报二维码编码的是线上演示报名页地址。
- 线上能看：活动列表、策划案（标「规则引擎（离线，非大模型）」）、版本历史、雨天与安全预案、宣传文案、海报预览和 PNG/PDF/二维码下载、脱敏报名名单与统计、签到、活动小结和小结 PDF、公开报名页（456 宽）、评委专页（题目、评分表、红线、用例清单）、测试材料下载。
- 只有本地能用：生成策划案和文案（模型或规则）、编辑保存、发布、提交报名、取消和签到操作、演示时钟、提醒投递、本地信箱、导出 CSV、导出策划案或小结 PDF、评委用例实测。
- 禁用的按钮：报名按钮写「演示版不接收报名」并禁用，不收集、不存储、不发送任何信息。点其他写操作会提示「线上为静态演示版，…不可用，请本地运行（见 README）」，不会假装成功。
- 构建：`bash scripts/static-demo/build.sh`。依次导出快照、构建 `frontend/.dist-static`，写入 `_redirects`（SPA 回退）和 `_headers`，最后扫描 `.env` 的值、127.0.0.1/localhost、模型网关地址、非测试邮箱和手机号，命中数都必须为 0。
- 上传：只上传本地构建好的目录，不在 Netlify 上构建，不设置环境变量，不建 Functions，不关联 GitHub：`netlify deploy --prod --dir frontend/.dist-static --site <站点 ID>`。
- 线上验收：`node scripts/static-demo/verify-online.mjs`。用系统 Chrome 在 1440 和 456 两种宽度下检查横幅、控制台报错、对本地或模型网关的请求、报名按钮、写操作提示，并解码海报二维码。
- 静态分支只在 `VITE_STATIC_DEMO=1` 时编译进去，默认构建、开发环境和 `scripts/test-all.sh` 不受影响。

## 安全、隐私与红线

- **密钥**：只放本地 `.env`（Git 忽略），只在后端读取；不进前端、日志、截图、报告或提交。`.env.example` 只有变量名。视频配音密钥不进产品进程。
- **报名信息只用于本活动**：报名页只收称呼和联系方式，有用途告知和明确同意，未勾选同意不建记录、不发通知。公开页和公开小结不显示名单或联系方式；运营端名单脱敏显示；导出必须填写用途并留审计；支持删除和到期清理。
- **不发给模型**：发往模型的只有活动设置（标题、主题、日期、地点、费用、名额、预算、设备、负责人名单）。发送前扫描手机号、邮箱、身份证号，命中就返回 `PII_BLOCKED`，请求不发出。有测试逐条核对 20 条报名的称呼和联系方式都没有进入提示词。
- **通知不外发**：`.invalid`、`example.*` 等保留域名永远只进本地收件器；外部 SMTP 需要显式设置 `SMTP_ALLOW_EXTERNAL=1`。「已送达」只表示本地收件器回执，不代表真实邮箱或手机收到；短信只有沙箱。
- **演示数据都是虚构的**：活动、时间和人员均为虚构，基础名单用 `.invalid` 邮箱。评委演示在隔离的演示空间里进行，演示令牌只作用于该空间，24 小时过期，重置只清本次演示。历史日期用可注入的测试时钟重放，不修改系统时钟。
- **评审答案不进业务逻辑**：只有 `backend/app/judge/verdict.py` 读取 `docs/fixtures/expected.json`，业务服务不读。
- **运行范围**：服务只监听 127.0.0.1。公开仓库不要提交环境密钥、真实报名记录、私有文档或评委上传的样本。

## 依赖与许可

- 后端（`backend/requirements.lock.txt`，PyPI）：FastAPI、Uvicorn、SQLAlchemy、Alembic、Pydantic、httpx、aiosmtpd、python-multipart（MIT/BSD/Apache-2.0）；Pillow（MIT-CMU）、qrcode（BSD）、ReportLab 4.x（BSD）、pypdf（BSD）、fontTools（MIT）、opencv-python-headless（Apache-2.0，服务端二维码解码核对）、pytest（MIT）。
- 前端（`frontend/package-lock.json`，npm）：React、React DOM、React Router（MIT）、three.js 0.187.0（MIT，只用于运营端动效，按需加载）、Vite、TypeScript（MIT/Apache-2.0）、`@types/three`（MIT）、`@fontsource/noto-serif-sc` 和 `@fontsource/noto-sans-sc`（SIL OFL 1.1）；测试用 `@playwright/test`（Apache-2.0）、jsQR（Apache-2.0）、pngjs（MIT）、pdfjs-dist（Apache-2.0）。
- 海报和小结字体：Noto Serif SC、Noto Sans SC（SIL OFL 1.1，可商用）。`scripts/fetch_fonts.py` 按 sha256 校验下载到 `backend/assets/fonts/`；TTF 不入库，许可证 [OFL.txt](backend/assets/fonts/OFL.txt) 入库。
- 插画：裁切自本仓库设计交接图 `docs/design/*.png`（项目自有视觉参考），用于界面和海报底图。

**依赖安全审计（2026-12-19）**：复测命令 `scripts/audit-deps.sh`（只读，不改依赖），明细见 [evidence/dependency-audit.json](evidence/dependency-audit.json)。

- 前端 `npm audit`（125 个依赖）：0 个漏洞。
- 后端 `pip-audit`（锁文件 39 个包）：5 个包共 73 条公告，严重级别取自 OSV/GHSA。修复版本都要求 Python ≥ 3.10（Pillow 13 要求 ≥ 3.11），而本机运行时是 Python 3.9.6，这 5 个包已是支持 3.9 的最新版，没有兼容的补丁可升。升级要换 Python 运行时，本次未升级。

| 包（当前版本） | 公告数与级别 | 修复版本 | 本项目暴露面 |
| --- | --- | --- | --- |
| pillow 11.3.0 | 59（严重 5、高 36、中 18） | 13.0.0（Python ≥ 3.11） | 只打开仓库自带插画和字体，从不解码用户上传的图片（归档上传只收音频，按文件头识别后原样存盘），不经过有漏洞的解码路径 |
| starlette 0.49.3 | 5（高 2、中 2、低 1） | 1.3.1（≥ 3.10） | 报名链接和二维码用配置的站点地址，不信任 Host 头；不用 StaticFiles 和 HTTPEndpoint。**可达**：表单解析的资源上限问题，涉及归档上传和评委材料导入两个 multipart 端点 |
| python-multipart 0.0.20 | 6（高 3、中 1、低 2） | 0.0.31（≥ 3.10） | **可达**：上述两个上传端点先解析请求体再校验 token，构造的请求体可造成 DoS。缓解：服务只监听 127.0.0.1；不使用 `UPLOAD_DIR` |
| anyio 4.12.1 | 2（严重 1、中 1） | 4.14.2（≥ 3.10） | 不使用 `connect_tcp`、`TLSStream` 和进程池，不可达 |
| pytest 8.4.2 | 1（中） | 9.0.3（≥ 3.10） | 只用于测试，不进运行时 |

## 已知限制

- 24-01「策划案可执行」自动核验 9/9 通过，但可执行性需要老师人工判断；海报实际打样也还没做。
- 外部 SMTP 测试信箱和短信供应商都没有授权，这 2 项阻塞。补测命令是 `scripts/test-real.sh`。
- 后端 5 个依赖有安全公告，修复需要换到 Python 3.11+ 再升级 pillow ≥ 13.0.0、starlette ≥ 1.3.1（需同时升 FastAPI）、python-multipart ≥ 0.0.31、anyio ≥ 4.14.2、pytest ≥ 9.0.3，然后全量回归。在此之前只按本地演示方式运行（只监听 127.0.0.1），不要暴露到公网。
- 只实测了 SQLite。迁到 PostgreSQL 需要改 `DATABASE_URL`、为部分唯一索引补 `postgresql_where`、去掉 SQLite 专用连接设置，本次未实测。SQLite 串行写：机器负载很高时写锁排队可能超时，此时返回 503 `BUSY`，客户端可以重试。
- 海报插画只有两种素材（黎黄陂路街景、通用声波图），由模型或规则按活动地点选择；没有接入图像模型生成新插画。
- 5 张关键截图、评审视频和线上静态版都是本次去硬编码改动之前拍摄、录制和部署的：画面里策划案标「规则引擎」，小结的现场回顾是当时写死的「回到起点后…拼成一张声音地图」，建议标「系统建议」。现在这些位置分别由模型生成并标「AI 生成」，或显示只复述数字的「规则模板」。按用户决定这些都不重做，说明见 [evidence/README.md](evidence/README.md)。
- 线上版是只读静态副本，不能报名、不能生成，完整功能要本地运行。
- 评审视频录制脚本 `scripts/video/q24.mjs` 依赖一个未入库的录制工具包，单独跑不起来（见附录）。
- 和设计图的差异：设计图里的头像和真实地名是示意，实现用首字头像和虚构集合点。

### 有意不做

以下几项是刻意不做的，不是遗漏：

- **把报名人信息发给模型**：发往模型的只有活动设置和汇总数字；发送前扫描手机号、邮箱、身份证号，命中就返回 `PII_BLOCKED`，请求不发出。
- **让模型决定海报上的事实**：标题、日期、地点、费用和二维码按活动数据确定性排版，模型只给横幅标语和插画选择，且要过服务端校验。
- **采信模型自填的校验结果**：策划案的 `checks` 由服务端计算，模型自填的一律丢弃。
- **默认外发通知**：`.invalid`、`example.*` 等保留域名永远只进本地收件器；外部 SMTP 要显式设置 `SMTP_ALLOW_EXTERNAL=1`。
- **在线上版收报名**：报名按钮写「演示版不接收报名」并禁用，不收集、不存储、不发送任何信息。

## 鸣谢

- [马善政毛笔楷书 Ma Shan Zheng](https://github.com/googlefonts/mashanzheng)：本页横幅和预览卡的标题用字，SIL Open Font License 1.1。只在生成 README 配图时用，字体文件不进仓库。
- [思源黑体 Noto Sans SC](https://github.com/notofonts/noto-cjk)：界面、海报、小结 PDF 和本页配图用字，SIL Open Font License 1.1。
- [思源宋体 Noto Serif SC](https://github.com/notofonts/noto-cjk)：界面标题、海报和小结 PDF 用字，SIL Open Font License 1.1。
- FastAPI、SQLAlchemy、Alembic、Pillow、ReportLab、qrcode、aiosmtpd、React、Vite、three.js、Playwright、jsQR、pdf.js 等开源项目，见「依赖与许可」。
- 赛题交接包提供的设计参考图、Figma 原型和离线评审页（`docs/design/`、[figma-map.json](figma-map.json)、`docs/index.html`）；界面和海报插画由这些设计图裁切而来。
- SAIG 黑客松提供的大模型接口（qwen4-max）。

## 附录

### 原交接包与离线评审页

交接包里的离线评审页 `docs/index.html` 原样保留，它不是产品。它可以切图、下载样例、展开参考答案、记录和导出手工实测结果；不连接业务后端，不提供虚构测试成绩，记录只存在本地浏览器里。

- 打开方式：直接双击 `docs/index.html`；或运行 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs` 后打开 http://127.0.0.1:8080/ 。
- 校验文件、用例、连线和测试材料：`python3 tests/verify.py`。
- 评委用法：按 01–05 讲解，原型不可用时直接在页面切换图片；下载材料（[docs/kit.zip](docs/kit.zip)），用独立运行的产品现场操作，展开预期核对，记录通过、未通过或未测，导出本地 JSON。
- 测试素材：[虚构活动输入](docs/fixtures/event.json) · [20 条合成报名与签到](docs/fixtures/registrations.csv) · [重复、越界与满员样本](docs/fixtures/challenge.csv) · [复盘对照数据](docs/fixtures/expected.json) · [全量用例与预期](docs/fixtures/cases.json)。

### 设计交接（Figma）

[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-5) · [播放原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A5&node-id=105-52&starting-point-node-id=105%3A52&scaling=scale-down)。Figma 访问沿用原文件权限；没有权限也能看下面五张参考图和交互映射。设计图（`docs/design/01–05.png`）是 AI 生成的视觉参考，不是程序截图；真实运行截图在 `evidence/`。

[画框、尺寸与跳转关系 JSON](figma-map.json) 只包含本题节点。每行链接是控件、动作、目标；返回或关闭动作可以没有目标 ID。它只映射设计意图，业务逻辑以题面为准。

| 主画面 | Figma | 操作 |
| --- | --- | --- |
| [01 活动策划案](docs/design/01.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-52) | 核对主题、时间、分工与设备 |
| [02 宣传文案与活动海报](docs/design/02.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-53) | 查看文案和海报 |
| [03 手机报名表](docs/design/03.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-54) | 切到手机报名，检查用途告知 |
| [04 报名管理与自动提醒](docs/design/04.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-55) | 核对名额与两轮提醒 |
| [05 活动小结](docs/design/05.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-56) | 核算签到率和声音记录 |

### 动效（three.js）

- 运营端策划页和小结页的 Hero 右下角有一条「录音机电平 + 磁带声波」动效（three.js，2 个网格、2 次绘制，动画全在顶点着色器里；实测每帧 CPU 0.08–0.36 ms）。只占 Hero 文字栏右侧，不压标题、状态和按钮；宽度 ≤720px 时隐藏，也不下载 three.js。模块之间切换有 220 ms 淡入上移过渡。
- 公众手机报名页只用 CSS：录音机喇叭发出三圈波纹（只动透明度），不加载 three.js，不加 canvas，用途告知和同意勾选完整可见。
- `import('three')` 在进入视口且主线程空闲后才加载。WebGL 不可用（或只有软件渲染）时显示静态 SVG 帧；`prefers-reduced-motion` 时显示静态帧、不加载 three.js、关闭路由过渡；标签页隐藏或滚出视口时暂停；卸载时释放资源并 `forceContextLoss`；画布 `aria-hidden`、不拦截点击、不可聚焦，打印时隐藏。海报和小结 PDF 由服务端渲染，不含动效。
- 包体增量（`vite build`，raw / gzip）：入口 JS 302.58 → 303.39 kB / 98.24 → 98.59 kB，入口 CSS +1.54 / +0.41 kB；懒加载的 `three.module` 523.45 / 128.91 kB 和 `soundWaveScene` 6.11 / 2.57 kB 只在运营端满足上述条件时请求。
- 测试 `frontend/e2e/motion.spec.ts`；截图 `evidence/motion/`，如 [01-ops-plan-1440.png](evidence/motion/01-ops-plan-1440.png)、[05-ops-plan-fallback.png](evidence/motion/05-ops-plan-fallback.png)。

### 评审演示视频的录制

`scripts/video/q24.mjs` 录一支按评委评分表 7 段组织的演示视频（1920×1080 MP4 + 同名 `.srt`），输出到仓库根的 `提交视频/`（已忽略，不进 Git）：

```bash
cd scripts/video && npm ci && node q24.mjs --preview   # 系统语音预览
cd scripts/video && node q24.mjs                       # 豆包语音合成 3.0 配音（需要 .env 里的 VOLC_TTS_API_KEY）
```

脚本用 `scripts/start.sh video` 拉起隔离的 video 档，录完再停掉。录制用的是真实服务、真实 SAIG 模型和真实 Chrome 点击；旁白里的每个数字和状态都在录制时对照真实接口核对，不一致就中止，不出片。Git 段只展示本地 `git log`。配音先发 1 句短句探测再批量合成，按文本缓存在系统临时目录。录完自动生成讲稿 [docs/视频讲稿.md](docs/视频讲稿.md)。

录制工具包（`studio.mjs`、`tts.mjs`、`pages.mjs`、`slides.mjs`、`compose.swift`）来自另一个项目，按约定不提交到本公开仓库；没有工具包时这个脚本跑不起来。

### 文档索引

[题面与评分](BRIEF.md) · [评委手册](JUDGE.md) · [API 参考与错误码](docs/API.md) · [验收矩阵](docs/ACCEPTANCE.md) · [5 分钟演示稿](docs/DEMO-SCRIPT.md) · [测试证据与截图](evidence/README.md) · [本题开发任务书](CLAUDE.md) · [四项目总调度提示词](COORDINATOR.md)
