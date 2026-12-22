"""
Per-user limit on new pipeline jobs (docs/accounts.md, "Access rules").

Generating a tab runs Demucs/basic-pitch on the GPU, so each account may
*start* at most GENERATION_LIMIT_PER_HOUR new jobs per rolling hour. Requests
answered from an existing generation (cached results) are free and never
blocked.

A request row "started a job" when it is the first request row recorded for
its generation: the route inserts the generation and that first request row
in the same transaction, and every later request for the same generation
(cache hits, other users) is recorded after it.
"""

import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.tab import UserTabRequest
from app.models.user import User

GENERATION_LIMIT_PER_HOUR = int(os.getenv("GENERATION_LIMIT_PER_HOUR", "20"))
GENERATION_WINDOW = timedelta(hours=1)


async def jobs_started_recently(db: AsyncSession, user: User) -> int:
    """This user's request rows within the window that created their generation."""
    since = datetime.now(timezone.utc) - GENERATION_WINDOW
    earlier = aliased(UserTabRequest)
    result = await db.execute(
        select(func.count())
        .select_from(UserTabRequest)
        .where(
            UserTabRequest.user_id == user.id,
            UserTabRequest.requested_at >= since,
            ~exists().where(
                earlier.tab_generation_id == UserTabRequest.tab_generation_id,
                earlier.requested_at < UserTabRequest.requested_at,
            ),
        )
    )
    return int(result.scalar_one())


async def enforce_generation_limit(db: AsyncSession, user: User) -> None:
    """Raise 429 {"detail": "generation_rate_limited"} if `user` may not start another job now."""
    if await jobs_started_recently(db, user) >= GENERATION_LIMIT_PER_HOUR:
        raise HTTPException(status_code=429, detail="generation_rate_limited")
