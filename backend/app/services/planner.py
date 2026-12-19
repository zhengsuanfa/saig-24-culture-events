"""Plan generation and validation.

* ``rules_plan`` — deterministic, offline planner. It derives groups, timeline,
  checklist, equipment, budget and contingency plans from the event inputs
  (capacity, equipment, time window, budget, owners, theme keywords). It is
  labelled 「规则引擎（离线）」 everywhere; it never pretends to be an LLM.
* ``validate_plan`` — the single validator applied to rules, LLM and manual
  plans: structure (pydantic) + executable constraints. Its results are stored
  in ``plan.checks`` and ``revision.validation``.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from pydantic import ValidationError

from ..clock import local
from ..schemas import PlanModel

RECORDER_RE = re.compile(r"录音笔|录音机|录音设备|麦克风|recorder", re.I)
MAP_RE = re.compile(r"地图|手绘图|路线图")
OUTDOOR_RE = re.compile(r"街|路|巷|户外|公园|江滩|码头|步道|采风|行走|city ?walk|漫步", re.I)

# Theme keyword -> (main activity, wrap-up activity, objective)
THEME_ACTIVITIES: List[Tuple[re.Pattern, str, str, str]] = [
    (re.compile(r"声音|录音|采声|听见|声景"), "沿街录音", "拼贴声音地图", "用声音记录街区日常，形成可回听的声音地图"),
    (re.compile(r"摄影|拍摄|影像|照片"), "分组街拍", "作品墙点评", "用影像记录街区细节，形成主题作品墙"),
    (re.compile(r"阅读|读书|共读|诗|文学"), "分组共读", "朗读与分享", "围绕主题文本共读，产出朗读与读后分享"),
    (re.compile(r"非遗|手作|剪纸|扎染|陶|木作|书法"), "动手体验", "作品展示", "在示范后亲手完成一件作品并展示"),
    (re.compile(r"建筑|历史|街区|老街|里份|租界|导览|走读"), "分组走读", "路线复盘", "实地走读历史街区，形成可分享的打卡路线"),
    (re.compile(r"音乐|戏曲|汉剧|楚剧|演出"), "现场欣赏", "互动交流", "近距离欣赏本地表演并与表演者交流"),
]

def unit_prices() -> Dict[str, int]:
    """估算单价（分） for the rules engine (a labelled fallback), read from PLAN_UNIT_PRICES_FILE so they are
    configuration, not code. Every budget line built from them is marked 「估算单价」 and editable in the plan."""
    import json

    from ..config import get_settings
    path = get_settings().unit_prices_file
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RuntimeError(f"估算单价文件不可读：{path}（PLAN_UNIT_PRICES_FILE）：{e}") from e
    return {k: int(v) for k, v in data.items() if not k.startswith("_")}


def _hm(dt: datetime) -> str:
    return f"{dt:%H:%M}"


def _owner(owners: List[str], i: int) -> str:
    if not owners:
        return "待指定"
    return owners[i % len(owners)]


def theme_profile(theme: str, title: str) -> Tuple[str, str, str]:
    text = f"{title} {theme}"
    for pat, main, wrap, obj in THEME_ACTIVITIES:
        if pat.search(text):
            return main, wrap, obj
    return "分组体验", "成果分享", "围绕主题完成一次可复用的小型文化体验"


def recorder_count(equipment: Dict[str, int]) -> Tuple[Optional[str], int]:
    for name, qty in equipment.items():
        if RECORDER_RE.search(name):
            return name, int(qty)
    return None, 0


def compute_groups(capacity: int, equipment: Dict[str, int]) -> Tuple[int, int, str]:
    rec_name, recs = recorder_count(equipment)
    if recs > 0:
        count = max(1, min(recs, capacity))
        size = math.ceil(capacity / count)
        return count, size, f"每组共用 1 台{rec_name}，{count} 组 × 每组最多 {size} 人 = {count * size} 人上限"
    size = 6 if capacity > 6 else capacity
    count = math.ceil(capacity / size)
    return count, size, f"按每组不超过 {size} 人分组，{count} 组"


def rules_plan(ev) -> dict:
    tz = ev.timezone
    start, end = local(ev.start_at, tz), local(ev.end_at, tz)
    owners: List[str] = list(ev.owners or [])
    lead, guide = _owner(owners, 0), _owner(owners, 1)
    safety_owner = _owner(owners, 2) if len(owners) > 2 else lead
    main_act, wrap_act, objective = theme_profile(ev.theme or "", ev.title)
    equipment: Dict[str, int] = dict(ev.equipment or {})
    count, size, gnote = compute_groups(ev.capacity, equipment)
    outdoor = bool(OUTDOOR_RE.search(f"{ev.title}{ev.theme}{ev.location}{ev.meet_point}"))
    rec_name, recs = recorder_count(equipment)
    duration = (end - start).total_seconds() / 60

    if ev.checkin_time:
        h, m = map(int, ev.checkin_time.split(":"))
        checkin = start.replace(hour=h, minute=m)
    else:
        checkin = start - timedelta(minutes=20)
    main_at = start + timedelta(minutes=min(20, duration * 0.15))
    wrap_at = start + timedelta(minutes=duration * (2 / 3))
    close_at = end - timedelta(minutes=5 if duration >= 30 else 2)
    place = ev.meet_point or ev.location
    timeline = [
        {"time": _hm(checkin), "title": "签到领设备" if recs else "签到入场", "owner": lead,
         "detail": f"在{place}核对报名回执码，{'按组发放' + rec_name if recs else '发放胸牌与地图'}"},
        {"time": _hm(start), "title": "示范分组", "owner": guide,
         "detail": f"讲解路线与安全须知，分成 {count} 组（每组最多 {size} 人）并指定组长"},
        {"time": _hm(main_at), "title": main_act, "owner": guide,
         "detail": f"各组按路线开展「{main_act}」，组长每 30 分钟在群内报平安"},
        {"time": _hm(wrap_at), "title": wrap_act, "owner": lead,
         "detail": f"回到{place}，各组整理素材，完成「{wrap_act}」"},
        {"time": _hm(close_at), "title": "合影还设备" if recs else "合影与离场", "owner": lead,
         "detail": "清点设备与人数，收集反馈问卷，提醒带走个人物品"},
    ]
    days = lambda n: f"{(start - timedelta(days=n)):%m-%d}"  # noqa: E731
    prep = [{"id": "p1", "title": "确认路线", "owner": guide, "due": days(3), "done": False}]
    maps = next(((k, v) for k, v in equipment.items() if MAP_RE.search(k)), None)
    if maps:
        prep.append({"id": "p2", "title": f"打印{maps[0]} {maps[1]} 份", "owner": lead, "due": days(2), "done": False})
    if recs:
        prep.append({"id": "p3", "title": f"测试{rec_name} {recs} 台", "owner": guide, "due": days(2), "done": False})
        prep.append({"id": "p4", "title": "备好电池", "owner": lead, "due": days(1), "done": False})
    prep.append({"id": "p5", "title": "导出签到名单（脱敏）", "owner": lead, "due": days(1), "done": False})
    if outdoor:
        prep.append({"id": "p6", "title": "查看天气并确认雨天备用场地", "owner": safety_owner, "due": days(1), "done": False})

    equip_rows = []
    for name, qty in equipment.items():
        equip_rows.append({"name": name, "qty": int(qty), "unit": "台" if RECORDER_RE.search(name) else "份",
                           "owner": guide if RECORDER_RE.search(name) else lead,
                           "note": f"每组 1 台，共 {count} 组" if RECORDER_RE.search(name) else ""})
    extras = [("签到胸牌", ev.capacity, "个", lead, "按名额准备"), ("急救包", 1, "个", safety_owner, "随队携带")]
    if recs:
        extras.append(("电池", recs * 2, "节", lead, "每台备 2 节"))
        if outdoor:
            extras.append(("防风罩", recs, "个", guide, "户外录音降风噪"))
    if outdoor:
        extras.append(("雨衣", math.ceil(ev.capacity * 0.25), "件", safety_owner, "按 25% 备用"))
    for name, qty, unit, owner, note in extras:
        if name not in equipment:
            equip_rows.append({"name": name, "qty": qty, "unit": unit, "owner": owner, "note": note})

    staff = max(1, len(owners))
    budget_items = []
    if maps:
        budget_items.append(("地图打印", maps[1], "按份打印"))
    if recs:
        budget_items.append(("电池", recs * 2, "每台 2 节"))
        if outdoor:
            budget_items.append(("防风罩", recs, "可复用"))
    budget_items.append(("急救包", 1, "可复用"))
    budget_items.append(("饮用水", ev.capacity + staff, "参与者+工作人员"))
    if outdoor:
        budget_items.append(("雨衣", math.ceil(ev.capacity * 0.25), "按 25% 备用"))
        budget_items.append(("活动保险", ev.capacity + staff, "户外活动建议投保"))
    budget_items.append(("签到胸牌", ev.capacity, "按名额"))
    prices = unit_prices()
    items = [{"name": n, "qty": q, "unit_cents": prices.get(n, 0), "subtotal_cents": q * prices.get(n, 0),
              "note": f"{note}；" + ("估算单价" if n in prices else "单价未配置（PLAN_UNIT_PRICES_FILE）")} for n, q, note in budget_items]
    limit = ev.budget_cents
    # keep within limit: drop optional items from the end if necessary
    optional = {"签到胸牌", "防风罩", "活动保险"}
    total = sum(i["subtotal_cents"] for i in items)
    if limit and total > limit:
        for it in list(reversed(items)):
            if total <= limit:
                break
            if it["name"] in optional:
                items.remove(it)
                total -= it["subtotal_cents"]

    rain = [
        f"活动前一天 14:00 发送行前提醒时同步天气：小雨照常进行，增发雨衣，{rec_name or '设备'}装入防水袋",
        f"中雨及以上或雷电预警：改为室内备用场地（由{safety_owner}提前确认），{main_act}改为室内采集/分享，并通过提醒更新集合信息",
        "极端天气取消：在报名页公告并逐一通知，名额与数据按规则清理",
    ] if outdoor else [
        "室内活动不受降雨影响；大雨时提醒参与者预留出行时间，签到窗口延长 10 分钟",
    ]
    safety = [
        f"每组设组长，{count} 组均有工作人员可联系；{safety_owner}为安全负责人，携带急救包",
        "沿街行走靠右、不进入机动车道，过马路集体通行；不进入私人院落",
        "未成年人须监护人陪同；记录现场紧急联系电话于工作人员名单（不对外公开）",
        f"{'设备登记领取与归还，结束前清点 ' + str(recs) + ' 台' if recs else '结束前清点人数'}，人数核对后方可解散",
        "录音/拍摄前征得路人或商户同意，不采集可识别个人隐私的内容",
    ]
    roles = [{"role": "总负责 / 签到", "owner": lead, "duty": "统筹进度、签到核验、对外沟通"},
             {"role": f"{main_act}指导", "owner": guide, "duty": "示范分组、路线带领、内容指导"},
             {"role": "安全与后勤", "owner": safety_owner, "duty": "天气研判、急救包、雨天预案执行"}]
    fee = "免费" if ev.fee_cents == 0 else f"¥{ev.fee_cents / 100:.0f}/人"
    return {
        "summary": f"{start:%m月%d日} {start:%H:%M}–{end:%H:%M} 在{ev.location}举办「{ev.title}」，{fee}，限 {ev.capacity} 人，"
                   f"{count} 组 × {size} 人开展{main_act}。",
        "objectives": [objective, f"{ev.capacity} 个名额，目标到场率 ≥ 90%", "活动后 3 天内完成一页小结"],
        "groups": {"count": count, "size": size, "note": gnote},
        "roles": roles,
        "timeline": timeline,
        "prep": prep,
        "equipment": equip_rows,
        "budget": {"limit_cents": limit, "total_cents": total, "items": items},
        "rain_plan": rain,
        "safety_plan": safety,
        "checks": [],
    }


def validate_plan(raw: dict, ev) -> Tuple[Optional[dict], dict]:
    """Return (normalised plan or None, validation dict)."""
    try:
        model = PlanModel.model_validate(raw)
    except ValidationError as e:
        errs = [f"{'.'.join(str(x) for x in er['loc'])}: {er['msg']}" for er in e.errors()[:20]]
        return None, {"ok": False, "errors": errs, "warnings": []}
    plan = model.model_dump()
    checks: List[dict] = []
    errors: List[str] = []
    warnings: List[str] = []
    tz = ev.timezone
    start, end = local(ev.start_at, tz), local(ev.end_at, tz)
    g = plan["groups"]

    def add(rule: str, ok: bool, detail: str, severity: str = "error"):
        checks.append({"rule": rule, "ok": ok, "detail": detail})
        if not ok:
            (errors if severity == "error" else warnings).append(f"{rule}：{detail}")

    add("分组容量覆盖名额", g["count"] * g["size"] >= ev.capacity,
        f"{g['count']} 组 × {g['size']} 人 = {g['count'] * g['size']}，名额 {ev.capacity}")
    rec_name, recs = recorder_count(ev.equipment or {})
    if recs:
        add("每组至少 1 台录音设备", g["count"] <= recs, f"{g['count']} 组，{rec_name} {recs} 台")
    times = [t["time"] for t in plan["timeline"]]
    add("执行节点按时间排序", times == sorted(times), " → ".join(times))
    first, last = times[0], times[-1]
    ok_window = first <= f"{start:%H:%M}" and f"{start:%H:%M}" <= last <= f"{end:%H:%M}" if start.date() == end.date() else True
    add("执行节点落在活动时段内", ok_window, f"节点 {first}–{last}，活动 {start:%H:%M}–{end:%H:%M}")
    if ev.checkin_time:
        add("签到节点与签到时间一致", first == ev.checkin_time, f"首节点 {first}，签到 {ev.checkin_time}", "warning")
    owners = set(ev.owners or [])
    if owners:
        missing = sorted({t["owner"] for t in plan["timeline"] + plan["prep"]} - owners)
        add("节点与事项均有负责人", not missing, "全部来自负责人名单" if not missing else f"不在负责人名单：{'、'.join(missing)}")
    total = sum(i["qty"] * i["unit_cents"] for i in plan["budget"]["items"])
    for it in plan["budget"]["items"]:
        it["subtotal_cents"] = it["qty"] * it["unit_cents"]
    plan["budget"]["total_cents"] = total
    plan["budget"]["limit_cents"] = ev.budget_cents
    if ev.budget_cents:
        add("预算不超上限", total <= ev.budget_cents, f"合计 ¥{total / 100:.2f}，上限 ¥{ev.budget_cents / 100:.2f}")
    text_errs = text_consistency(plan, ev)
    add("概要中的日期/名额/费用与活动设置一致", not text_errs, "一致" if not text_errs else "；".join(text_errs))
    add("包含雨天预案", bool(plan["rain_plan"]), f"{len(plan['rain_plan'])} 条")
    add("包含安全预案", bool(plan["safety_plan"]), f"{len(plan['safety_plan'])} 条")
    for name, qty in (ev.equipment or {}).items():
        if MAP_RE.search(name):
            add(f"{name}数量覆盖名额", qty >= ev.capacity, f"{qty} 份 / {ev.capacity} 人", "warning")
    ids = set()
    for i, p in enumerate(plan["prep"], 1):
        if not p["id"] or p["id"] in ids:
            p["id"] = f"p{i}x"
        ids.add(p["id"])
    plan["checks"] = checks
    return plan, {"ok": not errors, "errors": errors, "warnings": warnings}


DATE_FULL_RE = re.compile(r"(20\d\d)\s*[-年./]\s*(\d{1,2})\s*[-月./]\s*(\d{1,2})")
DATE_MD_RE = re.compile(r"(?<![\d年./-])(\d{1,2})\s*月\s*(\d{1,2})\s*日")
CAP_RE = re.compile(r"(?:限|名额|招募|限额|共)\s*(\d+)\s*(?:人|名|个名额)")
FEE_RE = re.compile(r"(?:¥|￥)\s*(\d+(?:\.\d+)?)\s*/\s*人|(\d+(?:\.\d+)?)\s*元\s*/\s*人")


def text_consistency(plan: dict, ev) -> List[str]:
    """Facts stated in the headline text (summary + objectives) must match the event settings."""
    st = local(ev.start_at, ev.timezone)
    text = "\n".join([plan.get("summary") or ""] + list(plan.get("objectives") or []))
    errs: List[str] = []
    for y, m, d in DATE_FULL_RE.findall(text):
        if (int(y), int(m), int(d)) != (st.year, st.month, st.day):
            errs.append(f"日期写成 {y}-{m}-{d}，活动是 {st:%Y-%m-%d}")
    for m, d in DATE_MD_RE.findall(text):
        if (int(m), int(d)) != (st.month, st.day):
            errs.append(f"日期写成 {m}月{d}日，活动是 {st.month}月{st.day}日")
    for n in CAP_RE.findall(text):
        if int(n) != ev.capacity:
            errs.append(f"名额写成 {n}，活动是 {ev.capacity}")
    fees = [float(a or b) for a, b in FEE_RE.findall(text)]
    if ev.fee_cents == 0 and (fees or "收费" in text):
        errs.append("活动免费，文中却写了收费")
    if ev.fee_cents > 0:
        if "免费" in text:
            errs.append(f"活动收费 ¥{ev.fee_cents / 100:g}/人，文中却写免费")
        errs += [f"费用写成 ¥{f:g}/人，活动是 ¥{ev.fee_cents / 100:g}/人" for f in fees if round(f * 100) != ev.fee_cents]
    return errs


def facts_errors(raw: dict, ev) -> List[str]:
    """Model output must echo the event facts verbatim (date/time/place/fee/capacity)."""
    st, en = local(ev.start_at, ev.timezone), local(ev.end_at, ev.timezone)
    want = {"date": f"{st:%Y-%m-%d}", "start": f"{st:%H:%M}", "end": f"{en:%H:%M}", "location": ev.location,
            "fee_cents": ev.fee_cents, "capacity": ev.capacity}
    got = raw.get("facts") if isinstance(raw, dict) else None
    if not isinstance(got, dict):
        return ["缺少 facts（日期/时间/地点/费用/名额核对块）"]
    out = []
    for k, v in want.items():
        g = got.get(k)
        if isinstance(v, int):
            try:
                g = int(g)
            except (TypeError, ValueError):
                pass
        if g != v:
            out.append(f"facts.{k} 为 {got.get(k)!r}，活动设置是 {v!r}")
    return out


def llm_validator(ev):
    """Validator for chat_json: structure + executable constraints + consistency; errors trigger repair."""
    def validate(raw):
        if not isinstance(raw, dict):
            return None, ["顶层必须是 JSON 对象"]
        errs = facts_errors(raw, ev)
        # ``checks`` is computed by the server (never trusted from the model): drop whatever came back
        plan, v = validate_plan({**{k: x for k, x in raw.items() if k not in ("facts", "checks")}, "checks": []}, ev)
        return plan, v["errors"] + errs
    return validate
