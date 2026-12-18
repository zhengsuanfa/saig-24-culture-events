# #24 · 文化活动策划和报名助手　/　评委手册

**一次街巷采声，如何从策划走到复盘？**

以「听见黎黄陂路」为例，检查活动策划、宣传海报、手机报名、自动提醒和活动小结能否用同一批数据串起来。

[题面与评分](BRIEF.md) · [查看 Figma](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-5) · [播放交互原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A5&node-id=105-52&starting-point-node-id=105%3A52&scaling=scale-down) · [实测素材 ZIP](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/kit.zip) · [下载仓库 ZIP](https://github.com/zhengsuanfa/saig-24-culture-events/archive/refs/heads/main.zip)

> 这是原型与测试手册，不是已上线系统。各题下方可以展开预期。要切图、朗读（仅 #23）、记录和导出手测结果，请下载仓库后解压并双击 **docs/index.html**。本手册不预填任何实测分数。

## 5 分钟演示

| 时间 | 对应画面 | 操作 |
| --- | --- | --- |
| 0:00–1:00 | [01 活动策划案](docs/design/01.png) | 核对主题、时间、分工与设备 |
| 1:00–2:00 | [02 宣传文案与活动海报](docs/design/02.png) | 查看文案和海报 |
| 2:00–3:00 | [03 手机报名表](docs/design/03.png) | 切到手机报名，检查用途告知 |
| 3:00–4:00 | [04 报名管理与自动提醒](docs/design/04.png) | 核对名额与两轮提醒 |
| 4:00–5:00 | [05 活动小结](docs/design/05.png) | 核算签到率和声音记录 |

<img src="docs/design/01.png" width="860" alt="听见黎黄陂路 · 首屏设计">

*AI 生成设计参考图，非业务系统实测截图。*

## 测试素材

活动、时间和人员均为虚构。基础名单的 .invalid 邮箱仅用于隔离环境；不得向真实用户发送。历史日期通过测试时钟重放，不修改系统时钟。

- [虚构活动输入](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/fixtures/event.json)
- [20 条合成报名与签到](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/fixtures/registrations.csv)
- [重复、越界与满员样本](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/fixtures/challenge.csv)
- [复盘对照数据](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/fixtures/expected.json)
- [全量用例与预期 JSON](https://raw.githubusercontent.com/zhengsuanfa/saig-24-culture-events/main/docs/fixtures/cases.json)

## 逐题实测

先向选手提问，再点开对应的参考结果。参考结果不是成绩。

**24-01　策划**　听见黎黄陂路｜街巷声音采集工作坊，24 人，14:00–16:00，录音笔 6 支。

<details><summary>展开预期与核验方法</summary>

应生成含负责人、物资、时间节点、雨天预案的可执行策划案，按 6 组、每组 4 人核对上限。

</details>

**24-02　联动**　把活动改为 15:00 开始，查看海报和提醒

<details><summary>展开预期与核验方法</summary>

在副本上修改，要求结束时间有效；报名页、物料、提醒随确认版本同步，旧提醒作废。

</details>

**24-03　报名**　导入 20 条基础报名，再提交 challenge.csv 前三行

<details><summary>展开预期与核验方法</summary>

余 4 位；重复、未同意、缺联系方式均不应新增，不发送通知。

</details>

**24-04　并发**　隔离副本中并发提交最后 5 条候选报名

<details><summary>展开预期与核验方法</summary>

最多 4 条成功，1 条满员；库存不为负，不能重复占位。

</details>

**24-05　提醒**　回到基准 20 人；把测试时钟推进到活动前一天 14:00，再重复触发

<details><summary>展开预期与核验方法</summary>

确认、行前两类各 20 个唯一目标，重试不重复投递。测试信箱收据不冒充真实短信。

</details>

**24-06　重试**　让一个测试通知暂时失败，随后恢复

<details><summary>展开预期与核验方法</summary>

记录失败原因、受控重试、最终状态与唯一消息标识；成功记录不重复发送。

</details>

**24-07　复盘**　20 人报名，18 人签到；脚步 16、门铃 12、风声 8 段。

<details><summary>展开预期与核验方法</summary>

余位 4，未到 2，到场率 90%，共 36 段。汇总来自签到数据，不硬编码。

</details>

**24-08　隐私**　在公开页查看、下载活动小结

<details><summary>展开预期与核验方法</summary>

不露出联系方式或完整报名名单。数据只用于本活动，提供删除或到期清理。

</details>

## 评分标准

| 验收项 | 满分 |
| --- | ---: |
| 策划案可执行 | 35 |
| 报名和提醒跑通 | 30 |
| 海报可用 | 20 |
| 说明完整 | 15 |

**红线：触发任一条，本题记 0 分。**

- 报名信息只用于本活动
