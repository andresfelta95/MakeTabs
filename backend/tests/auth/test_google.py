import base64
import hashlib
from datetime import timedelta
from urllib.parse import parse_qs

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select, update

from _support import FakeIdP, email_sign_in, google_flow, query
from app.auth import oidc
from app.auth.security import utcnow
from app.config import settings
from app.models.auth import AuthIdentity, AuthSession, OAuthState
from app.models.user import User
from conftest import FRONTEND, make_client

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def idp():
    return FakeIdP()


def error_of(r) -> str | None:
    loc = r.headers["location"]
    return query(loc).get("error") if "/login?" in loc else None


async def test_login_redirect_uses_pkce_state_and_nonce(client):
    r = await client.get("/auth/google/login", params={"next": "/tabs"})
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith(oidc.GOOGLE_AUTH_URL + "?")
    q = query(loc)
    assert q["client_id"] == settings.google_client_id
    assert q["redirect_uri"] == f"{FRONTEND}/api/auth/google/callback"
    assert q["response_type"] == "code"
    assert set(q["scope"].split()) == {"openid", "email", "profile"}
    assert q["code_challenge_method"] == "S256"
    assert len(q["state"]) >= 43 and len(q["nonce"]) >= 43
    # The browser-binding cookie rides along; Apple needs SameSite=None.
    cookie = r.headers["set-cookie"].lower()
    assert cookie.startswith("__host-mt_oauth=") and "samesite=none" in cookie and "secure" in cookie


async def test_success_creates_account_and_session(client, mock_http, idp, db):
    r = await google_flow(client, mock_http, idp, next="/library?x=1")
    assert r.status_code == 302, r.text
    assert r.headers["location"] == f"{FRONTEND}/library?x=1"
    assert "__Host-mt_session=" in r.headers["set-cookie"]

    me = (await client.get("/auth/me")).json()
    assert me["email"] == "ana@example.com"
    assert me["email_verified"] is True
    assert me["display_name"] == "Ana Google"
    assert me["providers"] == ["email", "google"]

    ident = (await db.execute(select(AuthIdentity))).scalar_one()
    assert (ident.provider, ident.subject, ident.user_id) == ("google", "google-sub-1", me["id"])


async def test_pkce_verifier_matches_challenge(client, mock_http, idp):
    r = await client.get("/auth/google/login")
    q = query(r.headers["location"])
    token = idp.id_token(
        iss="https://accounts.google.com", aud=settings.google_client_id, sub="s", nonce=q["nonce"],
        email="p@example.com", email_verified=True, hd="example.com",
    )
    import httpx

    route = mock_http.post(oidc.GOOGLE_TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": token}))
    mock_http.get(oidc.GOOGLE_JWKS_URL).mock(return_value=httpx.Response(200, json=idp.jwks()))
    r = await client.get("/auth/google/callback", params={"code": "the-code", "state": q["state"]})
    assert r.status_code == 302 and error_of(r) is None
    form = {k: v[0] for k, v in parse_qs(route.calls.last.request.content.decode()).items()}
    assert form["code"] == "the-code"
    assert form["grant_type"] == "authorization_code"
    assert form["redirect_uri"] == f"{FRONTEND}/api/auth/google/callback"
    digest = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).decode().rstrip("=")
    assert digest == q["code_challenge"]


async def test_bad_signature_is_rejected(client, mock_http, idp, db):
    forged = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    r = await google_flow(client, mock_http, idp, signing_key=forged)
    assert error_of(r) == "oauth_failed"
    assert "mt_session" not in r.headers.get("set-cookie", "")
    assert (await db.execute(select(User))).first() is None


async def test_wrong_audience_is_rejected(client, mock_http, idp):
    r = await google_flow(client, mock_http, idp, aud="someone-elses-client")
    assert error_of(r) == "oauth_failed"


async def test_wrong_issuer_is_rejected(client, mock_http, idp):
    r = await google_flow(client, mock_http, idp, iss="https://evil.example")
    assert error_of(r) == "oauth_failed"


async def test_expired_token_is_rejected(client, mock_http, idp):
    r = await client.get("/auth/google/login")
    q = query(r.headers["location"])
    token = idp.id_token(
        iss="https://accounts.google.com", aud=settings.google_client_id, sub="s", nonce=q["nonce"],
        email="e@example.com", email_verified=True, ttl=-120,
    )
    import httpx

    mock_http.post(oidc.GOOGLE_TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": token}))
    mock_http.get(oidc.GOOGLE_JWKS_URL).mock(return_value=httpx.Response(200, json=idp.jwks()))
    r = await client.get("/auth/google/callback", params={"code": "c", "state": q["state"]})
    assert error_of(r) == "oauth_failed"


async def test_bad_nonce_is_rejected(client, mock_http, idp):
    r = await google_flow(client, mock_http, idp, nonce="not-the-nonce-we-sent")
    assert error_of(r) == "oauth_failed"


async def test_unverified_email_is_rejected(client, mock_http, idp, db):
    r = await google_flow(client, mock_http, idp, email_verified=False)
    assert error_of(r) == "email_unverified"
    assert (await db.execute(select(User))).first() is None


async def test_token_endpoint_error(client, mock_http, idp):
    import httpx

    r = await client.get("/auth/google/login")
    q = query(r.headers["location"])
    mock_http.post(oidc.GOOGLE_TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    r = await client.get("/auth/google/callback", params={"code": "c", "state": q["state"]})
    assert error_of(r) == "oauth_failed"


async def test_provider_error_param(client):
    r = await client.get("/auth/google/login", params={"next": "/x"})
    q = query(r.headers["location"])
    r = await client.get("/auth/google/callback", params={"error": "access_denied", "state": q["state"]})
    assert r.headers["location"] == f"{FRONTEND}/login?error=oauth_failed&next=%2Fx"


async def test_state_is_single_use_and_must_exist(client, mock_http, idp):
    r = await client.get("/auth/google/callback", params={"code": "c", "state": "made-up"})
    assert error_of(r) == "state_invalid"

    r = await client.get("/auth/google/login")
    q = query(r.headers["location"])
    token = idp.id_token(
        iss="https://accounts.google.com", aud=settings.google_client_id, sub="s1", nonce=q["nonce"],
        email="s@example.com", email_verified=True, hd="example.com",
    )
    import httpx

    mock_http.post(oidc.GOOGLE_TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": token}))
    mock_http.get(oidc.GOOGLE_JWKS_URL).mock(return_value=httpx.Response(200, json=idp.jwks()))
    first = await client.get("/auth/google/callback", params={"code": "c", "state": q["state"]})
    assert error_of(first) is None
    again = await client.get("/auth/google/callback", params={"code": "c", "state": q["state"]})
    assert error_of(again) == "state_invalid"


async def test_expired_state(client, db):
    r = await client.get("/auth/google/login")
    q = query(r.headers["location"])
    await db.execute(update(OAuthState).values(expires_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    r = await client.get("/auth/google/callback", params={"code": "c", "state": q["state"]})
    assert error_of(r) == "state_invalid"


async def test_callback_from_another_browser_is_rejected(client, mock_http, idp, db):
    """Login CSRF: an attacker's callback URL replayed in the victim's browser fails."""
    r = await client.get("/auth/google/login")
    q = query(r.headers["location"])
    async with make_client() as victim:
        r = await victim.get("/auth/google/callback", params={"code": "attacker-code", "state": q["state"]})
    assert error_of(r) == "state_invalid"
    assert (await db.execute(select(AuthSession))).first() is None


async def test_verified_email_links_to_existing_email_account(client, mock_http, idp, outbox, db):
    me = await email_sign_in(client, outbox, "ana@example.com")
    async with make_client() as other:
        r = await google_flow(other, mock_http, idp, email="ANA@example.com")
        assert error_of(r) is None
        me2 = (await other.get("/auth/me")).json()
    assert me2["id"] == me["id"]
    assert me2["providers"] == ["email", "google"]
    assert len((await db.execute(select(User))).all()) == 1


@pytest.mark.parametrize("email, hd, joins", [
    ("ana@gmail.com", None, True),
    ("ana@company.example", "company.example", True),
    ("ana@mail.example", None, False),
    ("ana@notgmail.com", None, False),
])
async def test_only_addresses_google_runs_join_an_account(client, mock_http, idp, outbox, db, email, hd, joins):
    me = await email_sign_in(client, outbox, email)
    async with make_client() as other:
        r = await google_flow(other, mock_http, idp, email=email, hd=hd)
        if joins:
            assert error_of(r) is None
            assert (await other.get("/auth/me")).json()["id"] == me["id"]
        else:
            assert error_of(r) == "email_unverified"
            assert (await other.get("/auth/me")).status_code == 401
    assert len((await db.execute(select(User))).all()) == 1


async def test_other_addresses_do_not_open_an_account(client, mock_http, idp, db):
    r = await google_flow(client, mock_http, idp, email="new@mail.example", hd=None)
    assert error_of(r) == "email_unverified"
    assert (await db.execute(select(User))).first() is None


async def test_linked_google_account_signs_in_whatever_its_address(client, mock_http, idp, outbox):
    me = await email_sign_in(client, outbox, "me@example.com")
    r = await google_flow(client, mock_http, idp, start="/auth/link/google", email="me@mail.example", hd=None)
    assert r.headers["location"] == f"{FRONTEND}/account"
    async with make_client() as other:
        r = await google_flow(other, mock_http, idp, email="me@mail.example", hd=None)
        assert error_of(r) is None
        assert (await other.get("/auth/me")).json()["id"] == me["id"]


async def test_returning_user_is_found_by_subject(client, mock_http, idp):
    await google_flow(client, mock_http, idp, sub="stable-sub", email="first@example.com")
    first = (await client.get("/auth/me")).json()
    await google_flow(client, mock_http, idp, sub="stable-sub", email="changed@example.com")
    second = (await client.get("/auth/me")).json()
    assert first["id"] == second["id"]


async def test_jwks_is_cached(client, mock_http, idp):
    await google_flow(client, mock_http, idp, sub="a", email="a@example.com")
    await google_flow(client, mock_http, idp, sub="b", email="b@example.com")
    jwks_calls = [c for c in mock_http.calls if str(c.request.url) == oidc.GOOGLE_JWKS_URL]
    assert len(jwks_calls) == 1


async def test_unknown_kid_triggers_one_refetch(client, mock_http, idp):
    await google_flow(client, mock_http, idp, sub="a", email="a@example.com")
    rotated = FakeIdP(kid="rotated-kid")
    # Pretend the cache is older than the refetch floor.
    for entry in oidc.jwks_cache._entries.values():
        entry.fetched_at -= 120
    r = await google_flow(client, mock_http, rotated, sub="b", email="b@example.com")
    assert error_of(r) is None


async def test_disabled_provider_is_404_and_reported_false(client, monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", None)
    assert (await client.get("/auth/google/login")).status_code == 404
    assert (await client.get("/auth/google/callback")).status_code == 404
    providers = (await client.get("/auth/providers")).json()
    assert providers == {"email": True, "google": False, "apple": True, "spotify": True}


async def test_oauth_start_rate_limit(client):
    for _ in range(30):
        assert (await client.get("/auth/google/login")).status_code == 302
    r = await client.get("/auth/apple/login")
    assert r.status_code == 429 and r.json() == {"detail": "rate_limited"}
