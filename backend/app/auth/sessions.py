"""
Server-side sessions.

The cookie carries an opaque 256-bit token (secrets.token_urlsafe(32)); the
database stores only SHA-256(token). A session ends at the earliest of: 30
days after creation (absolute), 7 days without use (idle), or revocation.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import aware, client_ip, sha256_hex, user_agent, utcnow
from app.config import settings
from app.models.auth import AuthSession
from app.models.user import User

SESSION_ABSOLUTE = timedelta(days=30)
SESSION_IDLE = timedelta(days=7)
TOUCH_INTERVAL = timedelta(minutes=1)


def session_token_from(request: Request) -> str | None:
    token = request.cookies.get(settings.session_cookie)
    if not token or len(token) > 128:
        return None
    return token


def is_active(sess: AuthSession, now=None) -> bool:
    now = now or utcnow()
    return (
        sess.revoked_at is None
        and aware(sess.expires_at) > now
        and aware(sess.last_seen_at) + SESSION_IDLE > now
    )


async def load_session(db: AsyncSession, request: Request) -> AuthSession | None:
    """The active session for this request's cookie, touching last_seen_at at most once a minute."""
    token = session_token_from(request)
    if token is None:
        return None
    result = await db.execute(select(AuthSession).where(AuthSession.token_hash == sha256_hex(token)))
    sess = result.scalar_one_or_none()
    now = utcnow()
    if sess is None or not is_active(sess, now):
        return None
    if now - aware(sess.last_seen_at) >= TOUCH_INTERVAL:
        await db.execute(update(AuthSession).where(AuthSession.id == sess.id).values(last_seen_at=now))
        await db.commit()
        sess.last_seen_at = now
    return sess


async def create_session(db: AsyncSession, user: User, request: Request) -> str:
    """Start a new session for `user` and return the raw token (caller commits and sets the cookie).

    Rotation: any session the browser presented is revoked, so a sign-in
    always yields a fresh token (no session fixation).
    """
    now = utcnow()
    old = session_token_from(request)
    if old is not None:
        await db.execute(
            update(AuthSession)
            .where(AuthSession.token_hash == sha256_hex(old), AuthSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token_hash=sha256_hex(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + SESSION_ABSOLUTE,
            user_agent=user_agent(request),
            ip=client_ip(request),
        )
    )
    user.last_login_at = now
    return token


def _drop_binding_cookie(response: Response) -> None:
    # Signing in or out ends the OAuth flows this browser had started. Apple's
    # callback carries no session cookie, so this is what tells it (routes/auth.py).
    response.delete_cookie(
        settings.oauth_binding_cookie, path="/", secure=not settings.is_dev, httponly=True,
        samesite="lax" if settings.is_dev else "none",
    )


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        settings.session_cookie,
        token,
        max_age=int(SESSION_ABSOLUTE.total_seconds()),
        path="/",
        secure=not settings.is_dev,
        httponly=True,
        samesite="lax",
    )
    _drop_binding_cookie(response)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        settings.session_cookie, path="/", secure=not settings.is_dev, httponly=True, samesite="lax"
    )
    _drop_binding_cookie(response)


async def revoke_user_sessions(db: AsyncSession, user_id: str, *, except_id: str | None = None) -> int:
    stmt = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if except_id is not None:
        stmt = stmt.where(AuthSession.id != except_id)
    result = await db.execute(stmt.values(revoked_at=utcnow()))
    return result.rowcount or 0
