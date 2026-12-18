# 听见黎黄陂路 · 文化活动策划和报名助手

**SAIG #24　/　T04 文化创意与内容**　·　江岸区墨以文化

[仓库内评委手册](https://github.com/zhengsuanfa/saig-24-culture-events/blob/main/JUDGE.md)　·　[题目及评分](BRIEF.md)　·　[下载实测材料](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/kit.zip)　·　[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-5)　·　[播放原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A5&node-id=105-52&starting-point-node-id=105%3A52&scaling=scale-down)

以「听见黎黄陂路」为例，检查活动策划、宣传海报、手机报名、自动提醒和活动小结能否用同一批数据串起来。

当前发布的是**设计与评审交接版**。评委页可切图、下载样例、展开参考答案、记录与导出手工实测结果；不连接业务后端，不提供虚构测试成绩。图片为 AI 生成的视觉参考，不是程序截图或史料。Figma 访问沿用原文件权限；没有权限也能查看这五张参考图及交互映射。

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
