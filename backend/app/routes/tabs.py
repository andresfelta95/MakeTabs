"""
Tab generation routes.

POST /tabs/generate          — request tab generation for a Spotify track
GET  /tabs/{job_id}          — poll job status
GET  /tabs/{job_id}/audio    — download audio for a tab job as MP3
GET  /tabs/track/{spotify_id} — get cached tab by Spotify track ID
GET  /tabs/statuses          — bulk status for Spotify track IDs

Access (docs/accounts.md): job detail, audio and statuses are public so
guests can play the catalog; everything that requests work or reads a
user's history needs an account.
"""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.tab import TabGeneration, UserTabRequest
from app.models.track import Track
from app.models.user import User
from app.auth.deps import get_current_user, get_optional_user
from app.schemas.tab import GenerateTabRequest, TabJobOut
from app.schemas.track import TrackOut
from app.services.audio_pipeline import process_tab_job
from app.services.generation_limit import enforce_generation_limit
from app.services.retired import RETIRED_MESSAGE, tab_is_retired
from app.services.spotify_app_client import track_lookup
from app.services.spotify_client import is_spotify_id

router = APIRouter(prefix="/tabs", tags=["tabs"])


STALE_PENDING = timedelta(minutes=10)


def _is_stale_pending(created_at: datetime | None) -> bool:
    if created_at is None:
        return True
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created_at > STALE_PENDING

CURRENT_ALGORITHM = "5.2.0"  # 5.2.0: dotted notes no longer 1.5x too long; grace notes take no time

# Where the pipeline writes rendered audio (one file per job id).
AUDIO_DIR = Path("/app/audio")

# Upper bound on ids per /tabs/statuses call (a playlist page is at most 50).
MAX_STATUS_IDS = 100


@router.post("/generate", response_model=TabJobOut)
async def generate_tabs(
    body: GenerateTabRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    spotify_id = body.spotify_track_id
    if not is_spotify_id(spotify_id):
        raise HTTPException(status_code=404, detail="spotify_track_not_found")

    # Ensure track is cached locally
    result = await db.execute(select(Track).where(Track.spotify_id == spotify_id))
    track = result.scalar_one_or_none()

    limit_checked = False
    if track is None:
        # Unknown track means a new pipeline job: check the limit before
        # spending a Spotify call on it.
        await enforce_generation_limit(db, user)
        limit_checked = True
        # Fetch from Spotify (user token, or the app token) and cache
        track_data = await track_lookup(user, db).get_track(spotify_id)
        track = Track(**{k: v for k, v in track_data.items() if k != "has_guitar"})
        db.add(track)
        await db.flush()

    # Check if a tab generation already exists for this track
    result = await db.execute(
        select(TabGeneration)
        .where(TabGeneration.track_id == track.id)
        .order_by(TabGeneration.created_at.desc())
        .limit(1)
    )
    tab_gen = result.scalar_one_or_none()

    needs_reprocess = (
        tab_gen is None
        or tab_gen.status == "failed"
        or body.force
        or (tab_gen.status == "done" and tab_gen.algorithm_version != CURRENT_ALGORITHM)
        or (tab_gen.status == "done" and tab_is_retired(tab_gen.source))
    )
    if needs_reprocess:
        if not limit_checked:
            await enforce_generation_limit(db, user)
        tab_gen = TabGeneration(track_id=track.id, status="pending", algorithm_version=CURRENT_ALGORITHM)
        db.add(tab_gen)
        await db.flush()

    # Record this user's request
    request_record = UserTabRequest(
        user_id=user.id,
        track_id=track.id,
        tab_generation_id=tab_gen.id,
    )
    db.add(request_record)
    await db.commit()
    await db.refresh(tab_gen)

    # Run the pipeline only for a job created by this request, or one that has
    # sat in "pending" long enough to have been orphaned (e.g. by a restart).
    # Re-posting generate for a freshly queued job must not start the GPU twice.
    if needs_reprocess or (tab_gen.status == "pending" and _is_stale_pending(tab_gen.created_at)):
        background_tasks.add_task(
            process_tab_job,
            tab_gen.id,
            track.title,
            track.artist,
            track.duration_ms or 240000,
        )

    return _tab_job_out(tab_gen, track)


@router.get("/history", response_model=list[TabJobOut])
async def get_tab_history(
    limit: int = Query(30, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the current user's tab history (most recently requested first, deduped by track)."""
    result = await db.execute(
        select(TabGeneration, Track)
        .join(UserTabRequest, UserTabRequest.tab_generation_id == TabGeneration.id)
        .join(Track, Track.id == TabGeneration.track_id)
        .where(UserTabRequest.user_id == user.id)
        .order_by(UserTabRequest.requested_at.desc())
    )
    seen: set[str] = set()
    tabs: list[dict] = []
    for tab_gen, track in result:
        if track.id not in seen:
            seen.add(track.id)
            tabs.append(_tab_job_out(tab_gen, track))
        if len(tabs) >= limit:
            break
    return tabs


@router.get("/track/{spotify_track_id}", response_model=TabJobOut)
async def get_tab_by_spotify_id(
    spotify_track_id: str,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not is_spotify_id(spotify_track_id):
        raise HTTPException(status_code=404, detail="Track not found")
    result = await db.execute(select(Track).where(Track.spotify_id == spotify_track_id))
    track = result.scalar_one_or_none()
    if not track:
        raise HTTPException(status_code=404, detail="Track not found")

    result = await db.execute(
        select(TabGeneration)
        .where(TabGeneration.track_id == track.id)
        .order_by(TabGeneration.created_at.desc())
        .limit(1)
    )
    tab_gen = result.scalar_one_or_none()
    if not tab_gen:
        raise HTTPException(status_code=404, detail="No tab generated for this track yet")

    return _tab_job_out(tab_gen, track)


@router.get("/statuses")
async def get_tab_statuses(
    ids: str = Query(...),
    _: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    """Return tab status for a comma-separated list of Spotify track IDs."""
    spotify_ids = list(dict.fromkeys(i.strip() for i in ids.split(",") if is_spotify_id(i.strip())))[:MAX_STATUS_IDS]
    if not spotify_ids:
        return {}

    result = await db.execute(
        select(Track.spotify_id, TabGeneration.status, TabGeneration.id, TabGeneration.source)
        .join(TabGeneration, TabGeneration.track_id == Track.id)
        .where(Track.spotify_id.in_(spotify_ids))
        .order_by(TabGeneration.created_at.desc())
    )

    statuses: dict = {}
    for row in result:
        if row.spotify_id not in statuses:
            status = "failed" if row.status == "done" and tab_is_retired(row.source) else row.status
            statuses[row.spotify_id] = {"status": status, "job_id": str(row.id)}
    return statuses


@router.get("/{job_id}/audio")
async def download_tab_audio(
    job_id: str,
    _: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    """Serve the WAV that was rendered during tab generation."""
    result = await db.execute(select(TabGeneration).where(TabGeneration.id == job_id))
    tab_gen = result.scalar_one_or_none()
    if not tab_gen:
        raise HTTPException(status_code=404, detail="Job not found")
    if tab_is_retired(tab_gen.source):
        raise HTTPException(status_code=404, detail="Audio not available — regenerate the tab to create it")

    audio_dir = AUDIO_DIR
    wav_path = audio_dir / f"{job_id}.wav"
    legacy_mp3 = audio_dir / f"{job_id}.mp3"  # tabs generated before the WAV switch
    if wav_path.exists():
        path, mime, ext = wav_path, "audio/wav", "wav"
    elif legacy_mp3.exists():
        path, mime, ext = legacy_mp3, "audio/mpeg", "mp3"
    else:
        raise HTTPException(status_code=404, detail="Audio not available — regenerate the tab to create it")

    result = await db.execute(select(Track).where(Track.id == tab_gen.track_id))
    track = result.scalar_one_or_none()
    safe = re.sub(r"[^a-z0-9_\- ]", "_", f"{track.title} - {track.artist}" if track else job_id, flags=re.IGNORECASE)

    return FileResponse(
        str(path),
        media_type=mime,
        filename=f"{safe}_guitar.{ext}",
    )


@router.get("/{job_id}", response_model=TabJobOut)
async def get_tab_job(
    job_id: str,
    _: User | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(TabGeneration).where(TabGeneration.id == job_id))
    tab_gen = result.scalar_one_or_none()
    if not tab_gen:
        raise HTTPException(status_code=404, detail="Job not found")

    result = await db.execute(select(Track).where(Track.id == tab_gen.track_id))
    track = result.scalar_one_or_none()

    return _tab_job_out(tab_gen, track)


def _tab_job_out(tab_gen: TabGeneration, track: Track) -> dict:
    track_out = TrackOut(
        spotify_id=track.spotify_id,
        title=track.title,
        artist=track.artist,
        album=track.album,
        duration_ms=track.duration_ms,
        preview_url=track.preview_url,
        image_url=track.image_url,
        has_guitar=track.has_guitar,
    )
    retired = tab_gen.status == "done" and tab_is_retired(tab_gen.source)
    return TabJobOut(
        job_id=tab_gen.id,
        status="failed" if retired else tab_gen.status,
        current_step=tab_gen.current_step,
        has_guitar=track.has_guitar,
        tab_data=None if retired else tab_gen.tab_data,
        source=None if retired else tab_gen.source,
        error=RETIRED_MESSAGE if retired else tab_gen.error_message,
        track=track_out,
        created_at=tab_gen.created_at,
        completed_at=tab_gen.completed_at,
    )
