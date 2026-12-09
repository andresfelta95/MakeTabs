"""
Auth dependencies — the only thing other modules import from the auth layer.

Contract (docs/accounts.md): signatures and error bodies here are fixed.
Owner: backend-auth. This first version still reads the legacy Starlette
cookie session; backend-auth swaps the internals for server-side sessions.
"""

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """The signed-in user, or None for a guest. Never raises."""
    user_id = request.session.get("user_id") if "session" in request.scope else None
    if not user_id:
        return None
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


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
