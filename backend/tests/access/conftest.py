"""
Fixtures for the access/catalog tests (backend-access workstream).

Self-contained on purpose: no shared tests/conftest.py is needed. Needs a
disposable Postgres in DATABASE_URL (see docs in the report / README of the
branch) plus the usual SPOTIFY_* / SESSION_SECRET_KEY / ENCRYPTION_KEY env.

Auth is faked at the contract level: the three dependencies from
app.auth.deps are overridden with functions that implement the documented
behaviour (None / 401 auth_required / 403 spotify_not_linked), so these tests
don't depend on how sessions are stored.
"""

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # backend/ → `import app`

os.environ.setdefault("ENVIRONMENT", "development")  # no secrets needed; before the app is imported

import pytest
import pytest_asyncio
import respx
from fastapi import Depends, HTTPException
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.auth import deps
from app.config import settings
from app.database import Base, get_db
from app.main import app as fastapi_app
from app.models.user import User
from app.routes import tabs as tab_routes
from app.services.spotify_app_client import app_token
from app.services.spotify_client import SPOTIFY_API_BASE, SPOTIFY_TOKEN_URL, user_has_spotify

from .helpers import APP_TOKEN, USER_REFRESHED, spotify_track_json

# ── Database ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def _schema():
    async def create():
        engine = create_async_engine(settings.database_url, poolclass=NullPool)
        async with engine.begin() as conn:
            # Not drop_all: tables without a model (a removed feature's data) may
            # be there too, and their foreign keys would block it.
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(create())
    yield


@pytest_asyncio.fixture
async def engine(_schema):
    # NullPool: every test runs in its own event loop, so never reuse connections.
    eng = create_async_engine(settings.database_url, poolclass=NullPool)
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with eng.begin() as conn:
        # A test that crashes mid-request can leave a connection idle in a
        # transaction (its event loop is gone, so nobody closes it). Drop
        # those so one failure can't block every later TRUNCATE. The
        # database is disposable and only this suite uses it.
        await conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND pid <> pg_backend_pid()"
        ))
        await conn.execute(text("SET LOCAL lock_timeout = '10s'"))
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def sessionmaker(engine):
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def db(sessionmaker):
    async with sessionmaker() as session:
        yield session


@pytest.fixture
def statements(engine):
    """Every SQL statement the app runs during the test (for N+1 checks)."""
    seen: list[str] = []

    def record(conn, cursor, statement, *args):
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    yield seen
    event.remove(engine.sync_engine, "before_cursor_execute", record)


# ── App + fake auth ─────────────────────────────────────────────────────────


class AuthState:
    user_id: str | None = None


@pytest_asyncio.fixture
async def client(sessionmaker):
    state = AuthState()

    async def override_db():
        async with sessionmaker() as session:
            yield session

    async def fake_optional(db: AsyncSession = Depends(get_db)) -> User | None:
        if state.user_id is None:
            return None
        return (await db.execute(select(User).where(User.id == state.user_id))).scalar_one()

    async def fake_current(user: User | None = Depends(fake_optional)) -> User:
        if user is None:
            raise HTTPException(status_code=401, detail="auth_required")
        return user

    async def fake_spotify(user: User = Depends(fake_current)) -> User:
        if not user_has_spotify(user):
            raise HTTPException(status_code=403, detail="spotify_not_linked")
        return user

    fastapi_app.dependency_overrides.update({
        get_db: override_db,
        deps.get_optional_user: fake_optional,
        deps.get_current_user: fake_current,
        deps.require_spotify_user: fake_spotify,
    })
    transport = ASGITransport(app=fastapi_app)
    # Same-origin like the real SPA, so the auth layer's Origin check passes.
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"Origin": settings.frontend_url}
    ) as ac:
        ac.auth_state = state  # type: ignore[attr-defined]
        yield ac
    fastapi_app.dependency_overrides.clear()


# ── Pipeline + Spotify fakes ────────────────────────────────────────────────


@pytest.fixture
def pipeline(monkeypatch):
    """Replaces the pipeline entry point; records every scheduled job."""
    calls: list[tuple[str, str]] = []

    async def fake_tab_job(job_id, title, artist, duration_ms):
        calls.append(("tab", job_id))

    monkeypatch.setattr(tab_routes, "process_tab_job", fake_tab_job)
    return calls


@pytest.fixture(autouse=True)
def _fresh_app_token():
    app_token.reset()
    yield
    app_token.reset()


def _token_endpoint(request):
    body = request.content.decode()
    if "grant_type=client_credentials" in body:
        return Response(200, json={"access_token": APP_TOKEN, "token_type": "Bearer", "expires_in": 3600})
    if "grant_type=refresh_token" in body:
        return Response(200, json={"access_token": USER_REFRESHED, "token_type": "Bearer", "expires_in": 3600})
    return Response(400, json={"error": "unsupported_grant_type"})


@pytest.fixture
def spotify():
    """respx router standing in for Spotify. Unmocked hosts raise, so stray calls fail loudly."""
    with respx.mock(assert_all_called=False) as router:
        router.post(SPOTIFY_TOKEN_URL, name="token").mock(side_effect=_token_endpoint)
        router.get(url__regex=rf"{SPOTIFY_API_BASE}/tracks/(?P<tid>[^/?]+)", name="track").mock(
            side_effect=lambda request, tid: Response(200, json=spotify_track_json(tid))
        )
        router.get(f"{SPOTIFY_API_BASE}/search", name="search").mock(
            return_value=Response(200, json={"tracks": {
                "items": [spotify_track_json("s1", "Found", "Someone")],
                "total": 1, "limit": 10, "offset": 0,
            }})
        )
        router.get(f"{SPOTIFY_API_BASE}/me/playlists", name="playlists").mock(
            return_value=Response(200, json={
                "items": [{"id": "p1", "name": "Mine", "tracks": {"total": 3}, "images": []}],
                "total": 1, "limit": 20, "offset": 0,
            })
        )
        router.get(url__regex=rf"{SPOTIFY_API_BASE}/playlists/[^/]+/items", name="playlist_tracks").mock(
            return_value=Response(200, json={
                "items": [{"item": spotify_track_json("pt1")}], "total": 1, "limit": 20, "offset": 0,
            })
        )
        yield router
