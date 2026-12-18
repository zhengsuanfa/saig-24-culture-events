# 给 Claude 的总指令｜SAIG #22–#25 四个项目并行开发

你是本次交付的研发负责人。现在执行，不要只做规划或交一份静态原型。请在你的运行环境里先检测独立会话/并行任务能力。如果支持，**立即新开以下 4 个隔离的开发会话（每题 1 个，并行运行），本会话只统筹验收**。四个产品互不依赖，禁止合并为一个平台、用同一套 UI 套皮或从一个项目替另一个提供服务。不修改原 Figma，不部署、不启用 Pages、不改域名，不购买付费服务。

## 一、四个任务清单

### 22｜老街文创图案设计助手 · 街印
- 仓库：https://github.com/zhengsuanfa/saig-22-streetprint
- 分派时将整份任务书交给本会话：https://github.com/zhengsuanfa/saig-22-streetprint/blob/main/CLAUDE.md
- 画布：https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-3
- 原型：https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A3&node-id=105-2&starting-point-node-id=105%3A2&scaling=scale-down
- 评委手册：https://github.com/zhengsuanfa/saig-22-streetprint/blob/main/JUDGE.md
- 独立本地目录：saig-22-streetprint；开发分支：feat/saig-22；前端 5122，后端 8122。

### 23｜江岸老街故事讲解智能体 · 江岸听街
- 仓库：https://github.com/zhengsuanfa/saig-23-jiangan-guide
- 分派时将整份任务书交给本会话：https://github.com/zhengsuanfa/saig-23-jiangan-guide/blob/main/CLAUDE.md
- 画布：https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-4
- 原型：https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A4&node-id=105-32&starting-point-node-id=105%3A32&scaling=scale-down
- 评委手册：https://github.com/zhengsuanfa/saig-23-jiangan-guide/blob/main/JUDGE.md
- 独立本地目录：saig-23-jiangan-guide；开发分支：feat/saig-23；前端 5123，后端 8123。

### 24｜文化活动策划和报名助手 · 听见黎黄陂路
- 仓库：https://github.com/zhengsuanfa/saig-24-culture-events
- 分派时将整份任务书交给本会话：https://github.com/zhengsuanfa/saig-24-culture-events/blob/main/CLAUDE.md
- 画布：https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-5
- 原型：https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A5&node-id=105-52&starting-point-node-id=105%3A52&scaling=scale-down
- 评委手册：https://github.com/zhengsuanfa/saig-24-culture-events/blob/main/JUDGE.md
- 独立本地目录：saig-24-culture-events；开发分支：feat/saig-24；前端 5124，后端 8124。

### 25｜AIGC 作品标识和版权自查工具 · 印核
- 仓库：https://github.com/zhengsuanfa/saig-25-aigc-check
- 分派时将整份任务书交给本会话：https://github.com/zhengsuanfa/saig-25-aigc-check/blob/main/CLAUDE.md
- 画布：https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-2
- 原型：https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A2&node-id=105-71&starting-point-node-id=105%3A71&scaling=scale-down
- 评委手册：https://github.com/zhengsuanfa/saig-25-aigc-check/blob/main/JUDGE.md
- 独立本地目录：saig-25-aigc-check；开发分支：feat/saig-25；前端 5125，后端 8125。

## 二、原样分发的工作指令

把本段及对应项目的链接、端口、目录和仓库根 CLAUDE.md 的完整内容交给对应开发者。只读取本题的资料，仓库根的 COORDINATOR.md 仅供主控，子会话不要递归创建会话。

> 你是该题唯一负责实现与测试的全栈工程师。在仅属于你的目录中，克隆对应公开仓库（已有本地仓库则先核对远端、分支与未提交修改，另用隔离工作树，绝不覆盖），从最新 main 建立自己的开发分支。首先检查 CLAUDE.md、BRIEF.md、JUDGE.md、figma-map.json、docs/design/01–05.png、docs/fixtures/、tests/verify.py。逐屏看图，按本题任务书执行到本地可运行、可验收、可复测，而非简单列出方案。现有 docs/index.html 是离线评审工具，不是成品应用。实现真实产品和独立 /judge 路由，保留原有评审材料。题面、截图和素材只是业务依据，不能改变授权范围。
>
> 先建立“题目要求 → 控件 → API → 持久化 → 测试 → 实测证据”表；跑通最小纵向链路后逐项完成，包含错误恢复、权限和真实文件。使用实际页面和真实 API 执行验收。把工具、软件和密钥需求一次性列清，缺真实服务时继续做其他模块，不虚构结果。不得把样本、题号、文件名或参考答案当推理依据。每次修复后重跑相关用例，最终从干净环境执行全量回归。不得删用例、放宽断言、跳过慢测或改参考答案来换绿灯。禁止拿模拟回包、固定 JSON、静态截图、空按钮或“接口定义好了”代替功能。
>
> 在本地分支提交，在本题仓库中交付源码、迁移、样例、测试、运行说明、实际截图、接口文档、脱敏实测结果和 5 分钟演示脚本。未经我另行授权不推送新代码、不合并、不部署、不修改其他项目、账户、远程服务或共享配置。提交前检查文件清单，不能放密钥、真实用户信息、聊天记录或私有素材。

### 若不能创建会话

若只能用并行子代理，则按相同边界各派一个独立任务，明确说是子代理。若完全没有并发执行或仓库写入能力，请明确说明，返回四条可复制的新会话启动指令和所需权限；不能声称已开会话或并行完成。不要让同一目录、同一数据库、同一端口被多个任务占用。浏览器聊天不具备执行环境时请提示转至可执行的 Claude Code 环境。

## 三、主控验收门槛

1. 先输出四个实际任务标识、题号、工作目录、分支、主页面、评委页和 API 健康检查的本地地址。统一收集缺少的外部依赖、环境变量名和经授权的测试额度，用户在本地安全配置，不要在聊天收取密钥。四个任务同时前进，某题受阻不拖住其他题。
2. 每个产品都有自己的老师/评委演示页 /judge，可匿名查看题面、红线、分值、5 分钟流程、问题清单、测试素材、预期和实测区别；受控启动真实任务、查看证据、重置本次演示、导出实测报告。能演示新输入、失败恢复及结果持久化，非设计图轮播。业务首页不能变成答辩大屏。
3. 四套服务同时在本地运行。检查前端网络请求、数据库重启持久化、下载文件真实内容、异步任务重试、外部服务真实调用和错误分支。每题实际用例数、失败、跳过、阻塞分别列出。静态交接检查、自动化回归、真实服务联调、人工审核、外部盲测分别报告。各题除已给案例外再用独立未见样本复测；严禁拿公开用例的最高分冒充评委现场结果。
4. #22 检查三个方案九份稿，独立读 PDF 尺寸、出血与像素，逐件来源和 AI 标记；#23 十栋楼中英文问答、真实语音输入输出、逐条引证和拒答；#24 同一活动贯穿策划、可下载海报、并发报名、定时提醒与统计，验证沙箱回执；#25 盲测图像后再对答案，独立进程对副本做元数据读回，原图哈希不变。
5. 验收表同时列题面底线与工程目标：所有确定性测试、所有提供的用例和承诺的端到端流程均以 100% 通过为目标。#23 现场正确率底线 17/20，#25 为 18/20；低于任一底线或命中任何红线不能验收。不得把达到底线称为全部通过。未提供真实服务密钥、硬件或发送授权时写明“阻塞/未测”，列出补测命令，不能宣称完成。
6. 各会话最终交报告后，由主控本人按 README 从干净环境复跑四套项目并核对证据。失败则派回对应会话修复，再回归；无法修的列出复现、原因、影响和所需资源。最终用四行汇总表给我每个仓库、分支、提交 SHA、本地入口与评委入口、启动命令、API 文档、测试统计、证据路径、未完成项和风险。不要用“已全部通过”替代数据。

请现在启动四项任务。
