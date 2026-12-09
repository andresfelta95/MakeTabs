"""
Spotify proxy routes — all Spotify API calls go through here.
Tokens are never exposed to the frontend.

Access (docs/accounts.md):
- search and track lookup: any signed-in account. Users with Spotify linked
  use their own token; everyone else uses the app's client-credentials token.
- playlists: Spotify must be linked (403 spotify_not_linked otherwise).
- guests: 401 everywhere — guests never cause a Spotify call.
"""

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user, require_spotify_user
from app.database import get_db
from app.models.user import User
from app.schemas.track import PaginatedPlaylists, PaginatedTracks, TrackOut
from app.services.spotify_app_client import track_lookup
from app.services.spotify_client import SpotifyAuthError, SpotifyClient

router = APIRouter(prefix="/spotify", tags=["spotify"])


@contextmanager
def _linked_spotify():
    """A revoked/expired Spotify link behaves like no link: the user must reconnect."""
    try:
        yield
    except SpotifyAuthError as exc:
        raise HTTPException(status_code=403, detail="spotify_not_linked") from exc


@router.get("/playlists", response_model=PaginatedPlaylists)
async def get_playlists(
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    user: User = Depends(require_spotify_user),
    db: AsyncSession = Depends(get_db),
):
    with _linked_spotify():
        return await SpotifyClient(user, db).get_playlists(limit=limit, offset=offset)


@router.get("/playlists/{playlist_id}/tracks", response_model=PaginatedTracks)
async def get_playlist_tracks(
    playlist_id: str,
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    user: User = Depends(require_spotify_user),
    db: AsyncSession = Depends(get_db),
):
    with _linked_spotify():
        return await SpotifyClient(user, db).get_playlist_tracks(
            playlist_id, limit=limit, offset=offset
        )


@router.get("/search", response_model=PaginatedTracks)
async def search_tracks(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(10, ge=1, le=50),
    offset: int = Query(0, ge=0, le=1000),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await track_lookup(user, db).search_tracks(query=q, limit=limit, offset=offset)


@router.get("/tracks/{spotify_track_id}", response_model=TrackOut)
async def get_track(
    spotify_track_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await track_lookup(user, db).get_track(spotify_track_id)
