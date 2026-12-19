"""Scoring layer — the ONLY module that knows expected values (from
docs/fixtures/expected.json and the case texts). It runs after the runner has
collected raw observations; business code never imports this module."""
from __future__ import annotations

import json
from typing import Any, Dict, List

from ..config import FIXTURES

MANUAL = {"24-01": "可执行性（分工是否合理、路线与预案是否可落地）需老师人工复核；此处只自动核验结构与约束。"}


def _exp() -> dict:
    return json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))


def c(name: str, actual: Any, expected: Any, ok: bool) -> dict:
    return {"name": name, "actual": actual, "expected": expected, "pass": bool(ok)}


def judge(case_id: str, raw: Dict[str, Any]) -> dict:
    e = _exp()["base"]
    checks: List[dict] = []
    if case_id == "24-01":
        g = raw["groups"]
        checks += [c("生成任务成功", raw["job_status"], "succeeded", raw["job_status"] == "succeeded"),
                   c("分组 = 6 组 × 4 人", f"{g['count']}×{g['size']}", "6×4", g["count"] == 6 and g["size"] == 4),
                   c("组数不超过录音笔数", g["count"], "≤ 6", g["count"] <= raw["equipment"].get("录音笔", 0)),
                   c("有负责人", raw["owners"], "非空且非“待指定”", bool(raw["owners"]) and "待指定" not in raw["owners"]),
                   c("物资含录音笔 6 支", raw["equipment"].get("录音笔"), 6, raw["equipment"].get("录音笔") == 6),
                   c("时间节点 ≥ 4 且在 13:40–16:00", raw["timeline"], "13:40 起、16:00 前", len(raw["timeline"]) >= 4 and raw["timeline"][0].startswith("13:40") and raw["timeline"][-1][:5] <= "16:00"),
                   c("含雨天预案", len(raw["rain_plan"]), "≥ 1", len(raw["rain_plan"]) >= 1),
                   c("服务端约束校验通过", raw["validation_ok"], True, raw["validation_ok"]),
                   c("导出 PDF 含各章节", raw["pdf_has_sections"], True, raw["pdf_has_sections"])]
    elif case_id == "24-02":
        r = raw
        checks += [c("结束早于开始被拒", f"{r['invalid_end_status']} {r['invalid_end_code']}", "422 VALIDATION", r["invalid_end_status"] == 422),
                   c("改期后提示需重新发布", r["needs_republish_after_edit"], True, r["needs_republish_after_edit"]),
                   c("结束时间随之顺延有效", r["end_after_edit"][11:16], "17:00", r["end_after_edit"][11:16] == "17:00"),
                   c("重新发布前公开页仍为旧版", r["public_start_before_republish"][11:16], "14:00", r["public_start_before_republish"][11:16] == "14:00"),
                   c("重新发布后报名页为 15:00", r["public_start_after"][11:16], "15:00", r["public_start_after"][11:16] == "15:00"),
                   c("海报 PDF 文字为新时间", r["poster_pdf_has_new_time"] and not r["poster_pdf_has_old_time"], True, r["poster_pdf_has_new_time"] and not r["poster_pdf_has_old_time"]),
                   c("文案为新时间", r["copy_has_new_time"], True, r["copy_has_new_time"]),
                   c("二维码解码=报名页", r["qr_decoded"], r["register_url"], r["qr_decoded"] == r["register_url"]),
                   c("旧版提醒作废", r["superseded"], f"= 旧提醒数 {r['reminders_before']}", r["superseded"] == r["reminders_before"] and r["superseded"] > 0),
                   c("新提醒只属于新版本", r["reminder_versions"], [r["schedule_version"]], r["reminder_versions"] == [r["schedule_version"]]),
                   c("原活动不受副本修改影响", r["original_start_unchanged"], True, r["original_start_unchanged"])]
    elif case_id == "24-03":
        res = {x["alias"]: x["code"] for x in raw["challenge_results"]}
        checks += [c("基础报名 20", raw["registered_base"], e["registered"], raw["registered_base"] == e["registered"]),
                   c("余位 4", raw["remaining_after"], e["remaining"], raw["remaining_after"] == e["remaining"] == raw["remaining_before"]),
                   c("重复不新增", res.get("重复"), "DUPLICATE", res.get("重复") == "DUPLICATE"),
                   c("未同意不新增", res.get("未同意"), "CONSENT_REQUIRED", res.get("未同意") == "CONSENT_REQUIRED"),
                   c("缺联系方式不新增", res.get("无效"), "VALIDATION", res.get("无效") == "VALIDATION"),
                   c("被拒者不发送通知", raw["confirmations_after"] - raw["confirmations_before"], 0, raw["confirmations_after"] == raw["confirmations_before"])]
    elif case_id == "24-04":
        cap = _exp()["capacityChallenge"]
        checks += [c("5 条并发仅 4 成功", raw["success"], 4, raw["success"] == 4),
                   c("1 条满员", raw["full"], 1, raw["full"] == 1),
                   c("余位不为负", raw["remaining_after"], cap["remaining"], raw["remaining_after"] == cap["remaining"]),
                   c("有效报名 = 名额", raw["active_registrations"], cap["registered"], raw["active_registrations"] == cap["registered"]),
                   c("同一幂等键重试不重复占位", (raw["idempotent_first"], raw["idempotent_replay"], raw["same_receipt"]), "(201, 200, True)",
                     raw["idempotent_first"] == 201 and raw["idempotent_replay"] == 200 and raw["same_receipt"]),
                   c("50 请求抢 1 席仅 1 成功", raw["race50_success"], 1, raw["race50_success"] == 1),
                   c("其余 49 个返回满员", raw["race50_full"], 49, raw["race50_full"] == 49 and raw["race50_other"] == 0),
                   c("抢位后余位 0", raw["race50_remaining"], 0, raw["race50_remaining"] == 0)]
    elif case_id == "24-05":
        cf, rm = raw["confirmation"], raw["reminder"]
        checks += [c("确认通知 20 个唯一目标", cf["unique_targets"], e["confirmationTargets"], cf["unique_targets"] == e["confirmationTargets"] and cf["total"] == e["confirmationTargets"]),
                   c("确认通知已送达（本地收件器）", cf["delivered"], e["confirmationTargets"], cf["delivered"] == e["confirmationTargets"]),
                   c("推进时钟前不发行前提醒", raw["pre_clock_reminders_delivered"], 0, raw["pre_clock_reminders_delivered"] == 0),
                   c("行前提醒 20 个唯一目标", rm["unique_targets"], e["advanceTargets"], rm["unique_targets"] == e["advanceTargets"] and rm["total"] == e["advanceTargets"]),
                   c("行前提醒已送达（本地收件器）", rm["delivered"], e["advanceTargets"], rm["delivered"] == e["advanceTargets"]),
                   c("重复触发不重复投递", (raw["mailbox_reminders"], raw["mailbox_duplicate_deliveries"], raw["republish_scheduled"]), f"({e['advanceTargets']}, 0, 0)",
                     raw["mailbox_reminders"] == e["advanceTargets"] and raw["mailbox_duplicate_deliveries"] == 0 and raw["republish_scheduled"] == 0),
                   c("回执标注为本地收件器", raw["providers"], ["local-smtp-sink"], raw["providers"] == ["local-smtp-sink"])]
    elif case_id == "24-06":
        checks += [c("临时失败已记录原因", raw["failed_attempts_logged"], 2, raw["failed_attempts_logged"] == raw["fault"]["failures"]),
                   c("受控重试后送达", raw["target_status"], "delivered", raw["target_status"] == "delivered"),
                   c("尝试次数 = 失败+1", raw["attempts"], raw["fault"]["failures"] + 1, raw["attempts"] == raw["fault"]["failures"] + 1),
                   c("唯一消息标识", raw["message_ids_unique"], True, raw["message_ids_unique"]),
                   c("目标只投递 1 份", raw["mailbox_copies_of_target"], 1, raw["mailbox_copies_of_target"] == 1),
                   c("成功记录不重复发送", raw["mailbox_duplicate_deliveries"], 0, raw["mailbox_duplicate_deliveries"] == 0)]
    elif case_id == "24-07":
        checks += [c("报名 20", raw["registered"], e["registered"], raw["registered"] == e["registered"]),
                   c("余位 4", raw["remaining"], e["remaining"], raw["remaining"] == e["remaining"]),
                   c("到场 18", raw["arrived"], e["arrived"], raw["arrived"] == e["arrived"]),
                   c("未到 2", raw["absent"], e["registered"] - e["arrived"], raw["absent"] == e["registered"] - e["arrived"]),
                   c("到场率 90%", raw["attendance_rate"], e["attendancePercent"] / 100, raw["attendance_rate"] is not None and round(raw["attendance_rate"] * 100) == e["attendancePercent"]),
                   c("声音 36 段 (16+12+8)", raw["sounds_total"], e["sounds"], raw["sounds_total"] == e["sounds"]),
                   c("重复签到不重复计数", raw["repeat_checkin_created"], False, raw["repeat_checkin_created"] is False),
                   c("小结 PDF 一页且含 90%/36 段", (raw["pdf_pages"], raw["pdf_has_rate"], raw["pdf_has_total"]), "(1, True, True)",
                     raw["pdf_pages"] == 1 and raw["pdf_has_rate"] and raw["pdf_has_total"]),
                   c("零人分母不报错", (raw["zero_registered"], raw["zero_rate"], raw["zero_pdf"]), "(0, None, succeeded)",
                     raw["zero_registered"] == 0 and raw["zero_rate"] is None and raw["zero_pdf"] == "succeeded")]
    elif case_id == "24-08":
        checks += [c("公开页/小结/PDF 无联系方式与名单", raw["public_leaks"], [], not raw["public_leaks"]),
                   c("未登录读名单被拒", raw["unauthenticated_status"], 401, raw["unauthenticated_status"] == 401),
                   c("跨空间读名单被拒", raw["cross_space_status"], 404, raw["cross_space_status"] == 404),
                   c("跨空间导出被拒", raw["cross_space_export_status"], 404, raw["cross_space_export_status"] == 404),
                   c("管理端接口也只返回脱敏联系方式", raw["raw_contacts_in_admin_api"], 0, raw["raw_contacts_in_admin_api"] == 0),
                   c("可删除个人信息", raw["delete_one"], {"deleted": True}, raw["delete_one"] == {"deleted": True}),
                   c("未到期不清理", raw["purge_before_retention_status"], 409, raw["purge_before_retention_status"] == 409),
                   c("到期清理后无姓名与联系方式", (raw["aliases_after_purge"], raw["contacts_after_purge"]), "(['已删除'], ['已删除'])",
                     raw["aliases_after_purge"] == ["已删除"] and raw["contacts_after_purge"] == ["已删除"]),
                   c("清理与导出有审计", raw["audit_actions"], "含 registration.purge / registration.export",
                     "registration.purge" in raw["audit_actions"] and "registration.export" in raw["audit_actions"])]
    ok = all(x["pass"] for x in checks) and bool(checks)
    if case_id in MANUAL:
        verdict = "manual" if ok else "fail"
        basis = ("自动核验 {}/{} 项通过。".format(sum(x["pass"] for x in checks), len(checks)) + MANUAL[case_id])
    else:
        verdict = "pass" if ok else "fail"
        failed = [x["name"] for x in checks if not x["pass"]]
        basis = f"自动核验 {len(checks) - len(failed)}/{len(checks)} 项通过" + (f"；未通过：{'、'.join(failed)}" if failed else "")
    if case_id in ("24-05", "24-06"):
        basis += "。送达口径为本地收件器回执，不代表真实短信/外部邮箱已收到。"
    return {"checks": checks, "verdict": verdict, "basis": basis}
