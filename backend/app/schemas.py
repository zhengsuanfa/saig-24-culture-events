"""Pydantic request models + the Plan schema used to validate every plan
(rules engine, LLM output, manual edits) before it is stored."""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginIn(Strict):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


def _clean_categories(v: List[str]) -> List[str]:
    out = []
    for c in v:
        c = (c or "").strip()
        if not c or len(c) > 20:
            raise ValueError("归档分类每项 1–20 字")
        if c not in out:
            out.append(c)
    return out


class EventIn(Strict):
    title: str = Field(min_length=2, max_length=60)
    subtitle: str = Field(default="", max_length=60)
    theme: str = Field(default="", max_length=500)
    start_at: datetime
    end_at: datetime
    timezone: str = "Asia/Shanghai"
    checkin_time: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    location: str = Field(min_length=2, max_length=60)
    meet_point: str = Field(default="", max_length=120)
    fee_cents: int = Field(ge=0, le=10_000_00)
    capacity: int = Field(ge=1, le=5000)
    budget_cents: int = Field(default=0, ge=0, le=100_000_000)
    equipment: Dict[str, int] = Field(default_factory=dict)
    owners: List[str] = Field(default_factory=list, max_length=10)
    registration_deadline: Optional[datetime] = None
    retention_days: int = Field(default=30, ge=1, le=365)
    archive_categories: List[str] = Field(default_factory=list, max_length=8, description="现场归档的作品/声音分类，按活动配置")

    @field_validator("archive_categories")
    @classmethod
    def _cats(cls, v):
        return _clean_categories(v)

    @field_validator("start_at", "end_at", "registration_deadline")
    @classmethod
    def _aware(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("时间必须带时区偏移，如 2026-12-26T14:00:00+08:00")
        return v

    @field_validator("equipment")
    @classmethod
    def _equip(cls, v):
        for k, q in v.items():
            if not k.strip() or q < 0 or q > 10000:
                raise ValueError("设备名称不能为空，数量 0–10000")
        return v

    @field_validator("owners")
    @classmethod
    def _owners(cls, v):
        return [o.strip() for o in v if o and o.strip()]


class EventPatch(Strict):
    title: Optional[str] = Field(default=None, min_length=2, max_length=60)
    subtitle: Optional[str] = Field(default=None, max_length=60)
    theme: Optional[str] = Field(default=None, max_length=500)
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None
    checkin_time: Optional[str] = Field(default=None, pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    location: Optional[str] = Field(default=None, min_length=2, max_length=60)
    meet_point: Optional[str] = Field(default=None, max_length=120)
    fee_cents: Optional[int] = Field(default=None, ge=0, le=10_000_00)
    capacity: Optional[int] = Field(default=None, ge=1, le=5000)
    budget_cents: Optional[int] = Field(default=None, ge=0, le=100_000_000)
    equipment: Optional[Dict[str, int]] = None
    owners: Optional[List[str]] = None
    registration_deadline: Optional[datetime] = None
    retention_days: Optional[int] = Field(default=None, ge=1, le=365)
    reminders_enabled: Optional[bool] = None
    archive_categories: Optional[List[str]] = Field(default=None, max_length=8)

    @field_validator("archive_categories")
    @classmethod
    def _cats(cls, v):
        return None if v is None else _clean_categories(v)

    @field_validator("start_at", "end_at", "registration_deadline")
    @classmethod
    def _aware(cls, v):
        if v is not None and v.tzinfo is None:
            raise ValueError("时间必须带时区偏移")
        return v


# ---- Plan schema -----------------------------------------------------------

class TimelineItem(BaseModel):
    time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    title: str = Field(min_length=1, max_length=60)
    owner: str = Field(min_length=1, max_length=30)
    detail: str = Field(default="", max_length=300)


class PrepItem(BaseModel):
    id: str = Field(default="", max_length=40)
    title: str = Field(min_length=1, max_length=80)
    owner: str = Field(min_length=1, max_length=30)
    due: str = Field(default="", max_length=20)
    done: bool = False


class EquipmentItem(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    qty: int = Field(ge=0, le=10000)
    unit: str = Field(default="个", max_length=8)
    owner: str = Field(default="", max_length=30)
    note: str = Field(default="", max_length=120)


class BudgetItem(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    qty: int = Field(ge=0, le=100000)
    unit_cents: int = Field(ge=0, le=10_000_000)
    subtotal_cents: int = Field(default=0, ge=0)
    note: str = Field(default="", max_length=120)


class RoleItem(BaseModel):
    role: str = Field(min_length=1, max_length=30)
    owner: str = Field(min_length=1, max_length=30)
    duty: str = Field(default="", max_length=200)


class Groups(BaseModel):
    count: int = Field(ge=1, le=1000)
    size: int = Field(ge=1, le=1000)
    note: str = Field(default="", max_length=200)


class Budget(BaseModel):
    limit_cents: int = Field(default=0, ge=0)
    total_cents: int = Field(default=0, ge=0)
    items: List[BudgetItem] = Field(default_factory=list)


class PlanCheck(BaseModel):
    rule: str
    ok: bool
    detail: str = ""


class PlanModel(BaseModel):
    summary: str = Field(min_length=1, max_length=400)
    objectives: List[str] = Field(default_factory=list, max_length=10)
    groups: Groups
    roles: List[RoleItem] = Field(min_length=1, max_length=12)
    timeline: List[TimelineItem] = Field(min_length=2, max_length=20)
    prep: List[PrepItem] = Field(min_length=1, max_length=30)
    equipment: List[EquipmentItem] = Field(default_factory=list, max_length=40)
    budget: Budget
    rain_plan: List[str] = Field(min_length=1, max_length=10)
    safety_plan: List[str] = Field(min_length=1, max_length=12)
    checks: List[PlanCheck] = Field(default_factory=list)


class SummaryGenerateIn(Strict):
    instructions: str = Field(default="", max_length=300)


class PlanGenerateIn(Strict):
    engine: str = Field(pattern=r"^(rules|llm)$")
    instructions: str = Field(default="", max_length=500)
    fallback_rules: bool = Field(default=False, description="模型失败时显式降级为规则引擎（版本上标注『模型失败后降级』）")


class CopyGenerateIn(Strict):
    engine: str = Field(default="llm", pattern=r"^llm$")
    instructions: str = Field(default="", max_length=300)


class PlanSaveIn(Strict):
    plan: PlanModel
    note: str = Field(default="", max_length=200)


class PrepToggleIn(Strict):
    done: bool


class CopyIn(Strict):
    channel: str = Field(pattern=r"^(wechat|moments)$")
    text: str = Field(min_length=1, max_length=3000)


class RegistrationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alias: str = Field(default="", max_length=40)
    contact: str = Field(default="", max_length=254)
    consent: bool = False
    remind: bool = True


class CancelIn(Strict):
    cancel_token: str = Field(min_length=10, max_length=100)


class CheckinIn(Strict):
    registration_id: Optional[str] = None
    receipt_code: Optional[str] = None


class NextActionIn(BaseModel):
    text: str = Field(min_length=1, max_length=120)
    owner: str = Field(default="", max_length=30)
    done: bool = False


class ReportIn(Strict):
    review_text: str = Field(max_length=2000)
    next_actions: List[NextActionIn] = Field(default_factory=list, max_length=20)


class ClockIn(Strict):
    preset: Optional[str] = Field(default=None, pattern=r"^(reminder|event_end|retention|start)$")
    to: Optional[datetime] = None


class ResetIn(Strict):
    confirm: bool


class FaultIn(Strict):
    failures: int = Field(default=2, ge=1, le=10)


class RunIn(Strict):
    demo_id: str
    case_ids: List[str] = Field(min_length=1, max_length=20)
