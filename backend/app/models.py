"""Relational model. Every business row hangs off one Event (eventId) inside one
Space (organisation or isolated demo). Registration data never leaves its event."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, utcnow


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Space(Base):
    __tablename__ = "spaces"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # org | demo
    name: Mapped[str] = mapped_column(String(80))
    clock_mode: Mapped[str] = mapped_column(String(10), default="system")  # system | frozen
    clock_value: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("usr"))
    space_id: Mapped[str] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"), index=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    role: Mapped[str] = mapped_column(String(10))  # owner | demo
    password_hash: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ApiToken(Base):
    __tablename__ = "api_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("evt"))
    space_id: Mapped[str] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    title: Mapped[str] = mapped_column(String(80))
    subtitle: Mapped[str] = mapped_column(String(80), default="")
    theme: Mapped[str] = mapped_column(Text, default="")
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Shanghai")
    start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime)
    checkin_time: Mapped[str] = mapped_column(String(5), default="")
    location: Mapped[str] = mapped_column(String(120))
    meet_point: Mapped[str] = mapped_column(String(120), default="")
    fee_cents: Mapped[int] = mapped_column(Integer, default=0)
    capacity: Mapped[int] = mapped_column(Integer)
    budget_cents: Mapped[int] = mapped_column(Integer, default=0)
    equipment: Mapped[dict] = mapped_column(JSON, default=dict)
    owners: Mapped[list] = mapped_column(JSON, default=list)
    registration_deadline: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=30)
    reminders_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|published|cancelled
    schedule_version: Mapped[int] = mapped_column(Integer, default=1)
    published_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    published_snapshot: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    seats_taken: Mapped[int] = mapped_column(Integer, default=0)
    copy_wechat: Mapped[str] = mapped_column(Text, default="")
    copy_moments: Mapped[str] = mapped_column(Text, default="")
    copy_source: Mapped[str] = mapped_column(String(40), default="")
    copy_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    copy_meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    review_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    next_actions: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    archive_categories: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)  # check-in archive kinds, per event
    summary_ai: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # model-written summary + stats hash + trace
    purged_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        # inventory can never go negative nor exceed capacity
        Index("ix_events_space_created", "space_id", "created_at"),
    )


class Revision(Base):
    __tablename__ = "revisions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rev"))
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    no: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(10))  # rules | llm | manual
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    plan: Mapped[dict] = mapped_column(JSON)
    validation: Mapped[dict] = mapped_column(JSON)
    meta: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # model call trace: requestIds, tokens, repairs
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("event_id", "no"),)


class Task(Base):
    """Checklist items (准备事项) of the current revision, editable individually."""

    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    revision_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    owner: Mapped[str] = mapped_column(String(40))
    due: Mapped[str] = mapped_column(String(20), default="")
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("mat"))
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(120))
    mime: Mapped[str] = mapped_column(String(60))
    path: Mapped[str] = mapped_column(String(300))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    fields_hash: Mapped[str] = mapped_column(String(64), default="")
    schedule_version: Mapped[int] = mapped_column(Integer, default=1)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Registration(Base):
    __tablename__ = "registrations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("reg"))
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(40))
    contact_type: Mapped[str] = mapped_column(String(8))  # phone | email
    contact_norm: Mapped[Optional[str]] = mapped_column(String(254), nullable=True)  # nulled on purge
    contact_masked: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | cancelled | purged
    remind_opt_in: Mapped[bool] = mapped_column(Boolean, default=True)
    receipt_code: Mapped[str] = mapped_column(String(12))
    cancel_token_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    purged_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (
        # one *active* registration per event + normalised contact
        Index("uq_active_registration", "event_id", "contact_norm", unique=True, sqlite_where=text("status = 'active'")),
        UniqueConstraint("event_id", "receipt_code"),
    )


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("cns"))
    registration_id: Mapped[str] = mapped_column(ForeignKey("registrations.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    purpose_text: Mapped[str] = mapped_column(Text)
    purpose_version: Mapped[str] = mapped_column(String(20))
    remind_opt_in: Mapped[bool] = mapped_column(Boolean)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Checkin(Base):
    __tablename__ = "checkins"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("chk"))
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    registration_id: Mapped[str] = mapped_column(ForeignKey("registrations.id", ondelete="CASCADE"), unique=True)
    method: Mapped[str] = mapped_column(String(20), default="manual")
    checked_in_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Archive(Base):
    """作品/声音归档 — an uploaded file per recorded segment."""

    __tablename__ = "archives"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("arc"))
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(120))
    path: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(40))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MessageOutbox(Base):
    __tablename__ = "message_outbox"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("msg"))
    space_id: Mapped[str] = mapped_column(String(40), index=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    registration_id: Mapped[str] = mapped_column(ForeignKey("registrations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # confirmation | reminder
    schedule_version: Mapped[int] = mapped_column(Integer)
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True)
    channel: Mapped[str] = mapped_column(String(8))  # email | sms
    recipient_masked: Mapped[str] = mapped_column(String(80))
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    due_at: Mapped[datetime] = mapped_column(UTCDateTime)  # compared with the space clock
    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)  # wall clock backoff
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    last_error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    provider: Mapped[str] = mapped_column(String(30), default="")
    message_id: Mapped[str] = mapped_column(String(120), unique=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    locked_by: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    locked_until: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    __table_args__ = (Index("ix_outbox_status_due", "status", "due_at"),)


class Receipt(Base):
    __tablename__ = "receipts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("rcp"))
    outbox_id: Mapped[str] = mapped_column(ForeignKey("message_outbox.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # attempt_failed | accepted | delivered | dead | superseded
    provider: Mapped[str] = mapped_column(String(30))
    provider_ref: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    detail: Mapped[str] = mapped_column(String(300), default="")
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Summary(Base):
    __tablename__ = "summaries"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("sum"))
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    content: Mapped[dict] = mapped_column(JSON)
    material_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("job"))
    space_id: Mapped[str] = mapped_column(String(40), index=True)
    event_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(30))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    locked_by: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    locked_until: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    scope: Mapped[str] = mapped_column(String(80), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int] = mapped_column(Integer)
    response: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("aud"))
    space_id: Mapped[str] = mapped_column(String(40), index=True)
    event_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    request_id: Mapped[str] = mapped_column(String(40), default="")
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    beat_at: Mapped[datetime] = mapped_column(UTCDateTime)
    info: Mapped[dict] = mapped_column(JSON, default=dict)


class JudgeRun(Base):
    __tablename__ = "judge_runs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("run"))
    demo_id: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    case_ids: Mapped[list] = mapped_column(JSON)
    results: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


class DemoMaterial(Base):
    """Judge-imported fixture files, stored per demo space only."""

    __tablename__ = "demo_materials"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("dmat"))
    space_id: Mapped[str] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # registrations | challenge | event
    filename: Mapped[str] = mapped_column(String(120))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LlmCall(Base):
    """One HTTP attempt against the model gateway. No prompt/response text and no secrets are stored."""
    __tablename__ = "llm_calls"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("llm"))
    space_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    purpose: Mapped[str] = mapped_column(String(40))  # plan | plan.repair | copy | copy.repair | ping | probe
    model: Mapped[str] = mapped_column(String(80))
    outcome: Mapped[str] = mapped_column(String(20))  # ok | auth | rate_limited | upstream | timeout | network | bad_response
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    request_id: Mapped[str] = mapped_column(String(60), default="")  # ours (X-Request-ID sent upstream)
    upstream_request_id: Mapped[str] = mapped_column(String(160), default="")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
