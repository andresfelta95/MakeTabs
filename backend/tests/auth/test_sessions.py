from datetime import timedelta

import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import select, update

from _support import email_sign_in
from app.auth.deps import get_current_user, get_optional_user, require_spotify_user
from app.auth.security import sha256_hex, utcnow
from app.models.auth import AuthSession
from conftest import make_client

pytestmark = pytest.mark.asyncio(loop_scope="session")

COOKIE = "__Host-mt_session"


async def test_guest_gets_401_auth_required(client):
    r = await client.get("/auth/me")
    assert r.status_code == 401 and r.json() == {"detail": "auth_required"}


async def test_only_token_hash_is_stored(client, outbox, db):
    await email_sign_in(client, outbox, "h@example.com")
    token = client.cookies.get(COOKIE)
    assert len(token) >= 43
    rows = (await db.execute(select(AuthSession))).scalars().all()
    assert len(rows) == 1
    assert rows[0].token_hash == sha256_hex(token)
    assert rows[0].expires_at - rows[0].created_at == timedelta(days=30)


async def test_rotation_on_every_sign_in(client, outbox):
    await email_sign_in(client, outbox, "rot@example.com")
    first = client.cookies.get(COOKIE)
    await email_sign_in(client, outbox, "rot@example.com")
    second = client.cookies.get(COOKIE)
    assert first != second
    # The session the browser presented at sign-in is revoked.
    async with make_client() as other:
        other.cookies.set(COOKIE, first)
        assert (await other.get("/auth/me")).status_code == 401
        other.cookies.set(COOKIE, second)
        assert (await other.get("/auth/me")).status_code == 200


async def test_absolute_expiry(client, outbox, db):
    await email_sign_in(client, outbox, "abs@example.com")
    await db.execute(update(AuthSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    assert (await client.get("/auth/me")).status_code == 401


async def test_idle_expiry(client, outbox, db):
    await email_sign_in(client, outbox, "idle@example.com")
    await db.execute(update(AuthSession).values(last_seen_at=utcnow() - timedelta(days=7, minutes=1)))
    await db.commit()
    assert (await client.get("/auth/me")).status_code == 401


async def test_last_seen_touched_at_most_once_a_minute(client, outbox, db):
    await email_sign_in(client, outbox, "seen@example.com")
    before = (await db.execute(select(AuthSession.last_seen_at))).scalar_one()
    await client.get("/auth/me")
    await client.get("/auth/me")
    db.expire_all()
    assert (await db.execute(select(AuthSession.last_seen_at))).scalar_one() == before

    old = utcnow() - timedelta(minutes=2)
    await db.execute(update(AuthSession).values(last_seen_at=old))
    await db.commit()
    await client.get("/auth/me")
    db.expire_all()
    assert (await db.execute(select(AuthSession.last_seen_at))).scalar_one() > old + timedelta(minutes=1)


async def test_logout_post_revokes_and_clears_cookie(client, outbox, db):
    await email_sign_in(client, outbox, "out@example.com")
    token = client.cookies.get(COOKIE)
    r = await client.post("/auth/logout")
    assert r.status_code == 200 and r.json() == {"message": "Logged out"}
    assert COOKIE in r.headers["set-cookie"] and "max-age=0" in r.headers["set-cookie"].lower()
    row = (await db.execute(select(AuthSession).where(AuthSession.token_hash == sha256_hex(token)))).scalar_one()
    assert row.revoked_at is not None
    async with make_client() as other:
        other.cookies.set(COOKIE, token)
        assert (await other.get("/auth/me")).status_code == 401


async def test_logout_get_kept_for_old_clients(client, outbox):
    await email_sign_in(client, outbox, "oldclient@example.com")
    token = client.cookies.get(COOKIE)
    assert (await client.get("/auth/logout")).status_code == 200
    async with make_client() as other:
        other.cookies.set(COOKIE, token)
        assert (await other.get("/auth/me")).status_code == 401


async def test_session_list_revoke_one_and_sign_out_everywhere(outbox):
    async with make_client(**{"User-Agent": "laptop"}) as a, make_client(**{"User-Agent": "phone"}) as b, \
            make_client(**{"User-Agent": "tablet"}) as c:
        for cl in (a, b, c):
            await email_sign_in(cl, outbox, "multi@example.com")

        r = await a.get("/auth/sessions")
        sessions = r.json()
        assert len(sessions) == 3
        assert [s["current"] for s in sessions].count(True) == 1
        current = next(s for s in sessions if s["current"])
        assert current["user_agent"] == "laptop"
        assert set(sessions[0]) == {"id", "created_at", "last_seen_at", "user_agent", "current"}

        phone = next(s for s in sessions if s["user_agent"] == "phone")
        assert (await a.delete(f"/auth/sessions/{phone['id']}")).status_code == 204
        assert (await b.get("/auth/me")).status_code == 401
        assert (await a.delete(f"/auth/sessions/{phone['id']}")).status_code == 404

        r = await a.post("/auth/sessions/revoke-others")
        assert r.status_code == 200 and r.json() == {"revoked": 1}
        assert (await c.get("/auth/me")).status_code == 401
        assert (await a.get("/auth/me")).status_code == 200
        assert len((await a.get("/auth/sessions")).json()) == 1


async def test_cannot_revoke_someone_elses_session(outbox):
    async with make_client() as a, make_client() as b:
        await email_sign_in(a, outbox, "a1@example.com")
        await email_sign_in(b, outbox, "b1@example.com")
        b_session = (await b.get("/auth/sessions")).json()[0]["id"]
        assert (await a.delete(f"/auth/sessions/{b_session}")).status_code == 404
        assert (await b.get("/auth/me")).status_code == 200


async def test_revoking_current_session_clears_cookie(client, outbox):
    await email_sign_in(client, outbox, "self@example.com")
    sid = (await client.get("/auth/sessions")).json()[0]["id"]
    r = await client.delete(f"/auth/sessions/{sid}")
    assert r.status_code == 204 and "max-age=0" in r.headers["set-cookie"].lower()


async def test_garbage_cookie_is_a_guest(client):
    client.cookies.set(COOKIE, "x" * 500)
    assert (await client.get("/auth/me")).status_code == 401
    client.cookies.set(COOKIE, "not-a-real-token")
    assert (await client.get("/auth/me")).status_code == 401


async def test_dependency_contract(outbox):
    """get_optional_user / get_current_user / require_spotify_user keep their error bodies."""
    probe = FastAPI()

    @probe.get("/optional")
    async def optional(user=Depends(get_optional_user)):
        return {"user": user.id if user else None}

    @probe.get("/current")
    async def current(user=Depends(get_current_user)):
        return {"user": user.id}

    @probe.get("/spotify")
    async def spotify(user=Depends(require_spotify_user)):
        return {"user": user.id}

    import httpx

    async with make_client() as real:
        me = await email_sign_in(real, outbox, "deps@example.com")
        token = real.cookies.get(COOKIE)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=probe), base_url="https://testserver") as c:
        assert (await c.get("/optional")).json() == {"user": None}
        r = await c.get("/current")
        assert r.status_code == 401 and r.json() == {"detail": "auth_required"}
        r = await c.get("/spotify")
        assert r.status_code == 401 and r.json() == {"detail": "auth_required"}

        c.cookies.set(COOKIE, token)
        assert (await c.get("/optional")).json() == {"user": me["id"]}
        assert (await c.get("/current")).json() == {"user": me["id"]}
        r = await c.get("/spotify")
        assert r.status_code == 403 and r.json() == {"detail": "spotify_not_linked"}


async def test_legacy_import_path_still_works():
    from app.routes.auth import get_current_user as legacy

    assert legacy is get_current_user
