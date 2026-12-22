"""
Public catalog — what guests can browse and play (docs/accounts.md, "Access rules").
Owner: backend-access.

GET /catalog/tabs       — finished tabs, newest first
GET /catalog/chiptunes  — finished chiptunes, newest first

Both list only `status == "done"` generations, one per track (that track's
latest done generation), newest first, optionally filtered by `q` against
the track title or artist (case-insensitive substring). Each call runs two
queries: the page (track eagerly joined) and the count. The heavy
`tab_data` / `chiptune_data` columns are never loaded — items carry null
there; the detail endpoints return them.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.database import get_db
from app.models.chiptune import ChiptuneGeneration
from app.models.tab import TabGeneration
from app.models.track import Track
from app.schemas.catalog import CatalogChiptunesOut, CatalogTabsOut
from app.schemas.chiptune import ChiptuneJobOut
from app.schemas.tab import TabJobOut
from app.schemas.track import TrackOut
from app.services.retired import RETIRED_CHIPTUNE_VERSION_PREFIXES, RETIRED_TAB_SOURCES

router = APIRouter(prefix="/catalog", tags=["catalog"])


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filters(model, q: str | None) -> list:
    conditions = [model.status == "done"]
    # Results built from sources MakeTabs no longer uses are not listed
    # (app/services/retired.py); they reappear once regenerated.
    if model is TabGeneration:
        conditions.append(or_(TabGeneration.source.is_(None), TabGeneration.source.not_in(RETIRED_TAB_SOURCES)))
    elif model is ChiptuneGeneration:
        conditions.extend(
            ~ChiptuneGeneration.algorithm_version.startswith(prefix, autoescape=True)
            for prefix in RETIRED_CHIPTUNE_VERSION_PREFIXES
        )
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


async def _page(db: AsyncSession, model, heavy_column, q: str | None, limit: int, offset: int):
    """(generations for this page, total distinct tracks) for a generation model."""
    conditions = _filters(model, q)

    # Latest done generation per track.
    ranked = (
        select(
            model.id.label("id"),
            func.row_number()
            .over(partition_by=model.track_id, order_by=(model.created_at.desc(), model.id.desc()))
            .label("rn"),
        )
        .join(Track, Track.id == model.track_id)
        .where(*conditions)
        .subquery()
    )
    newest = func.coalesce(model.completed_at, model.created_at)
    page_query = (
        select(model)
        .join(ranked, ranked.c.id == model.id)
        .where(ranked.c.rn == 1)
        # model.track is lazy="joined", so the track comes in the same query.
        .options(defer(heavy_column, raiseload=True))
        .order_by(newest.desc(), model.id.desc())
        .limit(limit)
        .offset(offset)
    )
    count_query = (
        select(func.count(func.distinct(model.track_id)))
        .join(Track, Track.id == model.track_id)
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
    generations, total = await _page(db, TabGeneration, TabGeneration.tab_data, q, limit, offset)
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


@router.get("/chiptunes", response_model=CatalogChiptunesOut)
async def catalog_chiptunes(
    q: str | None = Query(None, max_length=100),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    generations, total = await _page(
        db, ChiptuneGeneration, ChiptuneGeneration.chiptune_data, q, limit, offset
    )
    items = [
        ChiptuneJobOut(
            job_id=gen.id,
            status=gen.status,
            current_step=gen.current_step,
            chiptune_data=None,
            error=None,
            track=_track_out(gen.track),
            created_at=gen.created_at,
            completed_at=gen.completed_at,
        )
        for gen in generations
    ]
    return CatalogChiptunesOut(items=items, total=total)
