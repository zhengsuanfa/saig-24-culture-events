window.REVIEW={
 "n": 24,
 "title": "文化活动策划和报名助手",
 "slug": "saig-24-culture-events",
 "brand": "听见黎黄陂路",
 "gh": "https://github.com/zhengsuanfa/saig-24-culture-events",
 "site": "https://github.com/zhengsuanfa/saig-24-culture-events/blob/main/JUDGE.md",
 "page": "103:5",
 "start": "105:52",
 "fig": "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-5",
 "proto": "https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A5&node-id=105-52&starting-point-node-id=105%3A52&scaling=scale-down",
 "accent": "#006c5e",
 "soft": "#e5f1e8",
 "ink": "#143c36",
 "kind": "文化活动策划与报名",
 "label": "一次街巷采声，如何从策划走到复盘？",
 "lead": "以「听见黎黄陂路」为例，检查活动策划、宣传海报、手机报名、自动提醒和活动小结能否用同一批数据串起来。",
 "walk": [
  "核对主题、时间、分工与设备",
  "查看文案和海报",
  "切到手机报名，检查用途告知",
  "核对名额与两轮提醒",
  "核算签到率和声音记录"
 ],
 "screens": [
  "活动策划案",
  "宣传文案与活动海报",
  "手机报名表",
  "报名管理与自动提醒",
  "活动小结"
 ],
 "note": "活动、时间和人员均为虚构。基础名单的 .invalid 邮箱仅用于隔离环境；不得向真实用户发送。历史日期通过测试时钟重放，不修改系统时钟。",
 "scores": [
  [
   "策划案可执行",
   "35"
  ],
  [
   "报名和提醒跑通",
   "30"
  ],
  [
   "海报可用",
   "20"
  ],
  [
   "说明完整",
   "15"
  ]
 ],
 "redlines": [
  "报名信息只用于本活动"
 ],
 "refs": [],
 "files": [
  [
   "event.json",
   "虚构活动输入"
  ],
  [
   "registrations.csv",
   "20 条合成报名与签到"
  ],
  [
   "challenge.csv",
   "重复、越界与满员样本"
  ],
  [
   "expected.json",
   "复盘对照数据"
  ],
  [
   "cases.json",
   "全量用例与预期 JSON"
  ]
 ],
 "cases": [
  {
   "input": "听见黎黄陂路｜街巷声音采集工作坊，24 人，14:00–16:00，录音笔 6 支。",
   "expected": "应生成含负责人、物资、时间节点、雨天预案的可执行策划案，按 6 组、每组 4 人核对上限。",
   "tag": "策划",
   "url": "",
   "source": "",
   "id": "24-01"
  },
  {
   "input": "把活动改为 15:00 开始，查看海报和提醒",
   "expected": "在副本上修改，要求结束时间有效；报名页、物料、提醒随确认版本同步，旧提醒作废。",
   "tag": "联动",
   "url": "",
   "source": "",
   "id": "24-02"
  },
  {
   "input": "导入 20 条基础报名，再提交 challenge.csv 前三行",
   "expected": "余 4 位；重复、未同意、缺联系方式均不应新增，不发送通知。",
   "tag": "报名",
   "url": "",
   "source": "",
   "id": "24-03"
  },
  {
   "input": "隔离副本中并发提交最后 5 条候选报名",
   "expected": "最多 4 条成功，1 条满员；库存不为负，不能重复占位。",
   "tag": "并发",
   "url": "",
   "source": "",
   "id": "24-04"
  },
  {
   "input": "回到基准 20 人；把测试时钟推进到活动前一天 14:00，再重复触发",
   "expected": "确认、行前两类各 20 个唯一目标，重试不重复投递。测试信箱收据不冒充真实短信。",
   "tag": "提醒",
   "url": "",
   "source": "",
   "id": "24-05"
  },
  {
   "input": "让一个测试通知暂时失败，随后恢复",
   "expected": "记录失败原因、受控重试、最终状态与唯一消息标识；成功记录不重复发送。",
   "tag": "重试",
   "url": "",
   "source": "",
   "id": "24-06"
  },
  {
   "input": "20 人报名，18 人签到；脚步 16、门铃 12、风声 8 段。",
   "expected": "余位 4，未到 2，到场率 90%，共 36 段。汇总来自签到数据，不硬编码。",
   "tag": "复盘",
   "url": "",
   "source": "",
   "id": "24-07"
  },
  {
   "input": "在公开页查看、下载活动小结",
   "expected": "不露出联系方式或完整报名名单。数据只用于本活动，提供删除或到期清理。",
   "tag": "隐私",
   "url": "",
   "source": "",
   "id": "24-08"
  }
 ],
 "links": [
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-52",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-53",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-54",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-55",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-56"
 ]
};
