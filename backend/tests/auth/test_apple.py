"""Sign in with Apple, end to end against a mocked Apple (no real credentials exist yet)."""

import json
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from sqlalchemy import select

from _support import FakeIdP, email_sign_in, query
from app.auth import oidc
from app.config import settings
from app.models.auth import AuthIdentity
from conftest import APPLE_CLIENT_KEY, FRONTEND, make_client

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
def idp():
    return FakeIdP(kid="apple-kid")


async def apple_flow(
    client,
    mock_http,
    idp,
    *,
    sub="001234.abcdef.0001",
    email="xyz@privaterelay.appleid.com",
    email_verified="true",
    is_private_email="true",
    aud=None,
    user_json: dict | None = None,
    next: str | None = None,
    start: str = "/auth/apple/login",
    between=None,
):
    r = await client.get(start, params={"next": next} if next else {})
    assert r.status_code == 302, r.text
    q = query(r.headers["location"])
    token = idp.id_token(
        iss=oidc.APPLE_ISSUER,
        aud=aud or settings.apple_client_id,
        sub=sub,
        nonce=q["nonce"],
        email=email,
        email_verified=email_verified,
        is_private_email=is_private_email,
        nonce_supported=True,
    )
    token_route = mock_http.post(oidc.APPLE_TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"id_token": token, "access_token": "a", "token_type": "Bearer"})
    )
    mock_http.get(oidc.APPLE_JWKS_URL).mock(return_value=httpx.Response(200, json=idp.jwks()))
    form = {"code": "apple-code", "state": q["state"]}
    if user_json is not None:
        form["user"] = json.dumps(user_json)
    if between:
        await between()
    # Apple posts cross-site: no Origin from our site and no SameSite=Lax session
    # cookie, but the browser-binding cookie is sent.
    binding = client.cookies.get("__Host-mt_oauth")
    async with httpx.AsyncClient(
        transport=client._transport, base_url="https://testserver",
        headers={"Origin": "https://appleid.apple.com"}, cookies={"__Host-mt_oauth": binding} if binding else None,
    ) as apple_post:
        resp = await apple_post.post("/auth/apple/callback", data=form)
        client.cookies.update(apple_post.cookies)
    return resp, token_route


async def test_login_redirect_is_form_post_with_name_email_scope(client):
    r = await client.get("/auth/apple/login", params={"next": "/x"})
    q = query(r.headers["location"])
    assert r.headers["location"].startswith(oidc.APPLE_AUTH_URL + "?")
    assert q["response_mode"] == "form_post"
    assert q["scope"] == "name email"
    assert q["client_id"] == settings.apple_client_id
    assert q["redirect_uri"] == f"{FRONTEND}/api/auth/apple/callback"
    assert q["code_challenge_method"] == "S256" and q["nonce"] and q["state"]


async def test_first_sign_in_saves_name_and_private_relay_email(client, mock_http, idp, db):
    r, _ = await apple_flow(
        client, mock_http, idp, next="/library",
        user_json={"name": {"firstName": "Ana", "lastName": "Apple"}, "email": "xyz@privaterelay.appleid.com"},
    )
    assert r.status_code == 303, r.text
    assert r.headers["location"] == f"{FRONTEND}/library"
    assert "__Host-mt_session=" in r.headers["set-cookie"]
    me = (await client.get("/auth/me")).json()
    assert me["display_name"] == "Ana Apple"
    assert me["email"] == "xyz@privaterelay.appleid.com"
    assert me["providers"] == ["email", "apple"]
    ident = (await db.execute(select(AuthIdentity))).scalar_one()
    assert ident.provider == "apple" and ident.email_is_private is True

    # Later sign-ins carry no `user`; the saved name stays.
    async with make_client() as later:
        r, _ = await apple_flow(later, mock_http, idp)
        assert r.status_code == 303
        again = (await later.get("/auth/me")).json()
    assert again["id"] == me["id"] and again["display_name"] == "Ana Apple"


async def test_client_secret_is_es256_jwt_from_p8(client, mock_http, idp):
    r, token_route = await apple_flow(client, mock_http, idp)
    assert r.status_code == 303
    form = {k: v[0] for k, v in parse_qs(token_route.calls.last.request.content.decode()).items()}
    assert form["client_id"] == settings.apple_client_id
    assert form["redirect_uri"] == f"{FRONTEND}/api/auth/apple/callback"
    assert form["code_verifier"]
    secret = form["client_secret"]
    header = jwt.get_unverified_header(secret)
    assert header["alg"] == "ES256" and header["kid"] == settings.apple_key_id
    claims = jwt.decode(secret, APPLE_CLIENT_KEY.public_key(), algorithms=["ES256"], audience="https://appleid.apple.com")
    assert claims["iss"] == settings.apple_team_id
    assert claims["sub"] == settings.apple_client_id
    assert 0 < claims["exp"] - claims["iat"] <= 15777000  # Apple's 6-month cap


async def test_wrong_audience_redirects_with_303_error(client, mock_http, idp):
    r, _ = await apple_flow(client, mock_http, idp, aud="com.someone.else")
    assert r.status_code == 303
    assert r.headers["location"] == f"{FRONTEND}/login?error=oauth_failed"


async def test_unverified_email_is_rejected(client, mock_http, idp):
    r, _ = await apple_flow(client, mock_http, idp, email="a@example.com", email_verified="false")
    assert query(r.headers["location"])["error"] == "email_unverified"


async def test_bad_signature_is_rejected(client, mock_http, idp):
    other = FakeIdP(kid="apple-kid")  # same kid, different key
    r = await client.get("/auth/apple/login")
    q = query(r.headers["location"])
    forged = other.id_token(
        iss=oidc.APPLE_ISSUER, aud=settings.apple_client_id, sub="s", nonce=q["nonce"],
        email="a@example.com", email_verified="true",
    )
    mock_http.post(oidc.APPLE_TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": forged}))
    mock_http.get(oidc.APPLE_JWKS_URL).mock(return_value=httpx.Response(200, json=idp.jwks()))
    r = await client.post("/auth/apple/callback", data={"code": "c", "state": q["state"]})
    assert r.status_code == 303 and query(r.headers["location"])["error"] == "oauth_failed"


async def test_user_cancel(client):
    r = await client.get("/auth/apple/login")
    q = query(r.headers["location"])
    r = await client.post("/auth/apple/callback", data={"error": "user_cancelled_authorize", "state": q["state"]})
    assert r.status_code == 303 and query(r.headers["location"])["error"] == "oauth_failed"


async def test_apple_disabled_without_config(client, monkeypatch):
    monkeypatch.setattr(settings, "apple_private_key", None)
    assert (await client.get("/auth/apple/login")).status_code == 404
    assert (await client.post("/auth/apple/callback", data={})).status_code == 404
    assert (await client.get("/auth/providers")).json()["apple"] is False


@pytest.mark.parametrize("email, joins", [
    ("ana@icloud.com", True), ("ana@privaterelay.appleid.com", True), ("ana@mail.example", False),
])
async def test_only_addresses_apple_runs_join_an_account(client, mock_http, idp, outbox, email, joins):
    me = await email_sign_in(client, outbox, email)
    async with make_client() as other:
        r, _ = await apple_flow(other, mock_http, idp, email=email, is_private_email=None)
        if joins:
            assert (await other.get("/auth/me")).json()["id"] == me["id"]
        else:
            assert query(r.headers["location"])["error"] == "email_unverified"


async def test_link_apple(client, mock_http, idp, outbox):
    await email_sign_in(client, outbox, "me@example.com")
    r, _ = await apple_flow(client, mock_http, idp, start="/auth/link/apple")
    assert r.headers["location"] == f"{FRONTEND}/account"
    assert (await client.get("/auth/me")).json()["providers"] == ["email", "apple"]


@pytest.mark.parametrize("now", ["someone else", "nobody"])
async def test_link_ends_when_the_browser_signs_in_or_out(client, mock_http, idp, outbox, db, now):
    await email_sign_in(client, outbox, "first@example.com")

    async def switch():
        if now == "nobody":
            await client.post("/auth/logout")
        else:
            await email_sign_in(client, outbox, "second@example.com")

    r, _ = await apple_flow(client, mock_http, idp, start="/auth/link/apple", between=switch)
    assert query(r.headers["location"])["error"] == "state_invalid"
    assert (await db.execute(select(AuthIdentity))).first() is None
