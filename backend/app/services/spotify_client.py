"""
Spotify Web API client (user token).

Wraps all Spotify API calls made with a signed-in user's own OAuth token,
handles token refresh automatically, and maps responses to internal schema
shapes. For users without a linked Spotify account, search and track lookups
go through the app token instead (app/services/spotify_app_client.py).

Error handling shared with the app client:
- 429 from Spotify: a short Retry-After (<= MAX_INLINE_RETRY_AFTER s) is
  waited out and retried once; otherwise the caller gets 429
  {"detail": "spotify_rate_limited"} with the Retry-After header passed on.
- 401 from Spotify: the token is refreshed and the call retried once; if that
  still fails, SpotifyAuthError is raised.
"""

import asyncio
import re
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from app.services.token_service import decrypt, encrypt

SPOTIFY_API_BASE = "https://api.spotify.com/v1"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"

# Retry-After values at or below this are waited out in-request (seconds).
MAX_INLINE_RETRY_AFTER = 2.0
# Spotify caps search results at 10 for apps in development mode
SEARCH_LIMIT_CAP = 10


_SPOTIFY_ID = re.compile(r"[A-Za-z0-9]{22}")


def is_spotify_id(value: str) -> bool:
    """Track and playlist ids are 22 letters and digits; only those go into a Spotify URL."""
    return _SPOTIFY_ID.fullmatch(value) is not None


class SpotifyAuthError(Exception):
    """Spotify rejected our credentials (refresh failed, or 401 after a refresh)."""


def user_has_spotify(user: User | None) -> bool:
    """Same rule as app.auth.deps.require_spotify_user: a usable linked Spotify account."""
    return bool(user is not None and user.spotify_id and user.refresh_token_enc)


def retry_after_seconds(response: httpx.Response) -> float:
    try:
        return max(0.0, float(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 1.0


def rate_limited(response: httpx.Response) -> HTTPException:
    """429 for our own caller, passing Spotify's Retry-After through."""
    retry_after = retry_after_seconds(response)
    return HTTPException(
        status_code=429,
        detail="spotify_rate_limited",
        headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
    )


def raise_for_status(response: httpx.Response, path: str) -> None:
    if not response.is_success:
        raise httpx.HTTPStatusError(
            f"{response.status_code} from {path}: {response.text}",
            request=response.request,
            response=response,
        )


def track_not_found(exc: httpx.HTTPStatusError) -> bool:
    """Spotify answers 400 (invalid id) or 404 (unknown id) for bad track ids."""
    return exc.response.status_code in (400, 404)


class SpotifyClient:
    def __init__(self, user: User, db: AsyncSession):
        self.user = user
        self.db = db

    async def _get_access_token(self, force_refresh: bool = False) -> str:
        """Return a valid access token, refreshing if expired."""
        if not user_has_spotify(self.user):
            raise SpotifyAuthError("user has no linked Spotify account")

        now = datetime.now(timezone.utc)
        expires_at = self.user.token_expires_at

        # Make it timezone-aware if stored as naive datetime
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if (
            force_refresh
            or not self.user.access_token_enc
            or expires_at is None
            or expires_at <= now + timedelta(seconds=60)
        ):
            await self._refresh_token()

        return decrypt(self.user.access_token_enc)

    async def _refresh_token(self) -> None:
        refresh_token = decrypt(self.user.refresh_token_enc)

        def _sync_refresh() -> httpx.Response:
            with httpx.Client(timeout=30.0) as client:
                return client.post(
                    SPOTIFY_TOKEN_URL,
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                    auth=(settings.spotify_client_id, settings.spotify_client_secret),
                )

        response = await asyncio.to_thread(_sync_refresh)
        if response.status_code == 429:
            raise rate_limited(response)
        if response.status_code in (400, 401):
            # invalid_grant: the user revoked us or the refresh token expired
            raise SpotifyAuthError(f"token refresh failed: {response.status_code}")
        raise_for_status(response, "/api/token")
        data = response.json()

        self.user.access_token_enc = encrypt(data["access_token"])
        self.user.token_expires_at = datetime.now(timezone.utc) + timedelta(
            seconds=data["expires_in"]
        )
        # Spotify only returns a new refresh token if the old one is rotated
        if "refresh_token" in data:
            self.user.refresh_token_enc = encrypt(data["refresh_token"])

        self.db.add(self.user)
        await self.db.commit()

    async def _get(self, path: str, params: dict | None = None) -> dict:
        token = await self._get_access_token()

        def _sync_get(bearer: str) -> httpx.Response:
            with httpx.Client(timeout=30.0) as client:
                return client.get(
                    f"{SPOTIFY_API_BASE}{path}",
                    headers={"Authorization": f"Bearer {bearer}"},
                    params=params or {},
                )

        response = await asyncio.to_thread(_sync_get, token)

        if response.status_code == 401:
            token = await self._get_access_token(force_refresh=True)
            response = await asyncio.to_thread(_sync_get, token)
            if response.status_code == 401:
                raise SpotifyAuthError(f"401 from {path} after refresh")

        if response.status_code == 429:
            if retry_after_seconds(response) > MAX_INLINE_RETRY_AFTER:
                raise rate_limited(response)
            await asyncio.sleep(retry_after_seconds(response))
            response = await asyncio.to_thread(_sync_get, token)
            if response.status_code == 429:
                raise rate_limited(response)

        raise_for_status(response, path)
        return response.json()

    async def get_profile(self) -> dict:
        return await self._get("/me")

    async def get_playlists(self, limit: int = 20, offset: int = 0) -> dict:
        data = await self._get("/me/playlists", {"limit": limit, "offset": offset})
        return {
            "items": [_map_playlist(p, self.user.spotify_id) for p in data["items"] if p],
            "total": data["total"],
            "limit": data["limit"],
            "offset": data["offset"],
        }

    async def get_playlist_tracks(
        self, playlist_id: str, limit: int = 20, offset: int = 0
    ) -> dict:
        """A playlist's songs.

        Spotify's February 2026 Web API change removed GET /playlists/{id}/tracks
        (it answers 403) for GET /playlists/{id}/items, where each entry's song
        is `item` (formerly `track`). Spotify only shares the songs of playlists
        the user owns or collaborates on: for any other it answers 403/404,
        which comes back as `unavailable` rather than an empty playlist.
        """
        if not is_spotify_id(playlist_id):
            return {"items": [], "total": 0, "limit": limit, "offset": offset, "unavailable": True}
        try:
            data = await self._get(
                f"/playlists/{playlist_id}/items",
                {"limit": limit, "offset": offset, "additional_types": "track"},
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (403, 404):
                return {"items": [], "total": 0, "limit": limit, "offset": offset, "unavailable": True}
            raise
        tracks = []
        for entry in data.get("items") or []:
            song = (entry or {}).get("item") or (entry or {}).get("track")
            # local files have no id; podcast episodes aren't songs
            if not song or not song.get("id") or song.get("type", "track") != "track":
                continue
            tracks.append(_map_track(song))
        return {"items": tracks, "total": data.get("total", len(tracks)), "limit": limit, "offset": offset}

    async def search_tracks(self, query: str, limit: int = 10, offset: int = 0) -> dict:
        data = await self._get(
            "/search",
            {"q": query, "type": "track", "limit": min(limit, SEARCH_LIMIT_CAP), "offset": offset},
        )
        return map_search(data)

    async def get_track(self, spotify_track_id: str) -> dict:
        data = await self._get(f"/tracks/{spotify_track_id}")
        return _map_track(data)


def map_search(data: dict) -> dict:
    tracks = data["tracks"]
    return {
        "items": [_map_track(t) for t in tracks["items"] if t is not None],
        "total": tracks["total"],
        "limit": tracks["limit"],
        "offset": tracks["offset"],
    }


def _map_playlist(p: dict, me: str | None = None) -> dict:
    images = p.get("images") or []
    # February 2026: the playlist's `tracks` object was renamed `items`.
    contents = p.get("items") or p.get("tracks") or {}
    owner = (p.get("owner") or {}).get("id")
    return {
        "id": p["id"],
        "name": p["name"],
        "track_count": contents.get("total", 0),
        "image_url": images[0]["url"] if images else None,
        # Spotify shares the songs only of playlists you own or collaborate on.
        "shared": bool(p.get("collaborative")) or owner is None or owner == me,
    }


def _map_track(t: dict) -> dict:
    images = t.get("album", {}).get("images") or []
    artists = t.get("artists") or []
    return {
        "spotify_id": t["id"],
        "title": t["name"],
        "artist": ", ".join(a["name"] for a in artists),
        "album": t.get("album", {}).get("name"),
        "duration_ms": t.get("duration_ms"),
        "preview_url": t.get("preview_url"),
        "image_url": images[0]["url"] if images else None,
        "has_guitar": None,
    }
