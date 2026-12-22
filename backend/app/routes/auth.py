"""
Auth routes (docs/accounts.md, "Auth").

Doors: passwordless email (code + magic link), Google (OIDC), Apple (OIDC,
form_post), Spotify (OAuth, existing /auth/login + /auth/exchange contract).
Every successful sign-in creates a fresh server-side session.

OAuth/OIDC state, PKCE verifier and nonce live in `oauth_states`, looked up
by SHA-256 of `state`, single use, 10 minutes. The flow is additionally bound
to the starting browser by a random `mt_oauth` cookie (SameSite=None so
Apple's cross-site form_post still carries it) whose hash is stored with the
state — that stops login-CSRF (feeding a victim an attacker's callback URL).
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, quote, urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import oidc
from app.auth.accounts import (
    AccountError,
    build_me,
    delete_account,
    mark_email_verified,
    resolve_oidc_user,
    resolve_spotify_user,
    unlink,
    user_by_email,
)
from app.auth.deps import get_current_user, get_optional_user, require_spotify_user  # noqa: F401 (re-exported)
from app.auth.security import (
    EMAIL_START_PER_EMAIL,
    EMAIL_START_PER_IP,
    OAUTH_START_PER_IP,
    RATE_WINDOW,
    VERIFY_PER_IP,
    aware,
    client_ip,
    constant_time_equals,
    count_events,
    lock_keys,
    normalize_email,
    peppered_hash,
    rate_limited,
    record_event,
    safe_next,
    sha256_hex,
    utcnow,
)
from app.auth.sessions import (
    SESSION_IDLE,
    clear_session_cookie,
    create_session,
    load_session,
    revoke_user_sessions,
    session_token_from,
    set_session_cookie,
)
from app.config import settings
from app.database import get_db
from app.models.auth import AuthSession, EmailLoginToken, OAuthState
from app.models.user import User
from app.schemas.user import MeOut, ProvidersOut, SessionOut
from app.services.email import send_login_email
from app.services.token_service import DecryptionError, decrypt, encrypt

router = APIRouter(prefix="/auth", tags=["auth"])

SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_ME_URL = "https://api.spotify.com/v1/me"
SPOTIFY_SCOPES = " ".join([
    "user-read-private",
    "user-read-email",
    "playlist-read-private",
    "playlist-read-collaborative",
    "user-library-read",
])

OAUTH_STATE_TTL = timedelta(minutes=10)
EMAIL_TOKEN_TTL = timedelta(minutes=15)
EMAIL_MAX_ATTEMPTS = 5
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


def _enabled(provider: str) -> bool:
    return {
        "google": settings.google_enabled,
        "apple": settings.apple_enabled,
        "spotify": settings.spotify_enabled,
        "email": settings.email_enabled,
    }.get(provider, False)


def _require_enabled(provider: str) -> None:
    if not _enabled(provider):
        raise HTTPException(status_code=404, detail="Not Found")


def _error_redirect(
    code: str, next_path: str = "/", status: int = 302, *, linking: bool = False
) -> RedirectResponse:
    if linking:
        # A signed-in user linking a provider goes back to their account page.
        return RedirectResponse(
            f"{settings.frontend_base}/account?error={quote(code)}", status_code=status
        )
    url = f"{settings.frontend_base}/login?error={quote(code)}"
    if next_path and next_path != "/":
        url += f"&next={quote(next_path, safe='')}"
    return RedirectResponse(url, status_code=status)


# ------------------------------------------------------------------ OAuth state


def _set_binding_cookie(response: Response, value: str) -> None:
    response.set_cookie(
        settings.oauth_binding_cookie,
        value,
        max_age=int(OAUTH_STATE_TTL.total_seconds()),
        path="/",
        secure=not settings.is_dev,
        httponly=True,
        # None: Apple's callback is a cross-site POST. Needs Secure, so dev (http) uses Lax.
        samesite="lax" if settings.is_dev else "none",
    )


async def _start_oauth(
    request: Request,
    db: AsyncSession,
    provider: str,
    next_path: str,
    link_user_id: str | None,
) -> RedirectResponse:
    ip = client_ip(request)
    if await count_events(db, ["oauth_start"], ip=ip) >= OAUTH_START_PER_IP:
        raise rate_limited()

    now = utcnow()
    state = secrets.token_urlsafe(32)
    binding = request.cookies.get(settings.oauth_binding_cookie)
    if not binding or len(binding) > 128:
        binding = secrets.token_urlsafe(32)

    verifier = challenge = nonce = None
    if provider in ("google", "apple"):
        verifier, challenge = oidc.make_pkce()
        nonce = secrets.token_urlsafe(32)

    # Housekeeping: drop long-dead states.
    await db.execute(delete(OAuthState).where(OAuthState.expires_at < now - timedelta(days=1)))
    db.add(
        OAuthState(
            state_hash=sha256_hex(state),
            provider=provider,
            code_verifier_enc=encrypt(verifier) if verifier else None,
            nonce=nonce,
            next_path=next_path,
            link_user_id=link_user_id,
            browser_hash=sha256_hex(binding),
            created_at=now,
            expires_at=now + OAUTH_STATE_TTL,
        )
    )
    record_event(db, "oauth_start", request, user_id=link_user_id, provider=provider)
    await db.commit()

    if provider == "google":
        url = oidc.google_authorize_url(state, nonce, challenge)
    elif provider == "apple":
        url = oidc.apple_authorize_url(state, nonce, challenge)
    else:
        url = f"{SPOTIFY_AUTH_URL}?" + urlencode({
            "client_id": settings.spotify_client_id,
            "response_type": "code",
            "redirect_uri": settings.spotify_redirect_uri,
            "scope": SPOTIFY_SCOPES,
            "state": state,
        })
    resp = RedirectResponse(url, status_code=302)
    _set_binding_cookie(resp, binding)
    return resp


async def _consume_state(db: AsyncSession, request: Request, provider: str, state: str | None) -> OAuthState | None:
    """Atomically mark the state used; None if unknown, used, expired, from another browser,
    or a link whose user is no longer the one signed in."""
    if not state or len(state) > 256:
        return None
    now = utcnow()
    result = await db.execute(
        update(OAuthState)
        .where(
            OAuthState.state_hash == sha256_hex(state),
            OAuthState.provider == provider,
            OAuthState.consumed_at.is_(None),
            OAuthState.expires_at > now,
        )
        .values(consumed_at=now)
        .returning(OAuthState)
        .execution_options(synchronize_session=False)
    )
    row = result.scalar_one_or_none()
    await db.commit()
    if row is None:
        return None
    binding = request.cookies.get(settings.oauth_binding_cookie)
    if row.browser_hash:
        if binding:
            if not constant_time_equals(sha256_hex(binding), row.browser_hash):
                return None
        elif not settings.is_dev:
            return None
    # Apple's callback is a cross-site POST without the SameSite=Lax session cookie;
    # there the binding cookie decides, as every sign-in and sign-out drops it.
    no_cookie = provider == "apple" and session_token_from(request) is None
    if row.link_user_id is not None and not no_cookie:
        sess = await load_session(db, request)
        if sess is None or sess.user_id != row.link_user_id:
            return None
    return row


# ------------------------------------------------------------------ basics


@router.get("/me", response_model=MeOut)
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await build_me(db, user)


@router.get("/providers", response_model=ProvidersOut)
async def providers():
    return ProvidersOut(
        email=settings.email_enabled,
        google=settings.google_enabled,
        apple=settings.apple_enabled,
        spotify=settings.spotify_enabled,
    )


@router.post("/logout")
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    sess = await load_session(db, request)
    if sess is not None:
        await db.execute(update(AuthSession).where(AuthSession.id == sess.id).values(revoked_at=utcnow()))
        record_event(db, "logout", request, user_id=sess.user_id)
        await db.commit()
    resp = JSONResponse({"message": "Logged out"})
    clear_session_cookie(resp)
    return resp


# ------------------------------------------------------------------ email


class EmailStartIn(BaseModel):
    email: str
    next: str | None = None


class EmailVerifyIn(BaseModel):
    email: str | None = None
    code: str | None = None
    token: str | None = None


@router.post("/email/start", status_code=202)
async def email_start(
    body: EmailStartIn,
    request: Request,
    background: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    _require_enabled("email")
    email_n = normalize_email(body.email)
    if email_n is None or len(email_n) > 254 or not _EMAIL_RE.match(email_n):
        raise HTTPException(status_code=422, detail="invalid_email")
    ip = client_ip(request)
    await lock_keys(db, f"email-start:{email_n}", f"email-start-ip:{ip}")
    now = utcnow()

    if await count_events(db, ["email_start"], ip=ip) >= EMAIL_START_PER_IP:
        raise rate_limited()
    recent = await db.execute(
        select(func.count())
        .select_from(EmailLoginToken)
        .where(EmailLoginToken.email_normalized == email_n, EmailLoginToken.created_at > now - RATE_WINDOW)
    )
    if int(recent.scalar_one()) >= EMAIL_START_PER_EMAIL:
        raise rate_limited()

    # Housekeeping + "only the newest code works".
    await db.execute(delete(EmailLoginToken).where(EmailLoginToken.expires_at < now - timedelta(days=1)))
    await db.execute(
        update(EmailLoginToken)
        .where(EmailLoginToken.email_normalized == email_n, EmailLoginToken.consumed_at.is_(None))
        .values(consumed_at=now)
    )

    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        EmailLoginToken(
            email_normalized=email_n,
            token_hash=peppered_hash("email-link", token),
            code_hash=peppered_hash("email-code", f"{email_n}:{code}"),
            created_at=now,
            expires_at=now + EMAIL_TOKEN_TTL,
            ip=ip,
        )
    )
    record_event(db, "email_start", request, provider="email")
    await db.commit()

    params = {"token": token}
    next_path = safe_next(body.next)
    if next_path != "/":
        params["next"] = next_path
    link = f"{settings.frontend_base}/auth/email?{urlencode(params)}"
    # Sent after the response: same response time whether or not the account exists.
    # To the address that gets signed in, not as it was typed.
    background.add_task(send_login_email, email_n, code, link)
    return {"sent": True}


@router.post("/email/verify", response_model=MeOut)
async def email_verify(
    body: EmailVerifyIn,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    _require_enabled("email")
    ip = client_ip(request)
    await lock_keys(db, f"email-verify-ip:{ip}")
    if await count_events(db, ["email_verify_ok", "email_verify_failed"], ip=ip) >= VERIFY_PER_IP:
        raise rate_limited()
    now = utcnow()

    async def fail(code: str):
        record_event(db, "email_verify_failed", request, provider="email")
        await db.commit()
        raise HTTPException(status_code=400, detail=code)

    if body.token:
        token_hash = peppered_hash("email-link", body.token.strip()[:256])
        result = await db.execute(
            select(EmailLoginToken).where(EmailLoginToken.token_hash == token_hash).with_for_update()
        )
        row = result.scalar_one_or_none()
        if row is None or row.consumed_at is not None:
            await fail("invalid_code")
        if aware(row.expires_at) <= now:
            await fail("expired")
        if row.attempts >= EMAIL_MAX_ATTEMPTS:
            await fail("too_many_attempts")
    elif body.email and body.code:
        email_n = normalize_email(body.email)
        code_hash = peppered_hash("email-code", f"{email_n}:{body.code.strip()[:16]}")
        result = await db.execute(
            select(EmailLoginToken)
            .where(EmailLoginToken.email_normalized == email_n, EmailLoginToken.consumed_at.is_(None))
            .order_by(EmailLoginToken.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        row = result.scalar_one_or_none()
        if row is None:
            await fail("invalid_code")
        if row.attempts >= EMAIL_MAX_ATTEMPTS:
            await fail("too_many_attempts")
        if aware(row.expires_at) <= now:
            await fail("expired")
        if not constant_time_equals(code_hash, row.code_hash):
            row.attempts += 1
            await fail("too_many_attempts" if row.attempts >= EMAIL_MAX_ATTEMPTS else "invalid_code")
    else:
        raise HTTPException(status_code=400, detail="invalid_code")

    row.consumed_at = now
    user = await user_by_email(db, row.email_normalized)
    if user is None:
        user = User()
        mark_email_verified(user, row.email_normalized)
        db.add(user)
        await db.flush()
    elif not user.email:
        user.email = row.email_normalized

    token = await create_session(db, user, request)
    record_event(db, "email_verify_ok", request, user_id=user.id, provider="email")
    await db.commit()
    set_session_cookie(response, token)
    return await build_me(db, user)


# ------------------------------------------------------------------ Google / Apple


async def _finish_oidc(
    request: Request,
    db: AsyncSession,
    provider: str,
    *,
    code: str | None,
    state: str | None,
    error: str | None,
    status: int,
    apple_user: str | None = None,
) -> RedirectResponse:
    row = await _consume_state(db, request, provider, state)
    if row is None:
        record_event(db, "login_failed", request, provider=provider)
        await db.commit()
        return _error_redirect("state_invalid", status=status)
    next_path = row.next_path or "/"
    link_user_id = row.link_user_id

    try:
        if error or not code:
            raise oidc.OIDCError("oauth_failed", "provider returned an error")
        verifier = decrypt(row.code_verifier_enc)
        if provider == "google":
            tokens = await oidc.google_exchange(code, verifier)
            jwks, issuers, audience = oidc.GOOGLE_JWKS_URL, oidc.GOOGLE_ISSUERS, settings.google_client_id
        else:
            tokens = await oidc.apple_exchange(code, verifier)
            jwks, issuers, audience = oidc.APPLE_JWKS_URL, [oidc.APPLE_ISSUER], settings.apple_client_id
        id_token = tokens.get("id_token")
        if not id_token:
            raise oidc.OIDCError("oauth_failed", "no id_token")
        claims = await oidc.verify_id_token(
            id_token, jwks_url=jwks, issuers=issuers, audience=audience, nonce=row.nonce
        )

        if provider == "google":
            display_name = claims.get("name")
        else:
            display_name = _apple_display_name(apple_user)

        user = await resolve_oidc_user(
            db,
            provider=provider,
            subject=str(claims["sub"]),
            email=claims.get("email"),
            email_verified=oidc.provider_runs_email(provider, claims),
            email_is_private=oidc.claim_bool(claims.get("is_private_email")),
            display_name=display_name,
            link_user_id=link_user_id,
        )
    except (oidc.OIDCError, AccountError) as e:
        await db.rollback()
        record_event(db, "login_failed", request, user_id=link_user_id, provider=provider)
        await db.commit()
        return _error_redirect(e.code, next_path, status=status, linking=link_user_id is not None)
    except (httpx.HTTPError, DecryptionError, ValueError, KeyError, TypeError):
        await db.rollback()
        record_event(db, "login_failed", request, user_id=link_user_id, provider=provider)
        await db.commit()
        return _error_redirect("oauth_failed", next_path, status=status, linking=link_user_id is not None)

    resp = RedirectResponse(f"{settings.frontend_base}{next_path}", status_code=status)
    if link_user_id is not None:
        record_event(db, "identity_linked", request, user_id=user.id, provider=provider)
        await db.commit()
    else:
        token = await create_session(db, user, request)
        record_event(db, "login_ok", request, user_id=user.id, provider=provider)
        await db.commit()
        set_session_cookie(resp, token)
    return resp


def _apple_display_name(raw: str | None) -> str | None:
    """Apple posts `user` (JSON with the name) only on the very first sign-in."""
    if not raw:
        return None
    try:
        data = json.loads(raw)
        name = data.get("name") or {}
        full = " ".join(p for p in (name.get("firstName"), name.get("lastName")) if isinstance(p, str) and p.strip())
        return full.strip()[:200] or None
    except (ValueError, AttributeError):
        return None


@router.get("/google/login")
async def google_login(request: Request, next: str | None = None, db: AsyncSession = Depends(get_db)):
    _require_enabled("google")
    return await _start_oauth(request, db, "google", safe_next(next), None)


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    _require_enabled("google")
    return await _finish_oidc(request, db, "google", code=code, state=state, error=error, status=302)


@router.get("/apple/login")
async def apple_login(request: Request, next: str | None = None, db: AsyncSession = Depends(get_db)):
    _require_enabled("apple")
    return await _start_oauth(request, db, "apple", safe_next(next), None)


@router.post("/apple/callback")
async def apple_callback(request: Request, db: AsyncSession = Depends(get_db)):
    """Apple's response_mode=form_post. Exempt from the Origin check; protected by the state."""
    _require_enabled("apple")
    raw = await request.body()
    form = parse_qs(raw.decode("utf-8", errors="replace")[:65536], keep_blank_values=True)

    def field(name: str) -> str | None:
        values = form.get(name)
        return values[0] if values else None

    return await _finish_oidc(
        request,
        db,
        "apple",
        code=field("code"),
        state=field("state"),
        error=field("error"),
        status=303,
        apple_user=field("user"),
    )


# ------------------------------------------------------------------ Spotify


@router.get("/login")
@router.get("/spotify/login")
async def spotify_login(
    request: Request,
    next: str | None = None,
    link: str | None = None,
    user: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    """Redirect to Spotify. `?link=1` (signed in) attaches Spotify to the current account."""
    _require_enabled("spotify")
    link_user_id = None
    if link in ("1", "true"):
        if user is None:
            raise HTTPException(status_code=401, detail="auth_required")
        link_user_id = user.id
    return await _start_oauth(request, db, "spotify", safe_next(next), link_user_id)


class ExchangeRequest(BaseModel):
    code: str
    state: str


@router.post("/exchange", response_model=MeOut)
async def exchange(
    body: ExchangeRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Frontend /callback posts Spotify's {code, state}. Returns MeOut; `X-Next-Path` carries `next`."""
    row = await _consume_state(db, request, "spotify", body.state)
    if row is None:
        record_event(db, "login_failed", request, provider="spotify")
        await db.commit()
        raise HTTPException(status_code=400, detail="State mismatch")
    # Plain values: a rollback below would expire the ORM row.
    link_user_id, next_path = row.link_user_id, row.next_path or "/"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            token_resp = await client.post(
                SPOTIFY_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "code": body.code,
                    "redirect_uri": settings.spotify_redirect_uri,
                },
                auth=(settings.spotify_client_id, settings.spotify_client_secret),
            )
            token_resp.raise_for_status()
            tokens = token_resp.json()
            profile_resp = await client.get(
                SPOTIFY_ME_URL, headers={"Authorization": f"Bearer {tokens['access_token']}"}
            )
            profile_resp.raise_for_status()
            profile = profile_resp.json()
    except (httpx.HTTPError, KeyError, ValueError):
        record_event(db, "login_failed", request, user_id=link_user_id, provider="spotify")
        await db.commit()
        raise HTTPException(status_code=400, detail="oauth_failed")

    try:
        user = await resolve_spotify_user(
            db,
            profile=profile,
            access_token_enc=encrypt(tokens["access_token"]),
            refresh_token_enc=encrypt(tokens["refresh_token"]) if tokens.get("refresh_token") else None,
            token_expires_at=utcnow() + timedelta(seconds=int(tokens.get("expires_in", 3600))),
            link_user_id=link_user_id,
        )
    except AccountError as e:
        await db.rollback()
        record_event(db, "login_failed", request, user_id=link_user_id, provider="spotify")
        await db.commit()
        raise HTTPException(status_code=409, detail=e.code)

    if link_user_id is not None:
        record_event(db, "identity_linked", request, user_id=user.id, provider="spotify")
        await db.commit()
    else:
        token = await create_session(db, user, request)
        record_event(db, "login_ok", request, user_id=user.id, provider="spotify")
        await db.commit()
        set_session_cookie(response, token)
    response.headers["X-Next-Path"] = next_path
    return await build_me(db, user)


# ------------------------------------------------------------------ linking


@router.get("/link/{provider}")
async def link_provider(
    provider: str,
    request: Request,
    next: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if provider not in ("google", "apple", "spotify"):
        raise HTTPException(status_code=404, detail="Not Found")
    _require_enabled(provider)
    return await _start_oauth(request, db, provider, safe_next(next or "/account"), user.id)


@router.delete("/identities/{provider}", response_model=MeOut)
async def unlink_identity(
    provider: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if provider not in ("email", "google", "apple", "spotify"):
        raise HTTPException(status_code=404, detail="not_linked")
    try:
        await unlink(db, user, provider)
    except AccountError as e:
        status = 409 if e.code == "last_sign_in_method" else 404
        raise HTTPException(status_code=status, detail=e.code)
    record_event(db, "identity_unlinked", request, user_id=user.id, provider=provider)
    await db.commit()
    return await build_me(db, user)


# ------------------------------------------------------------------ sessions


def _current_session_id(request: Request) -> str | None:
    sess = getattr(request.state, "auth_session", None)
    return sess.id if sess is not None else None


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = utcnow()
    result = await db.execute(
        select(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
            AuthSession.last_seen_at > now - SESSION_IDLE,
        )
        .order_by(AuthSession.last_seen_at.desc())
    )
    current = _current_session_id(request)
    return [
        SessionOut(
            id=s.id,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            user_agent=s.user_agent,
            current=s.id == current,
        )
        for s in result.scalars().all()
    ]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(
    session_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    if not result.rowcount:
        await db.rollback()
        raise HTTPException(status_code=404, detail="not_found")
    record_event(db, "session_revoked", request, user_id=user.id)
    await db.commit()
    resp = Response(status_code=204)
    if session_id == _current_session_id(request):
        clear_session_cookie(resp)
    return resp


@router.post("/sessions/revoke-others")
async def revoke_other_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    count = await revoke_user_sessions(db, user.id, except_id=_current_session_id(request))
    record_event(db, "sessions_revoked_others", request, user_id=user.id)
    await db.commit()
    return {"revoked": count}


# ------------------------------------------------------------------ account


@router.delete("/account", status_code=204)
async def delete_my_account(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await delete_account(db, user)
    record_event(db, "account_deleted", request)
    await db.commit()
    resp = Response(status_code=204)
    clear_session_cookie(resp)
    return resp
