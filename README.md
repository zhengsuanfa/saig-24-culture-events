# 听见黎黄陂路 · 文化活动策划和报名助手

**SAIG #24　/　T04 文化创意与内容**　·　江岸区墨以文化

[仓库内评委手册](https://github.com/zhengsuanfa/saig-24-culture-events/blob/main/JUDGE.md)　·　[题目及评分](BRIEF.md)　·　[下载实测材料](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/kit.zip)　·　[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-5)　·　[播放原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A5&node-id=105-52&starting-point-node-id=105%3A52&scaling=scale-down)

以「听见黎黄陂路」为例，检查活动策划、宣传海报、手机报名、自动提醒和活动小结能否用同一批数据串起来。

本分支 `feat/saig-24` 在设计交接包之上实现了**可在本地运行的完整产品**：React + TypeScript 运营端与公众手机报名页、FastAPI 后端、SQLite 数据库与迁移、通知 worker、本地 SMTP 收件器/短信沙箱、应用内评委页 `/judge`，以及分层测试。交接包里的离线评审页 `docs/index.html` 原样保留，它不是产品。设计图（docs/design/01–05.png）为 AI 生成的视觉参考，不是程序截图；真实运行截图另存 `evidence/`。

## 本地运行（已开发版本）

前置：macOS/Linux，Python 3.9+，Node.js 20+（含 npm），可选 Google Chrome（浏览器端到端测试用；没有则 `cd frontend && npx playwright install chromium`）。不需要 Docker、不需要任何付费服务。

```bash
scripts/init.sh
```

一次初始化：建 `backend/.venv` 并按锁文件安装依赖，下载并校验 OFL 中文字体，`npm ci`，生成 `.env`（随机组织者密码，只写入 .env 不打印），迁移数据库并写入种子。

```bash
scripts/start.sh
```

启动 dev：本地收件器（SMTP 7240 / 网页 7241）、API 8124、worker、前端 5124；进程号写在 `.run/dev/`。

```bash
scripts/stop.sh
```

```bash
scripts/reset-demo.sh
```

只删除评委演示/沙箱空间（组织者正式数据不动）。评委页里的「重置本次演示」只清当前演示空间。

| 入口 | 地址 |
| --- | --- |
| 运营端（组织者登录，账号 `linqing`，密码见 `.env` 的 `ORGANIZER_PASSWORD`） | http://127.0.0.1:5124/ |
| 公众手机报名页 | http://127.0.0.1:5124/events/<slug>/register（运营端「报名链接」或评委页「测试报名」给出） |
| 评委页 | http://127.0.0.1:5124/judge |
| 健康 / 就绪 | http://127.0.0.1:8124/api/v1/health · http://127.0.0.1:8124/api/v1/ready |
| OpenAPI | http://127.0.0.1:8124/api/v1/openapi.json · 交互文档 http://127.0.0.1:8124/api/docs |
| 本地信箱（本地收件器，不是外部提供商） | http://127.0.0.1:7241/ |

### 测试

```bash
scripts/test-all.sh
```

单命令全量：静态交接检查 → 后端 pytest（单元 / 真实数据库集成 / API 契约 / 随机种子盲测，使用临时数据目录与 7244/7245 收件器）→ 以 test 配置启动隔离栈（9124/6124/7242/7243，`.data/test`）→ 8 道评委用例经真实 HTTP 实跑 → 实时栈时钟回归（先造 27 个未到期演示空间积压，再推进时钟，只经 HTTP 观察真实 worker 把 20 封行前提醒投进本地信箱、活动结束后跳过、保留期满清理）→ Playwright 浏览器端到端（真实点击、填写、下载并解析 PNG 二维码与 PDF 文字）→ 停止测试栈 → 汇总到 `evidence/test-summary.json`。

开发栈上也可以随时复核评委演示的时钟链路（真实 worker，不直接调投递函数）：

```bash
backend/.venv/bin/python scripts/live_clock_check.py --base http://127.0.0.1:8124
```

```bash
scripts/test-real.sh
```

真实外部服务补测（**会产生模型调用费用**，需开发栈在运行）：SAIG 连通、两个新主题的模型策划案与文案（服务端黑盒 + Playwright 浏览器真实链路），打印本次调用次数与 tokens；外部 SMTP 测试收件箱、短信沙箱未授权时逐项输出 BLOCKED 与所需变量，不会伪造结果。

```bash
scripts/reset-demo.sh test --wipe
```

清除隔离测试数据目录 `.data/test`（只允许 test 配置）。

### 技术选型

- 前端 React 19 + TypeScript + Vite；后端 Python FastAPI（OpenAPI 自动生成）+ SQLAlchemy 2 + Alembic 迁移。
- 数据库选 SQLite（WAL，每个事务 `BEGIN IMMEDIATE` 串行写）：本题是单机本地交付，免安装、可整目录隔离 dev/test/pytest；名额用条件更新 `seats_taken < capacity` 在事务内预留，有效报名唯一性由部分唯一索引保证，50 并发抢 1 席已实测。迁到 PostgreSQL 需改 `DATABASE_URL`、为部分唯一索引补 `postgresql_where` 并去掉 SQLite 专用连接设置；本次未实测 PostgreSQL。
- 通知：事务内写 outbox，独立 worker 进程按可注入时钟到期投递，租约 + 指数退避 + 死信 + 按 Message-ID 对账，重启后继续。
- 海报：同一份版面描述分别由 Pillow 出 PNG、ReportLab 出矢量 PDF；发布前检查字形覆盖与安全边距，二维码由服务端解码核对。

### 外部服务

| 能力 | 当前实现 | 状态标识 | 环境变量 | 真实联调方式 |
| --- | --- | --- | --- | --- |
| 策划案 / 文案：模型生成 | SAIG 模型网关（OpenAI 兼容，已授权，默认 `qwen4-max`）：JSON 模式 + 服务端结构与一致性校验 + 有上限的多轮修复，详见下节 | /ready、/judge、生成对话框：「真实可用 / 未配置 / 上游故障」；版本与文案标「模型生成 · 模型名」「AI 生成」 | `SAIG_BASE_URL` `SAIG_API_KEY` `SAIG_MODEL`（可选 `SAIG_VISION_MODEL` 等） | `scripts/test-real.sh`（会产生调用费用） |
| 策划案 / 文案：规则引擎（降级） | 离线规则引擎：按名额、设备、时段、预算推导分组、节点、设备、预算、预案；文案按模板拼装；与模型输出走同一校验 | 标「规则引擎（离线，非大模型）」；模型失败后显式降级时标「规则引擎（模型失败后降级）」 | — | — |
| 邮件通知 | 项目内本地 SMTP 收件器（aiosmtpd），提供 250 接受与回执拉取 | 「本地收件器（沙箱）」 | `SMTP_MODE=local-sink` `SMTP_HOST` `SMTP_PORT` `MAILBOX_API` | 外部测试信箱需授权：`SMTP_MODE=external` `SMTP_ALLOW_EXTERNAL=1` + `REAL_TEST_INBOX`；`.invalid`/`example.*` 等保留域名永远只进本地 |
| 短信通知 | 本地短信沙箱（收件器的 /api/sms） | 「短信沙箱，非真实手机送达」 | — | 无短信供应商授权，未接入 |

### SAIG 大模型接入

**调用链**：浏览器只调本应用后端（`/api/v1`）→ 后端统一模型服务 `backend/app/services/llm.py` → SAIG 网关 `/chat/completions`。密钥只在服务端读取（`.env`，git 忽略；环境变量为空时 `scripts/env.sh` 静默尝试本机钥匙串，失败即「未配置」），不进前端、日志、截图、报告或提交。

**统一模型服务**（所有调用都经过它）：

- 配置集中在 `backend/app/config.py`；支持自定义 system prompt 与多轮 `messages`；需要图片理解时传 `images=`，自动改用 `SAIG_VISION_MODEL`（未配置则明确报 `UNCONFIGURED`，本题当前没有用到图片理解）。
- 超时 `SAIG_TIMEOUT`（连接 `SAIG_CONNECT_TIMEOUT`）、进程内并发上限 `SAIG_MAX_CONCURRENCY`、跨进程限流 `SAIG_RATE_PER_MIN`（按 `llm_calls` 表计数）、演示空间额度 `DEMO_LLM_QUOTA`。
- 状态探测（`GET /models`，不耗 token）：超时 `SAIG_PROBE_TIMEOUT`，成功结果复用 `SAIG_PROBE_TTL_OK` 秒，失败结果只复用 `SAIG_PROBE_TTL_FAIL` 秒。网关偶发一次超时后，几十秒内会重新探测，不会把「上游故障」挂上好几分钟。
- 错误分类：401/403 → `UPSTREAM_AUTH`，**不重试**；429 → 按 Retry-After / 指数退避重试；5xx、超时、连接失败 → 退避重试；其他 4xx → `UPSTREAM_REJECTED` 不重试；重试上限 `SAIG_MAX_RETRIES`。
- 每次 HTTP 尝试写一行 `llm_calls`：用途、模型、结果分类、HTTP 状态、我方 requestId（同时作为 `X-Request-ID` 发给网关）、网关 request id、耗时、prompt/completion tokens；**不存提示词和回复正文，不存密钥**。日志同样只有这些字段。
- 结构化输出：实测该网关 `response_format: json_object` 返回干净 JSON，`json_schema` 被接受但不强制（会回代码块和解释文字），因此用 JSON 模式 + 服务端 pydantic 结构校验 + 业务一致性校验；不通过就把问题清单作为下一轮对话发回模型修复，最多 `SAIG_MAX_REPAIRS` 次；输出被 `max_tokens` 截断时识别 `finish_reason=length`，不回传残缺正文，要求精简重出。仍不通过 → 任务失败 `LLM_INVALID_OUTPUT`，不保存任何结果；只有用户勾选「模型失败时改用规则引擎」才降级，并在版本上标注原因。
- 红线：发往模型的只有活动设置（标题、主题、日期、地点、费用、名额、预算、设备、负责人名单）；发送前扫描手机号/邮箱/身份证号，命中即 `PII_BLOCKED` 拦截。报名人信息从不进入任何提示词（有测试逐条核对 20 条报名的称呼与联系方式）。

**本题怎么用**：

- 策划案：`POST /events/{id}/plan {"engine":"llm"}`。模型必须回显 `facts`（日期、起止时间、地点、费用、名额）并与活动设置逐项比对；负责人只能来自名单；分组覆盖名额、节点按时间且落在时段内、签到节点等于签到时间、预算不超上限、雨天与安全预案非空、概要里的日期/名额/费用与设置一致。`checks` 由服务端计算，不采信模型自填。生成后可编辑、另存版本、恢复旧版、复制为新题。
- 宣传文案：`POST /events/{id}/copy`。公众号与朋友圈两段都必须原样包含日期、开始时间、地点、名额、费用和报名链接，不得出现联系方式、不得与费用/日期矛盾，公众号须有用途告知；改期后旧文案不再一致，重新生成素材时自动换回规则模板并标注来源。
- 海报：仍由服务端确定性排版（标题、日期、二维码不交给模型）；底图使用本仓库设计交接图裁切的插画，本次**未**接入图像模型生成底图。
- 连通测试：生成对话框与 /judge 状态卡上的「真实连通测试」→ `POST /llm/ping`，提示词「只回复 SAIG OK」。

**切换模型**：修改服务端 `.env` 的 `SAIG_MODEL`（网关 `/models` 当前列出 qwen4-max、qwen3.8-max、deepseek-v4-pro、glm-5.4、kimi-k3.1-pro 等），重启后端与 worker（`scripts/stop.sh && scripts/start.sh`）；/ready 会用 `/models`（不耗 token）核对模型名是否存在，不存在显示「上游故障」。

**线上环境变量（只写名）**：`SAIG_BASE_URL` `SAIG_API_KEY` `SAIG_MODEL`，可选 `SAIG_VISION_MODEL` `SAIG_TIMEOUT` `SAIG_CONNECT_TIMEOUT` `SAIG_MAX_CONCURRENCY` `SAIG_MAX_RETRIES` `SAIG_MAX_REPAIRS` `SAIG_RATE_PER_MIN` `SAIG_MAX_TOKENS` `SAIG_PROBE_TIMEOUT` `SAIG_PROBE_TTL_OK` `SAIG_PROBE_TTL_FAIL` `DEMO_LLM_QUOTA`。

**测试分层**：`scripts/test-all.sh` 的测试配置强制清空 `SAIG_*`，默认全量测试**不调用付费接口**；模型服务的分类、重试、修复、截断、降级、红线由 `backend/tests/test_llm.py` 用仅测试环境注入的本地假网关（`httpx.MockTransport`）覆盖。真实联调只在 `scripts/test-real.sh`（开发栈），结果见下方与 [evidence/saig-real/](evidence/saig-real/)。

**真实联调结果（2026-12-19，开发栈，模型 qwen4-max，`scripts/test-real.sh`）**：

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 兼容性探测 | `GET /models` 200，列出 17 个模型；`response_format: json_object` 返回干净 JSON；`json_schema` 被接受但不强制（回代码块 + 说明文字）→ 采用 JSON 模式 + 服务端校验 | 本节「结构化输出」 |
| 「只回复 SAIG OK」（服务端） | 回复 `SAIG OK`，2032 ms，tokens 63+20，requestId `llmreq_fe86472a86a54bbf` | `evidence/saig-real/api-run.json` |
| 「只回复 SAIG OK」（浏览器 → 本应用后端 → SAIG） | 回复 `SAIG OK`，2102 ms，tokens 63+20，requestId `llmreq_b35cc27c9a084a71` | `evidence/saig-real/01-ping-saig-ok.png` |
| 新主题策划案（服务端）：京汉铁路记忆·二七纪念馆亲子拓印工作坊（2027-01-09，二七纪念馆，¥20，16 人，预算 ¥1200） | 模型生成 · qwen4-max；1 次调用，725+4435 tokens，46.5 s；修复 0 次；9 项校验全部通过；预算合计 ¥868；负责人 周晴/程一帆/马骁 | `evidence/saig-real/api-run.json` |
| 新主题文案（服务端） | 模型生成；1 次调用，405+1641 tokens，18.2 s；时间/地点/费用/名额/报名链接逐项核对通过 | 同上 |
| 新主题全链路（浏览器）：江岸老照片里的“汉口之夏”·一元街社区夜话会（2027-01-16，一元街社区文化活动室，免费，20 人，预算 ¥800） | 生成（1 次调用，730+3444 tokens，10/10 校验，预算 ¥605）→ 编辑概要 → 另存第 2 版（历史含「模型生成」）→ 发布 → 海报 PNG/PDF（二维码解码为报名页，PDF 含两行标题）→ 模型文案（1 次调用，426+1479 tokens）→ 456×864 手机扫码报名 → 回执、剩余 19；全程 57 s，浏览器报错 0 | `evidence/saig-real/02…05-*.png`、`poster.png/pdf`、`browser-run.json` |
| 外部 SMTP 收件箱 / 短信沙箱 | **阻塞（未授权）**，未改变 | `evidence/real-services.json` |

每跑一次完整的 `scripts/test-real.sh` 约 6 次模型调用、约 2.4k prompt + 11k completion tokens。真实联调中发现并已修复（均有回归测试）：① 首轮 `max_tokens=4000` 截断导致策划案 3 次都不完整 → 识别 `finish_reason=length`、精简提示、上限改为 8000；② 模型自填 `checks` 字段导致 2 次无效修复 → 校验器丢弃模型自填的 `checks`；③ 21 字新主题标题单行排不下，海报安全边距检查失败 → 标题按分隔符自动分两行，仍排不下则明确报错，素材页显示失败原因，不再一直显示「重新生成中」。含调试在内近 24 小时累计 23 次调用、21,420 + 46,027 tokens。

**本次接入改动的文件**：`backend/app/services/llm.py`（重写为统一模型服务）、`backend/app/services/planner.py`（一致性校验、模型校验器）、`backend/app/services/materials.py`（文案校验、来源标注）、`backend/app/services/jobs.py`（模型策划/文案任务、降级、长租约）、`backend/app/services/render.py`（长标题两行排版）、`backend/app/routers/{events,system}.py`（`/copy`、`/llm/status`、`/llm/ping`）、`backend/app/{config,models,schemas,errors}.py`、迁移 `backend/migrations/versions/0002_llm_calls.py`、`backend/tests/test_llm.py`、`frontend/src/components/Llm.tsx`、`frontend/src/styles/llm.css`、`frontend/src/pages/ops/{PlanParts,PlanPage,MaterialsPage}.tsx`、`frontend/src/pages/judge/JudgePage.tsx`、`frontend/src/api/{client,types}.ts`、`frontend/e2e-real/saig-real.spec.ts`、`frontend/playwright.real.config.ts`、`scripts/{env.sh,test-real.sh,real_services.py}`、`.env.example`、`docs/API.md`。

### 动效（three.js）

- 运营端策划页与小结页的 Hero 右下角：一条安静的「录音机电平 + 磁带声波」带（three.js，2 个网格、2 次绘制，动画全部在顶点着色器内；实测每帧 CPU 0.08–0.36 ms）。只占 Hero 文字栏右侧，不压标题、状态和按钮；≤720px 隐藏且不下载 three.js。模块之间（策划 / 素材 / 报名 / 签到 / 小结）切换有 220 ms 淡入上移过渡。
- 公众手机报名页只用 CSS：录音机喇叭发出三圈波纹（仅动画透明度），不加载 three.js、不加 canvas，不影响首屏和提交；用途告知与同意勾选完整可见。
- `import('three')` 按需动态加载（进入视口且主线程空闲后）；WebGL 不可用（或只有软件渲染）→ 静态 SVG 帧（`data-motion="static"`）；`prefers-reduced-motion` → 静态帧、不加载 three.js、无 rAF、关闭路由过渡；标签页隐藏或滚出视口时暂停渲染；卸载时释放几何体、材质、渲染器并 `forceContextLoss`；画布 `aria-hidden`、`pointer-events:none`、不可聚焦，打印时隐藏；海报 PNG/PDF 与小结 PDF 由服务端渲染，不含任何动效。
- 包体增量（`vite build`，raw / gzip）：入口 JS 302.58 → 303.39 kB / 98.24 → 98.59 kB（动效 hook 约 +0.81 / +0.34 kB），入口 CSS +1.54 / +0.41 kB；新增懒加载 `three.module` 523.45 / 128.91 kB 与 `soundWaveScene` 6.11 / 2.57 kB，只在运营端满足上述条件时请求。
- 测试：`frontend/e2e/motion.spec.ts`（WebGL 强制不可用的降级、reduced-motion、遮挡与点击穿透、暂停、路由往返无上下文泄漏、DPR 上限、报名页 456/320 宽度下同意告知可见）；截图见 [evidence/motion/](evidence/motion/)。

### 依赖与许可

- 后端（`backend/requirements.lock.txt`，PyPI）：FastAPI、Uvicorn、SQLAlchemy、Alembic、Pydantic、httpx、aiosmtpd、python-multipart（MIT/BSD/Apache-2.0）；Pillow（MIT-CMU）、qrcode（BSD）、ReportLab 4.x（BSD）、pypdf（BSD）、fontTools（MIT）、opencv-python-headless（Apache-2.0，用于服务端二维码解码核对）、pytest（MIT）。
- 前端（`frontend/package-lock.json`，npm）：React、React DOM、React Router（MIT）、three.js 0.187.0（MIT，仅运营端动效，按需动态加载）、Vite、TypeScript（MIT/Apache-2.0）、@types/three（MIT，开发期类型）、@fontsource/noto-serif-sc 与 noto-sans-sc（字体 SIL OFL 1.1）；测试：@playwright/test（Apache-2.0）、jsQR（Apache-2.0）、pngjs（MIT）、pdfjs-dist（Apache-2.0）。
- 海报/小结字体：Noto Serif SC、Noto Sans SC（Google Fonts，SIL OFL 1.1，可商用），`scripts/fetch_fonts.py` 按 sha256 校验下载并静态化到 `backend/assets/fonts/`（TTF 不入库，许可证 `OFL.txt` 入库）。
- 插画：裁切自本仓库设计交接图 `docs/design/*.png`（项目自有视觉参考），用于界面与海报底图。

### 依赖安全审计与风险（2026-12-19）

复测命令（只读，不改依赖）：`scripts/audit-deps.sh`；结果明细：[evidence/dependency-audit.json](evidence/dependency-audit.json)。

- 前端 `npm audit`（125 个依赖）：**0** 个漏洞。
- 后端 `pip-audit`（锁文件 39 个包）：5 个包共 73 条公告。严重级别取自 OSV/GHSA。修复版本都要求 Python ≥ 3.10（Pillow 13 要求 ≥ 3.11），本机运行时是 Python 3.9.6，而这 5 个包已经是支持 3.9 的最新版，**没有兼容的补丁或小版本可升**。升级要换 Python 运行时，属于破坏性升级，本次**未升级**。

| 包（当前版本） | 公告数与级别 | 修复版本 | 本项目暴露面 |
| --- | --- | --- | --- |
| pillow 11.3.0 | 59（严重 5、高 36、中 18） | 13.0.0（Python ≥ 3.11） | 只打开仓库自带插画和字体，**从不解码用户上传的图片**（归档上传只收音频，按文件头识别后原样存盘）。漏洞集中在解码不可信的 PSD/TIFF/GIF/JPEG2000/FPX/EPS/PDF、PCF/BDF 字体和极端坐标，本项目不经过这些路径 |
| starlette 0.49.3 | 5（高 2、中 2、低 1） | 1.3.1（≥ 3.10） | `request.url` 只用于日志路径；报名链接与二维码用配置的站点地址，不信任 Host 头；不用 StaticFiles 和 HTTPEndpoint。**可达**：表单解析的资源上限问题，涉及归档上传和评委材料导入两个 multipart 端点 |
| python-multipart 0.0.20 | 6（高 3、中 1、低 2） | 0.0.31（≥ 3.10） | **可达**：上述两个上传端点先解析请求体、后校验 token，构造的请求体可造成 DoS。缓解：服务只监听 127.0.0.1；不使用 `UPLOAD_DIR`，路径穿越不适用 |
| anyio 4.12.1 | 2（严重 1、中 1） | 4.14.2（≥ 3.10） | 不使用 anyio 的 `connect_tcp` / `TLSStream` 和进程池（httpx 走同步客户端，SMTP 用 smtplib），SAIG 域名为 ASCII，不可达 |
| pytest 8.4.2 | 1（中） | 9.0.3（≥ 3.10） | 仅用于测试，不进运行时 |

上线前须改用 Python 3.11+，再升级到 pillow ≥ 13.0.0、starlette ≥ 1.3.1（需同时升 FastAPI）、python-multipart ≥ 0.0.31、anyio ≥ 4.14.2、pytest ≥ 9.0.3，然后全量回归。在此之前只按本地演示的方式运行（只监听 127.0.0.1），不要暴露到公网。

### 评审演示视频

`scripts/video/q24.mjs` 录一支按评委评分表 7 段组织的演示视频（1920×1080 MP4 + 同名 `.srt`，输出到仓库根的 `提交视频/`，该目录已忽略、不进 git）：

```bash
cd scripts/video && npm ci && node q24.mjs --preview   # 系统语音预览
cd scripts/video && node q24.mjs                       # 豆包语音合成 3.0 配音（需要 .env 里的 VOLC_TTS_API_KEY）
```

脚本自己用 `scripts/start.sh video` 拉起隔离的 video 档（前端 6144、API 9144、本地收件器 7248/7249、数据在 `.data/video`），录完再停掉。录制时用的都是真实服务、真实 SAIG 模型和真实 Chrome 点击。旁白里讲到的每个数字和状态，都在录制时对照真实接口核对，不一致就中止，不出片。

Git 段只展示本地 `git log`，不打开 GitHub 网页。配音用豆包语音合成 3.0（服务端读 `.env` 的 `VOLC_TTS_API_KEY`，产品代码不读），先发 1 句短句探测再批量合成，按文本缓存在系统临时目录。录完自动生成讲稿 [docs/视频讲稿.md](docs/视频讲稿.md)。

录制工具包（`studio.mjs`、`tts.mjs`、`pages.mjs`、`slides.mjs`、`compose.swift`）来自本机另一个项目，按约定不提交到本公开仓库；本仓库只有本题的录制脚本 `scripts/video/q24.mjs`。没有工具包时，这个脚本跑不起来。

### 线上静态演示版（Netlify，只读）

`VITE_STATIC_DEMO=1` 构建出一份没有后端的只读副本，已部署在 https://saig-24-culture-events.netlify.app （2026-12-19，部署 6b2640f2513920f776c8680a；线上验收 13/13，见 [evidence/deploy/](evidence/deploy/)）。每页顶部都有固定横幅：「线上为静态演示版：数据为预置演示数据，不调用模型，完整功能需本地运行（见 README）」。

- 数据来源：`scripts/static-demo/export.mjs` 在本地隔离的 `snapshot` 档（6154/9154/7250-7251，`.data/snapshot`，不读 `.env`，不接模型）里建一个虚构演示空间，经真实 worker 推进提醒、签到和小结，再用 Chrome 打开各页面，把前端实际发出的 GET 结果原样录下，存到 `.data/static-demo/`（不提交）。快照只去掉令牌和本地地址，不手写数据。海报二维码编码的是线上演示报名页地址。
- 线上能看：活动列表、策划案（标注「规则引擎（离线，非大模型）」）、版本历史、雨天与安全预案、宣传文案、海报预览，以及海报 PNG/PDF 和二维码下载；脱敏报名名单与统计、签到、活动小结与小结 PDF、公开报名页（456 宽）、评委专页（题目、评分表、红线、用例清单）、下载测试材料。
- 只有本地能用：生成策划案和文案（模型或规则）、编辑保存、发布、提交报名（按钮写「演示版不接收报名」并禁用，不收集、不存储、不发送任何信息）、取消和签到操作、演示时钟、提醒投递、本地信箱、导出 CSV、导出策划案或小结 PDF、评委用例实测。线上点这些操作，都会提示「线上为静态演示版，…不可用，请本地运行（见 README）」，不会假装成功。
- 构建：`bash scripts/static-demo/build.sh`。依次导出快照、构建 `frontend/.dist-static`，写入 `_redirects`（SPA 回退）和 `_headers`，最后扫描：`.env` 的值、127.0.0.1/localhost、模型网关地址、非测试邮箱和手机号，命中数都必须为 0。
- 上传：只上传本地已构建好的目录，不在 Netlify 上构建，不设置环境变量，不建 Functions，也不关联 GitHub：`netlify deploy --prod --dir frontend/.dist-static --site <站点 ID>`。
- 线上验收：`node scripts/static-demo/verify-online.mjs`。用系统 Chrome 在 1440 和 456 两种宽度下检查：横幅、控制台报错、对本地或模型网关的请求、报名按钮、写操作提示，并解码海报二维码。截图和结果写到 `evidence/deploy/`。
- 默认构建、开发环境和 `scripts/test-all.sh` 不受影响：静态分支只在 `VITE_STATIC_DEMO=1` 时编译进去。

### 文档

[API 参考与错误码](docs/API.md) · [验收矩阵](docs/ACCEPTANCE.md) · [5 分钟演示稿](docs/DEMO-SCRIPT.md) · [测试证据与截图](evidence/)

## 原交接包

原交接包评委页可切图、下载样例、展开参考答案、记录与导出手工实测结果；它不连接业务后端，不提供虚构测试成绩。Figma 访问沿用原文件权限；没有权限也能查看这五张参考图及交互映射。

## 评委使用

1. 下载仓库、解压并打开 docs/index.html，或阅读上方评委手册，按 01–05 讲解，原型不可用时直接在页面切换图片。
2. 下载材料，用独立运行的待测产品现场操作。展开预期核对，记录通过、未通过或未测，导出本地 JSON。
3. 活动、时间和人员均为虚构。基础名单的 .invalid 邮箱仅用于隔离环境；不得向真实用户发送。历史日期通过测试时钟重放，不修改系统时钟。

## 设计交接

[画框、尺寸与跳转关系 JSON](figma-map.json) 仅包含本题节点。每行链接为控件、动作、目标；返回或关闭动作可无目标 ID。仅映射设计意图，业务逻辑以题面为准。

| 主画面 | Figma | 操作 |
| --- | --- | --- |
| [01 活动策划案](docs/design/01.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-52) | 核对主题、时间、分工与设备 |
| [02 宣传文案与活动海报](docs/design/02.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-53) | 查看文案和海报 |
| [03 手机报名表](docs/design/03.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-54) | 切到手机报名，检查用途告知 |
| [04 报名管理与自动提醒](docs/design/04.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-55) | 核对名额与两轮提醒 |
| [05 活动小结](docs/design/05.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-56) | 核算签到率和声音记录 |

## 本地预览和校验

用 Python 3 运行 `python3 tests/verify.py` 校验文件、用例、连线与测试材料；再运行 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`，打开 http://127.0.0.1:8080/ 。也可以直接打开 docs/index.html。页面不收集评审数据，记录存在本地浏览器中。

公开仓库请勿提交环境密钥、真实报名记录、私有文档或评委上传的样本。测试样例仅作演示。

## 开发入口

[本题 Claude 独立任务](CLAUDE.md) · [四项目总调度提示词](COORDINATOR.md)
