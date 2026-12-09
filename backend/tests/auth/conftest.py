"""
Test setup for tests/auth (tests/access has its own, self-contained).

Runs against a disposable PostgreSQL given by DATABASE_URL (an admin URL;
the suite creates and drops its own databases on that server). Every other
setting gets a dummy value here, *before* the app is imported.

    pytest -q tests/auth   (run the suites separately: ./run_tests.sh)
"""

from __future__ import annotations

import asyncio
import base64
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BACKEND_DIR))

FRONTEND = "https://tabs.example.test"
TEST_DB = "mt_auth_test"
MIGRATION_DB = "mt_auth_migration"

_ADMIN_URL = os.environ.get("DATABASE_URL", "postgresql+asyncpg://postgres:test@localhost:5432/postgres")
if not _ADMIN_URL.startswith("postgresql"):
    raise RuntimeError("tests need a disposable PostgreSQL in DATABASE_URL")


def db_url(name: str) -> str:
    parts = urlsplit(_ADMIN_URL)
    return urlunsplit(parts._replace(path=f"/{name}"))


def _b64key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


APPLE_CLIENT_KEY = ec.generate_private_key(ec.SECP256R1())
LEGACY_FERNET_KEY = Fernet.generate_key().decode()

TEST_ENV = {
    "DATABASE_URL": db_url(TEST_DB),
    "ENVIRONMENT": "production",
    "FRONTEND_URL": FRONTEND,
    "SPOTIFY_CLIENT_ID": "spotify-client-id",
    "SPOTIFY_CLIENT_SECRET": "spotify-client-secret",
    "SPOTIFY_REDIRECT_URI": f"{FRONTEND}/callback",
    "ENCRYPTION_KEY": LEGACY_FERNET_KEY,
    "ENCRYPTION_KEY_V2": _b64key(),
    "AUTH_PEPPER": _b64key(),
    "RESEND_API_KEY": "re_test_dummy",
    "EMAIL_FROM": "MakeTabs <login@example.test>",
    "GOOGLE_CLIENT_ID": "google-client-id.apps.example",
    "GOOGLE_CLIENT_SECRET": "google-client-secret",
    "APPLE_CLIENT_ID": "test.maketabs.web",
    "APPLE_TEAM_ID": "TEAM123456",
    "APPLE_KEY_ID": "APPLEKEY01",
    # One line with literal "\n", the way it usually sits in an env file.
    "APPLE_PRIVATE_KEY": APPLE_CLIENT_KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode().strip().replace("\n", "\\n"),
}
os.environ.update(TEST_ENV)


async def recreate_databases(*names: str) -> None:
    import asyncpg

    parts = urlsplit(_ADMIN_URL.replace("postgresql+asyncpg", "postgresql"))
    conn = await asyncpg.connect(
        user=parts.username, password=parts.password, host=parts.hostname, port=parts.port or 5432,
        database=parts.path.lstrip("/") or "postgres",
    )
    try:
        for name in names:
            await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()


asyncio.run(recreate_databases(TEST_DB, MIGRATION_DB))


def run_alembic(*args: str, database: str = TEST_DB) -> subprocess.CompletedProcess:
    env = dict(os.environ, DATABASE_URL=db_url(database))
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True
    )
    if proc.returncode != 0:
        raise AssertionError(f"alembic {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
    return proc


# The schema under test is built by the real migrations, not create_all.
run_alembic("upgrade", "head")

from app.auth import oidc  # noqa: E402
from app.database import AsyncSessionLocal, Base, engine  # noqa: E402
import app.models as _models  # noqa: E402,F401
import app.routes.auth as auth_routes  # noqa: E402
from app.main import app  # noqa: E402


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def clean_db():
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.exec_driver_sql(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")
    oidc.jwks_cache.clear()
    yield


@pytest_asyncio.fixture(loop_scope="session")
async def db():
    async with AsyncSessionLocal() as session:
        yield session


class Outbox(list):
    """Sign-in emails captured instead of calling Resend."""

    def last_for(self, email: str) -> dict:
        for msg in reversed(self):
            if msg["to"] == email:
                return msg
        raise AssertionError(f"no email sent to {email}")


@pytest.fixture
def outbox(monkeypatch) -> Outbox:
    box = Outbox()

    async def fake_send(to: str, code: str, link: str) -> None:
        box.append({"to": to, "code": code, "link": link})

    monkeypatch.setattr(auth_routes, "send_login_email", fake_send)
    return box


def make_client(**headers):
    import httpx

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://testserver",
        headers={"Origin": FRONTEND, **headers},
    )


@pytest.fixture
def mock_http():
    """respx router for outbound httpx calls (Google/Apple/Spotify/Resend). The ASGI app is untouched."""
    import respx

    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest_asyncio.fixture(loop_scope="session")
async def client():
    async with make_client() as c:
        yield c
