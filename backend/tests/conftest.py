"""Isolated test environment: own temp DATA_DIR (DB + files), own local SMTP
sink on 7244/7245, settings never read the developer .env."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="saig24-pytest-"))
os.environ.update({
    "APP_ENV": "pytest", "DATA_DIR": str(TMP), "SAIG24_SKIP_DOTENV": "1", "SMTP_HOST": "127.0.0.1", "SMTP_PORT": "7244",
    "MAILBOX_API": "http://127.0.0.1:7245", "SMTP_MODE": "local-sink", "ORGANIZER_USERNAME": "linqing", "ORGANIZER_PASSWORD": "pytest-pass",
    "PUBLIC_BASE_URL": "http://127.0.0.1:6124", "BACKOFF_BASE_SECONDS": "0", "REGISTER_RATE_PER_MIN": "10000", "DEMO_RATE_PER_HOUR": "10000", "DEMO_RATE_PER_IP_HOUR": "10000",
    "SAIG_BASE_URL": "", "SAIG_API_KEY": "", "SAIG_MODEL": "",
})
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import pytest  # noqa: E402


def _free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="session", autouse=True)
def migrated():
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")
    from app.seed import main as seed
    assert seed() == 0
    yield


@pytest.fixture(scope="session")
def sink():
    assert _free(7244) and _free(7245), "ports 7244/7245 busy"
    env = dict(os.environ, SINK_SMTP_PORT="7244", SINK_HTTP_PORT="7245")
    p = subprocess.Popen([sys.executable, "-m", "app.mailsink"], cwd=str(BACKEND), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    import httpx
    for _ in range(60):
        try:
            if httpx.get("http://127.0.0.1:7245/api/health", timeout=0.5).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        p.kill()
        raise RuntimeError("sink did not start")
    yield p
    p.terminate()
    p.wait(5)


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.ratelimit import reset
    reset()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def demo(client):
    r = client.post("/api/v1/demo/sessions")
    assert r.status_code == 201, r.text
    d = r.json()
    d["h"] = {"Authorization": f"Bearer {d['token']}"}
    return d


def worker_drain(rounds: int = 5):
    from app.worker import run_once
    for _ in range(rounds):
        run_once("pytest")
