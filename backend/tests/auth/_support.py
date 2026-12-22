"""Helpers for the auth tests: a fake OIDC provider and sign-in shortcuts."""

from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth import oidc
from app.config import settings

SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_ME_URL = "https://api.spotify.com/v1/me"


def query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


class FakeIdP:
    """An RSA signing key served as a JWKS, like Google's and Apple's."""

    def __init__(self, kid: str = "test-kid-1"):
        self.kid = kid
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def jwks(self) -> dict:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid=self.kid, use="sig", alg="RS256")
        return {"keys": [jwk]}

    def id_token(self, *, signing_key=None, ttl: int = 600, **claims) -> str:
        now = int(time.time())
        body = {"iat": now, "exp": now + ttl, **claims}
        body = {k: v for k, v in body.items() if v is not None}
        return jwt.encode(body, signing_key or self.key, algorithm="RS256", headers={"kid": self.kid})


async def email_sign_in(client: httpx.AsyncClient, outbox, email: str) -> dict:
    r = await client.post("/auth/email/start", json={"email": email})
    assert r.status_code == 202, r.text
    code = outbox.last_for(email.strip().lower())["code"]
    r = await client.post("/auth/email/verify", json={"email": email, "code": code})
    assert r.status_code == 200, r.text
    return r.json()


async def google_flow(
    client: httpx.AsyncClient,
    mock_http,
    idp: FakeIdP,
    *,
    start: str = "/auth/google/login",
    next: str | None = None,
    sub: str = "google-sub-1",
    email: str | None = "ana@example.com",
    email_verified=True,
    aud: str | None = None,
    iss: str = "https://accounts.google.com",
    nonce: str | None = None,
    signing_key=None,
    name: str | None = "Ana Google",
    hd: str | None = "example.com",
    between=None,
) -> httpx.Response:
    """Start a Google sign-in, have the fake IdP issue an ID token, and hit the callback.

    The account is a Workspace one unless `hd` is None; `between` runs before the callback.
    """
    params = {"next": next} if next else {}
    r = await client.get(start, params=params)
    assert r.status_code == 302, r.text
    q = query(r.headers["location"])
    token = idp.id_token(
        iss=iss,
        aud=aud or settings.google_client_id,
        sub=sub,
        nonce=nonce or q["nonce"],
        email=email,
        email_verified=email_verified,
        name=name,
        hd=hd,
        signing_key=signing_key,
    )
    mock_http.post(oidc.GOOGLE_TOKEN_URL).mock(return_value=httpx.Response(200, json={"id_token": token}))
    mock_http.get(oidc.GOOGLE_JWKS_URL).mock(return_value=httpx.Response(200, json=idp.jwks()))
    if between:
        await between()
    return await client.get("/auth/google/callback", params={"code": "auth-code", "state": q["state"]})


async def spotify_flow(
    client: httpx.AsyncClient,
    mock_http,
    *,
    start: str = "/auth/login",
    params: dict | None = None,
    spotify_id: str = "spotify-user-1",
    email: str | None = "ana@example.com",
    display_name: str = "Ana Spotify",
    between=None,
) -> httpx.Response:
    r = await client.get(start, params=params or {})
    assert r.status_code == 302, r.text
    state = query(r.headers["location"])["state"]
    mock_http.post(SPOTIFY_TOKEN_URL).mock(
        return_value=httpx.Response(
            200, json={"access_token": "sp-access", "refresh_token": "sp-refresh", "expires_in": 3600}
        )
    )
    mock_http.get(SPOTIFY_ME_URL).mock(
        return_value=httpx.Response(200, json={"id": spotify_id, "email": email, "display_name": display_name})
    )
    if between:
        await between()
    return await client.post("/auth/exchange", json={"code": "sp-code", "state": state})
