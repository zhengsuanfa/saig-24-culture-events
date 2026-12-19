"""Settings read from environment (and the repo-root .env, which is gitignored).
Only variable *names* live in .env.example; secrets never reach the frontend or logs."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]
ASSETS = BACKEND_ROOT / "assets"
FIXTURES = REPO_ROOT / "docs" / "fixtures"
VERSION = "0.1.0"


VIDEO_ONLY_PREFIXES = ("VOLC_TTS_", "DOUBAO_TTS_")


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k.startswith(VIDEO_ONLY_PREFIXES):
            continue  # voice-over credentials belong to scripts/video only; the product process never holds them
        os.environ.setdefault(k, v)  # real environment wins over .env


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _env_or(name: str, default: str) -> str:
    """Like _env, but an empty value (e.g. `ORG_NAME=` copied from .env.example) also means the default."""
    return os.environ.get(name) or default


@dataclass
class Settings:
    env: str
    data_dir: Path
    database_url: str
    api_port: int
    public_base_url: str
    self_base_url: str
    smtp_host: str
    smtp_port: int
    mailbox_api: str
    smtp_mode: str  # local-sink | external
    smtp_allow_external: bool
    organizer_username: str
    organizer_password: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_timeout: float
    llm_connect_timeout: float
    llm_vision_model: str
    llm_max_concurrency: int
    llm_max_retries: int
    llm_max_repairs: int
    llm_rate_per_min: int
    llm_max_tokens: int
    llm_probe_timeout: float
    llm_backoff_base: float
    llm_backoff_max: float
    llm_probe_ttl_ok: float
    llm_probe_ttl_fail: float
    worker_poll: float
    maintenance_seconds: float
    demo_rate_per_ip_hour: int
    register_rate_per_min: int
    demo_rate_per_hour: int
    max_upload_bytes: int
    org_name: str
    org_footer: str
    mail_from: str
    engine_default: str
    demo_engine: str
    judge_plan_engine: str
    auto_ai_copy: bool
    unit_prices_file: Path
    extra: dict = field(default_factory=dict)

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)


@lru_cache()
def get_settings() -> Settings:
    if _env("SAIG24_SKIP_DOTENV") != "1":
        _load_dotenv(REPO_ROOT / ".env")
    env = _env("APP_ENV", "dev")
    data_dir = Path(_env("DATA_DIR", str(REPO_ROOT / ".data" / env))).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "files").mkdir(parents=True, exist_ok=True)
    api_port = int(_env("API_PORT", "8124" if env != "test" else "9124"))
    return Settings(
        env=env,
        data_dir=data_dir,
        database_url=_env("DATABASE_URL", f"sqlite:///{data_dir / 'app.sqlite'}"),
        api_port=api_port,
        public_base_url=_env("PUBLIC_BASE_URL", "http://127.0.0.1:5124").rstrip("/"),
        self_base_url=_env("SELF_BASE_URL", f"http://127.0.0.1:{api_port}").rstrip("/"),
        smtp_host=_env("SMTP_HOST", "127.0.0.1"),
        smtp_port=int(_env("SMTP_PORT", "7240")),
        mailbox_api=_env("MAILBOX_API", "http://127.0.0.1:7241").rstrip("/"),
        smtp_mode=_env("SMTP_MODE", "local-sink"),
        smtp_allow_external=_env("SMTP_ALLOW_EXTERNAL", "0") == "1",
        organizer_username=_env("ORGANIZER_USERNAME", "linqing"),
        organizer_password=_env("ORGANIZER_PASSWORD", ""),
        llm_base_url=_env("SAIG_BASE_URL").rstrip("/"),
        llm_api_key=_env("SAIG_API_KEY"),
        llm_model=_env("SAIG_MODEL"),
        llm_timeout=float(_env("SAIG_TIMEOUT", "120")),
        llm_connect_timeout=float(_env("SAIG_CONNECT_TIMEOUT", "10")),
        llm_vision_model=_env("SAIG_VISION_MODEL"),
        llm_max_concurrency=int(_env("SAIG_MAX_CONCURRENCY", "2")),
        llm_max_retries=int(_env("SAIG_MAX_RETRIES", "2")),
        llm_max_repairs=int(_env("SAIG_MAX_REPAIRS", "2")),
        llm_rate_per_min=int(_env("SAIG_RATE_PER_MIN", "20")),
        llm_max_tokens=int(_env("SAIG_MAX_TOKENS", "8000")),
        # status probe (GET /models, no token cost): timeout, and how long a good / bad result is reused
        llm_probe_timeout=float(_env("SAIG_PROBE_TIMEOUT", "10")),
        # retry backoff: base * 2^(attempt-1) (+ jitter), capped; a gateway Retry-After is honoured up to the cap
        llm_backoff_base=float(_env("SAIG_BACKOFF_BASE", "1")),
        llm_backoff_max=float(_env("SAIG_BACKOFF_MAX", "20")),
        llm_probe_ttl_ok=float(_env("SAIG_PROBE_TTL_OK", "300")),
        llm_probe_ttl_fail=float(_env("SAIG_PROBE_TTL_FAIL", "20")),
        worker_poll=float(_env("WORKER_POLL_SECONDS", "0.5")),
        maintenance_seconds=float(_env("MAINTENANCE_SECONDS", "5")),
        demo_rate_per_ip_hour=int(_env("DEMO_RATE_PER_IP_HOUR", "20")),
        register_rate_per_min=int(_env("REGISTER_RATE_PER_MIN", "240")),
        demo_rate_per_hour=int(_env("DEMO_RATE_PER_HOUR", "60")),
        max_upload_bytes=int(_env("MAX_UPLOAD_BYTES", str(8 * 1024 * 1024))),
        # organiser identity shown on posters, PDFs and notifications
        org_name=_env_or("ORG_NAME", "墨以文化"),
        org_footer=_env_or("ORG_FOOTER", "主办：墨以文化 · 武汉市江岸区"),
        mail_from=_env_or("MAIL_FROM", "墨以文化活动通知 <notice@saig24.local>"),
        # which engine writes plans / copy / summaries: auto = the model when SAIG is configured, else the
        # labelled rules engine. DEMO_ENGINE: judge demo loading; JUDGE_PLAN_ENGINE: judge case 24-01.
        engine_default=_engine(_env_or("ENGINE_DEFAULT", "auto")),
        demo_engine=_engine(_env_or("DEMO_ENGINE", "auto")),
        judge_plan_engine=_engine(_env_or("JUDGE_PLAN_ENGINE", "auto")),
        auto_ai_copy=_env_or("AUTO_AI_COPY", "1") != "0",
        unit_prices_file=Path(_env_or("PLAN_UNIT_PRICES_FILE", str(REPO_ROOT / "backend" / "app" / "data" / "unit_prices.json"))),
    )


def _engine(v: str) -> str:
    v = (v or "auto").strip().lower()
    if v not in ("auto", "llm", "rules"):
        raise ValueError(f"engine setting must be auto | llm | rules, got {v!r}")
    return v


def resolve_engine(setting: str) -> str:
    """auto → 'llm' when the model gateway is configured, else 'rules' (always labelled as such)."""
    s = get_settings()
    if setting == "auto":
        return "llm" if s.llm_configured else "rules"
    return setting
