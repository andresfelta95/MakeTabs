import asyncio

import pytest
from sqlalchemy import select

from _support import FakeIdP, email_sign_in, google_flow, query, spotify_flow
from app.models.auth import AuthIdentity
from app.models.user import User
from app.services.crypto import decrypt
from conftest import FRONTEND, make_client

pytestmark = pytest.mark.asyncio(loop_scope="session")

COOKIE = "__Host-mt_session"


@pytest.fixture
def idp():
    return FakeIdP()


# ---------------------------------------------------------------- Spotify


async def test_spotify_sign_in_keeps_contract_and_writes_identity(client, mock_http, db):
    r = await spotify_flow(client, mock_http, params={"next": "/playlists"})
    assert r.status_code == 200, r.text
    me = r.json()
    assert set(me) == {
        "id", "display_name", "email", "email_verified", "providers", "has_spotify", "spotify_id", "created_at"
    }
    assert me["spotify_id"] == "spotify-user-1"
    assert me["has_spotify"] is True
    assert me["providers"] == ["spotify"]
    assert me["email"] == "ana@example.com" and me["email_verified"] is False
    assert r.headers["x-next-path"] == "/playlists"
    assert (await client.get("/auth/me")).status_code == 200

    user = (await db.execute(select(User))).scalar_one()
    assert user.access_token_enc.startswith("v2:") and decrypt(user.access_token_enc) == "sp-access"
    assert decrypt(user.refresh_token_enc) == "sp-refresh"
    assert user.email_normalized is None
    ident = (await db.execute(select(AuthIdentity))).scalar_one()
    assert (ident.provider, ident.subject, ident.user_id) == ("spotify", "spotify-user-1", user.id)


async def test_spotify_alias_route(client):
    r = await client.get("/auth/spotify/login")
    assert r.status_code == 302 and r.headers["location"].startswith("https://accounts.spotify.com/authorize?")
    assert query(r.headers["location"])["redirect_uri"] == f"{FRONTEND}/callback"


async def test_spotify_state_mismatch(client):
    await client.get("/auth/login")
    r = await client.post("/auth/exchange", json={"code": "c", "state": "forged"})
    assert r.status_code == 400 and r.json() == {"detail": "State mismatch"}


async def test_spotify_exchange_from_another_browser_fails(client, mock_http):
    r = await client.get("/auth/login")
    state = query(r.headers["location"])["state"]
    async with make_client() as victim:
        r = await victim.post("/auth/exchange", json={"code": "c", "state": state})
    assert r.status_code == 400


async def test_spotify_never_auto_links_by_email(client, mock_http, outbox, db):
    email_user = await email_sign_in(client, outbox, "ana@example.com")
    async with make_client() as other:
        r = await spotify_flow(other, mock_http, email="ana@example.com")
        assert r.status_code == 200
        assert r.json()["id"] != email_user["id"]
    assert len((await db.execute(select(User))).all()) == 2


async def test_returning_spotify_user_same_account(client, mock_http):
    first = (await spotify_flow(client, mock_http)).json()
    second = (await spotify_flow(client, mock_http)).json()
    assert first["id"] == second["id"]


async def test_link_spotify_to_email_account(client, mock_http, outbox):
    me = await email_sign_in(client, outbox, "e@example.com")
    cookie_before = client.cookies.get(COOKIE)
    r = await spotify_flow(client, mock_http, start="/auth/link/spotify", spotify_id="sp-linked")
    assert r.status_code == 200, r.text
    linked = r.json()
    assert linked["id"] == me["id"]
    assert linked["providers"] == ["email", "spotify"]
    assert linked["has_spotify"] is True
    assert "set-cookie" not in r.headers  # linking keeps the current session
    assert client.cookies.get(COOKIE) == cookie_before

    # `?link=1` on the legacy route does the same; needs a session.
    async with make_client() as guest:
        r = await guest.get("/auth/login", params={"link": "1"})
        assert r.status_code == 401 and r.json() == {"detail": "auth_required"}


async def test_link_spotify_already_owned_by_someone_else(client, mock_http, outbox):
    async with make_client() as owner:
        await spotify_flow(owner, mock_http, spotify_id="taken")
    await email_sign_in(client, outbox, "late@example.com")
    r = await spotify_flow(client, mock_http, start="/auth/link/spotify", spotify_id="taken")
    assert r.status_code == 409 and r.json() == {"detail": "already_linked"}


# ---------------------------------------------------------------- Google linking


async def test_link_google_with_different_email(client, mock_http, idp, outbox, db):
    me = await email_sign_in(client, outbox, "main@example.com")
    r = await google_flow(client, mock_http, idp, start="/auth/link/google", email="other@gmail.example")
    assert r.status_code == 302
    assert r.headers["location"] == f"{FRONTEND}/account"
    now = (await client.get("/auth/me")).json()
    assert now["id"] == me["id"]
    assert now["providers"] == ["email", "google"]
    assert now["email"] == "main@example.com"  # the account's verified email is kept
    # And the Google account now signs in to the same user.
    async with make_client() as fresh:
        await google_flow(fresh, mock_http, idp, email="other@gmail.example")
        assert (await fresh.get("/auth/me")).json()["id"] == me["id"]


async def test_link_google_owned_by_another_user(client, mock_http, idp, outbox):
    async with make_client() as owner:
        await google_flow(owner, mock_http, idp, sub="owned-sub", email="owner@example.com")
    await email_sign_in(client, outbox, "me@example.com")
    r = await google_flow(client, mock_http, idp, start="/auth/link/google", sub="owned-sub", email="owner@example.com")
    assert query(r.headers["location"])["error"] == "already_linked"
    # A failed link returns the signed-in user to their account page, not to /login.
    assert r.headers["location"].startswith(f"{FRONTEND}/account?error=")


@pytest.mark.parametrize("now", ["someone else", "nobody"])
@pytest.mark.parametrize("provider", ["google", "spotify"])
async def test_link_only_finishes_for_the_user_who_started_it(client, mock_http, idp, outbox, db, provider, now):
    await email_sign_in(client, outbox, "first@example.com")

    async def switch():
        binding = client.cookies.get("__Host-mt_oauth")
        if now == "nobody":
            await client.post("/auth/logout")
        else:
            await email_sign_in(client, outbox, "second@example.com")
        # The session decides, even in a browser that still has the binding cookie.
        client.cookies.set("__Host-mt_oauth", binding, domain="testserver.local", path="/")

    if provider == "google":
        r = await google_flow(client, mock_http, idp, start="/auth/link/google", between=switch)
        assert r.headers["location"] == f"{FRONTEND}/login?error=state_invalid"
    else:
        r = await spotify_flow(client, mock_http, start="/auth/link/spotify", between=switch)
        assert r.status_code == 400 and r.json() == {"detail": "State mismatch"}
    assert (await db.execute(select(AuthIdentity))).first() is None


async def test_link_requires_sign_in_and_known_provider(client):
    r = await client.get("/auth/link/google")
    assert r.status_code == 401 and r.json() == {"detail": "auth_required"}


async def test_link_unknown_provider_404(client, outbox):
    await email_sign_in(client, outbox, "p@example.com")
    assert (await client.get("/auth/link/facebook")).status_code == 404


# ---------------------------------------------------------------- unlinking


async def test_cannot_remove_last_sign_in_method(client, mock_http, idp):
    await google_flow(client, mock_http, idp, email="solo@example.com")
    me = (await client.get("/auth/me")).json()
    # Google's verified email counts as the email method too.
    assert me["providers"] == ["email", "google"]
    r = await client.delete("/auth/identities/email")
    assert r.status_code == 200 and r.json()["providers"] == ["google"]
    r = await client.delete("/auth/identities/google")
    assert r.status_code == 409 and r.json() == {"detail": "last_sign_in_method"}


async def test_two_removals_at_once_leave_one_method(client, mock_http, idp):
    await google_flow(client, mock_http, idp, email="two@example.com")
    replies = await asyncio.gather(*(client.delete(f"/auth/identities/{m}") for m in ("email", "google")))
    assert sorted(r.status_code for r in replies) == [200, 409]
    assert len((await client.get("/auth/me")).json()["providers"]) == 1


async def test_spotify_only_user_cannot_unlink_spotify(client, mock_http):
    await spotify_flow(client, mock_http)
    r = await client.delete("/auth/identities/spotify")
    assert r.status_code == 409 and r.json() == {"detail": "last_sign_in_method"}


async def test_unlink_spotify_when_email_exists(client, mock_http, outbox, db):
    await email_sign_in(client, outbox, "both@example.com")
    await spotify_flow(client, mock_http, start="/auth/link/spotify")
    r = await client.delete("/auth/identities/spotify")
    assert r.status_code == 200
    me = r.json()
    assert me["providers"] == ["email"] and me["has_spotify"] is False and me["spotify_id"] is None
    user = (await db.execute(select(User))).scalar_one()
    await db.refresh(user)
    assert user.refresh_token_enc is None and user.access_token_enc is None
    assert (await db.execute(select(AuthIdentity))).first() is None


async def test_unlink_not_linked(client, outbox):
    await email_sign_in(client, outbox, "n@example.com")
    r = await client.delete("/auth/identities/google")
    assert r.status_code == 404 and r.json() == {"detail": "not_linked"}
    r = await client.delete("/auth/identities/myspace")
    assert r.status_code == 404
