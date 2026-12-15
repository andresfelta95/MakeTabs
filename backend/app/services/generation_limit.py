"""
Per-user limit on new pipeline jobs (docs/accounts.md, "Access rules").

Generating a tab or chiptune runs Demucs/basic-pitch on the GPU, so each
account may *start* at most GENERATION_LIMIT_PER_HOUR new jobs per rolling
hour, tabs and chiptunes combined. Requests answered from an existing
generation (cached results) are free and never blocked.

A request row "started a job" when it is the first request row recorded for
its generation: both routes insert the generation and that first request row
in the same transaction, and every later request for the same generation
(cache hits, other users) is recorded after it.
"""

import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.chiptune import UserChiptuneRequest
from app.models.tab import UserTabRequest
from app.models.user import User

GENERATION_LIMIT_PER_HOUR = int(os.getenv("GENERATION_LIMIT_PER_HOUR", "20"))
GENERATION_WINDOW = timedelta(hours=1)


def _started_jobs_since(model, generation_fk: str, user_id: str, since: datetime):
    """Scalar subquery: this user's request rows since `since` that created their generation."""
    earlier = aliased(model)
    return (
        select(func.count())
        .select_from(model)
        .where(
            model.user_id == user_id,
            model.requested_at >= since,
            ~exists().where(
                getattr(earlier, generation_fk) == getattr(model, generation_fk),
                earlier.requested_at < model.requested_at,
            ),
        )
        .scalar_subquery()
    )


async def jobs_started_recently(db: AsyncSession, user: User) -> int:
    since = datetime.now(timezone.utc) - GENERATION_WINDOW
    tabs = _started_jobs_since(UserTabRequest, "tab_generation_id", user.id, since)
    chips = _started_jobs_since(UserChiptuneRequest, "chiptune_generation_id", user.id, since)
    result = await db.execute(select(tabs + chips))
    return int(result.scalar_one())


async def enforce_generation_limit(db: AsyncSession, user: User) -> None:
    """Raise 429 {"detail": "generation_rate_limited"} if `user` may not start another job now."""
    if await jobs_started_recently(db, user) >= GENERATION_LIMIT_PER_HOUR:
        raise HTTPException(status_code=429, detail="generation_rate_limited")
