"""
OpenID Connect helpers for Google and Apple.

ID tokens are verified with PyJWT against the provider's JWKS (fetched over
httpx and cached): signature, `iss`, `aud`, `exp`/`iat`, and our `nonce`.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field

import httpx
import jwt

from app.auth.security import constant_time_equals
from app.config import settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ["https://accounts.google.com", "accounts.google.com"]

APPLE_AUTH_URL = "https://appleid.apple.com/auth/authorize"
APPLE_TOKEN_URL = "https://appleid.apple.com/auth/token"
APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"
APPLE_ISSUER = "https://appleid.apple.com"

ID_TOKEN_ALGORITHMS = ["RS256"]
HTTP_TIMEOUT = 10.0


class OIDCError(Exception):
    """Sign-in failed; `code` is the /login?error= value."""

    def __init__(self, code: str = "oauth_failed", reason: str = ""):
        super().__init__(reason or code)
        self.code = code
        self.reason = reason


def google_redirect_uri() -> str:
    return f"{settings.frontend_base}/api/auth/google/callback"


def apple_redirect_uri() -> str:
    return f"{settings.frontend_base}/api/auth/apple/callback"


def make_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)  # 64 chars, within RFC 7636's 43..128
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")
    return verifier, challenge


def claim_bool(value) -> bool:
    """Apple sends booleans as the strings "true"/"false"; Google as JSON booleans."""
    return value is True or (isinstance(value, str) and value.lower() == "true")


_APPLE_MAIL = ("icloud.com", "me.com", "mac.com", "privaterelay.appleid.com")


def provider_runs_email(provider: str, claims: dict) -> bool:
    """Whether the provider itself runs the mailbox in the ID token.

    `email_verified` also covers addresses at other mail services, checked once
    when they were added. Only the provider's own addresses (for Google:
    gmail.com, or a Workspace account, which has `hd`) decide which account a
    first sign-in belongs to.
    """
    if not claim_bool(claims.get("email_verified")):
        return False
    domain = str(claims.get("email") or "").lower().rpartition("@")[2]
    if provider == "google":
        return bool(claims.get("hd")) or domain == "gmail.com"
    return domain in _APPLE_MAIL


# ---------------------------------------------------------------- JWKS cache


@dataclass
class _JWKSEntry:
    fetched_at: float
    keys: dict[str, jwt.PyJWK] = field(default_factory=dict)


class JWKSCache:
    """Per-URL key cache. Refetches after `ttl`, or on an unknown `kid` (at most once per `min_refresh`)."""

    def __init__(self, ttl: float = 3600.0, min_refresh: float = 60.0):
        self.ttl = ttl
        self.min_refresh = min_refresh
        self._entries: dict[str, _JWKSEntry] = {}

    def clear(self) -> None:
        self._entries.clear()

    async def _fetch(self, url: str) -> _JWKSEntry:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
        keys: dict[str, jwt.PyJWK] = {}
        for jwk in data.get("keys", []):
            kid = jwk.get("kid")
            if not kid or jwk.get("use", "sig") != "sig":
                continue
            try:
                keys[kid] = jwt.PyJWK(jwk)
            except (jwt.PyJWKError, jwt.InvalidKeyError):
                continue
        entry = _JWKSEntry(fetched_at=time.monotonic(), keys=keys)
        self._entries[url] = entry
        return entry

    async def get_key(self, url: str, kid: str) -> jwt.PyJWK:
        now = time.monotonic()
        entry = self._entries.get(url)
        fresh = entry is not None and now - entry.fetched_at < self.ttl
        if fresh and kid in entry.keys:
            return entry.keys[kid]
        if entry is None or not fresh or now - entry.fetched_at >= self.min_refresh:
            try:
                entry = await self._fetch(url)
            except (httpx.HTTPError, ValueError) as e:
                raise OIDCError("oauth_failed", "jwks fetch failed") from e
        if kid not in entry.keys:
            raise OIDCError("oauth_failed", "unknown signing key")
        return entry.keys[kid]


jwks_cache = JWKSCache()


async def verify_id_token(
    id_token: str,
    *,
    jwks_url: str,
    issuers: list[str],
    audience: str,
    nonce: str | None,
) -> dict:
    try:
        header = jwt.get_unverified_header(id_token)
    except jwt.PyJWTError as e:
        raise OIDCError("oauth_failed", "malformed id_token") from e
    kid = header.get("kid")
    if not kid:
        raise OIDCError("oauth_failed", "id_token has no kid")
    key = await jwks_cache.get_key(jwks_url, kid)
    try:
        claims = jwt.decode(
            id_token,
            key.key,
            algorithms=ID_TOKEN_ALGORITHMS,
            audience=audience,
            issuer=issuers,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            leeway=30,
        )
    except jwt.PyJWTError as e:
        raise OIDCError("oauth_failed", f"id_token rejected: {type(e).__name__}") from e
    if nonce is not None and not constant_time_equals(claims.get("nonce"), nonce):
        raise OIDCError("oauth_failed", "nonce mismatch")
    return claims


# ---------------------------------------------------------------- providers


def google_authorize_url(state: str, nonce: str, challenge: str) -> str:
    params = {
        "client_id": settings.google_client_id,
        "response_type": "code",
        "redirect_uri": google_redirect_uri(),
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return str(httpx.URL(GOOGLE_AUTH_URL, params=params))


async def google_exchange(code: str, verifier: str) -> dict:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": google_redirect_uri(),
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
        )
    if resp.status_code != 200:
        raise OIDCError("oauth_failed", f"google token endpoint {resp.status_code}")
    return resp.json()


def apple_authorize_url(state: str, nonce: str, challenge: str) -> str:
    params = {
        "client_id": settings.apple_client_id,
        "response_type": "code",
        "response_mode": "form_post",
        "redirect_uri": apple_redirect_uri(),
        "scope": "name email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return str(httpx.URL(APPLE_AUTH_URL, params=params))


def apple_client_secret(lifetime_seconds: int = 300) -> str:
    """ES256 JWT signed with the Sign in with Apple key, minted per request."""
    now = int(time.time())
    return jwt.encode(
        {
            "iss": settings.apple_team_id,
            "iat": now,
            "exp": now + lifetime_seconds,
            "aud": APPLE_ISSUER,
            "sub": settings.apple_client_id,
        },
        settings.apple_private_key_pem,
        algorithm="ES256",
        headers={"kid": settings.apple_key_id},
    )


async def apple_exchange(code: str, verifier: str) -> dict:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        resp = await client.post(
            APPLE_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": apple_redirect_uri(),
                "client_id": settings.apple_client_id,
                "client_secret": apple_client_secret(),
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
        )
    if resp.status_code != 200:
        raise OIDCError("oauth_failed", f"apple token endpoint {resp.status_code}")
    return resp.json()
