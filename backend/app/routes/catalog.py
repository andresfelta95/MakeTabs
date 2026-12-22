"""
Public catalog — what guests can browse and play (docs/accounts.md, "Access rules").
Owner: backend-access.

GET /catalog/tabs  — finished tabs, newest first

Lists only `status == "done"` generations, one per track (that track's
latest done generation), newest first, optionally filtered by `q` against
the track title or artist (case-insensitive substring). Each call runs two
queries: the page (track eagerly joined) and the count. The heavy `tab_data`
column is never loaded — items carry null there; the detail endpoint returns it.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.database import get_db
from app.models.tab import TabGeneration
from app.models.track import Track
from app.schemas.catalog import CatalogTabsOut
from app.schemas.tab import TabJobOut
from app.schemas.track import TrackOut
from app.services.retired import RETIRED_TAB_SOURCES

router = APIRouter(prefix="/catalog", tags=["catalog"])


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filters(q: str | None) -> list:
    conditions = [
        TabGeneration.status == "done",
        # Results built from sources MakeTabs no longer uses are not listed
        # (app/services/retired.py); they reappear once regenerated.
        or_(TabGeneration.source.is_(None), TabGeneration.source.not_in(RETIRED_TAB_SOURCES)),
    ]
    q = (q or "").strip()
    if q:
        pattern = f"%{_escape_like(q)}%"
        conditions.append(
            or_(
                Track.title.ilike(pattern, escape="\\"),
                Track.artist.ilike(pattern, escape="\\"),
            )
        )
    return conditions


async def _page(db: AsyncSession, q: str | None, limit: int, offset: int):
    """(generations for this page, total distinct tracks)."""
    conditions = _filters(q)

    # Latest done generation per track.
    ranked = (
        select(
            TabGeneration.id.label("id"),
            func.row_number()
            .over(
                partition_by=TabGeneration.track_id,
                order_by=(TabGeneration.created_at.desc(), TabGeneration.id.desc()),
            )
            .label("rn"),
        )
        .join(Track, Track.id == TabGeneration.track_id)
        .where(*conditions)
        .subquery()
    )
    newest = func.coalesce(TabGeneration.completed_at, TabGeneration.created_at)
    page_query = (
        select(TabGeneration)
        .join(ranked, ranked.c.id == TabGeneration.id)
        .where(ranked.c.rn == 1)
        # TabGeneration.track is lazy="joined", so the track comes in the same query.
        .options(defer(TabGeneration.tab_data, raiseload=True))
        .order_by(newest.desc(), TabGeneration.id.desc())
        .limit(limit)
        .offset(offset)
    )
    count_query = (
        select(func.count(func.distinct(TabGeneration.track_id)))
        .join(Track, Track.id == TabGeneration.track_id)
        .where(*conditions)
    )

    generations = (await db.execute(page_query)).scalars().all()
    total = (await db.execute(count_query)).scalar_one()
    return generations, total


def _track_out(track: Track | None) -> TrackOut | None:
    return TrackOut.model_validate(track) if track is not None else None


@router.get("/tabs", response_model=CatalogTabsOut)
async def catalog_tabs(
    q: str | None = Query(None, max_length=100),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    generations, total = await _page(db, q, limit, offset)
    items = [
        TabJobOut(
            job_id=gen.id,
            status=gen.status,
            current_step=gen.current_step,
            has_guitar=gen.track.has_guitar if gen.track else None,
            tab_data=None,
            source=gen.source,
            error=None,
            track=_track_out(gen.track),
            created_at=gen.created_at,
            completed_at=gen.completed_at,
        )
        for gen in generations
    ]
    return CatalogTabsOut(items=items, total=total)
