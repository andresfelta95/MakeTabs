"""
Auth dependencies — the only thing other modules import from the auth layer.

Contract (docs/accounts.md): signatures and error bodies here are fixed.
Owner: backend-auth. Sessions are server-side (app.auth.sessions); the
current session row is left on `request.state.auth_session` for the auth routes.
"""

import logging

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.sessions import load_session
from app.config import settings
from app.database import get_db
from app.models.user import User

logger = logging.getLogger("app.auth")


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """The signed-in user, or None for a guest. Never raises."""
    request.state.auth_session = None
    try:
        sess = await load_session(db, request)
        if sess is None:
            return None
        result = await db.execute(select(User).where(User.id == sess.user_id))
        user = result.scalar_one_or_none()
        if user is not None and not settings.email_allowed(user.email_normalized):
            return None
        if user is not None:
            request.state.auth_session = sess
        return user
    except Exception:  # noqa: BLE001 — a broken session must look like a guest, not a 500
        logger.exception("session lookup failed")
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


async def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    """The signed-in user; 401 {"detail": "auth_required"} for guests."""
    if user is None:
        raise HTTPException(status_code=401, detail="auth_required")
    return user


async def require_spotify_user(user: User = Depends(get_current_user)) -> User:
    """A signed-in user with Spotify linked; 403 {"detail": "spotify_not_linked"} otherwise."""
    if not user.spotify_id or not user.refresh_token_enc:
        raise HTTPException(status_code=403, detail="spotify_not_linked")
    return user
