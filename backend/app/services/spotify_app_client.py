"""
Spotify app-token client (client-credentials flow).

Accounts that signed in with email/Google/Apple have no Spotify OAuth token,
but searching Spotify and looking up a track's metadata don't need one: the
app's own client-credentials token is enough. This module provides:

- `app_token`: an in-process cache of that token, refreshed ~60 s before it
  expires, behind an asyncio lock so concurrent requests fetch it only once.
- `SpotifyAppClient`: `search_tracks` / `get_track`, returning the same
  mapped shapes as `SpotifyClient`.
- `track_lookup(user, db)`: what routes use. The user's own token when they
  have Spotify linked (falling back to the app token if Spotify rejects it),
  the app token otherwise.

Guests never reach this module: every route that calls it requires an account.
"""

import asyncio
import logging
import time

import httpx
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User
from app.services.spotify_client import (
    MAX_INLINE_RETRY_AFTER,
    SEARCH_LIMIT_CAP,
    SPOTIFY_API_BASE,
    SPOTIFY_TOKEN_URL,
    SpotifyAuthError,
    SpotifyClient,
    _map_track,
    is_spotify_id,
    map_search,
    raise_for_status,
    rate_limited,
    retry_after_seconds,
    track_not_found,
    user_has_spotify,
)

logger = logging.getLogger(__name__)

# Refresh this many seconds before Spotify says the token expires.
EXPIRY_MARGIN_S = 60
HTTP_TIMEOUT_S = 30.0


class SpotifyAppToken:
    """Process-wide cache of the client-credentials access token."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._token: str | None = None
        self._expires_at = 0.0  # time.monotonic() deadline, margin already applied
        self._lock = asyncio.Lock()

    def _valid(self) -> bool:
        return self._token is not None and time.monotonic() < self._expires_at

    async def get(self) -> str:
        if self._valid():
            return self._token  # type: ignore[return-value]
        async with self._lock:
            # Another request may have refreshed it while we waited.
            if not self._valid():
                await self._fetch()
            return self._token  # type: ignore[return-value]

    async def invalidate(self, token: str) -> None:
        """Drop `token` if it is still the cached one (Spotify answered 401 to it)."""
        async with self._lock:
            if self._token == token:
                self._token = None
                self._expires_at = 0.0

    async def _fetch(self) -> None:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_S) as client:
            response = await client.post(
                SPOTIFY_TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(settings.spotify_client_id, settings.spotify_client_secret),
            )
        if response.status_code == 429:
            raise rate_limited(response)
        if not response.is_success:
            # Bad client id/secret or Spotify down. Never log the response body
            # verbatim at a level that might leak; the status is enough.
            logger.error("Spotify client-credentials token request failed: %s", response.status_code)
            raise HTTPException(status_code=502, detail="spotify_unavailable")
        data = response.json()
        self._token = data["access_token"]
        expires_in = float(data.get("expires_in", 3600))
        self._expires_at = time.monotonic() + max(0.0, expires_in - EXPIRY_MARGIN_S)


app_token = SpotifyAppToken()


class SpotifyAppClient:
    """Search and track lookup with the app token. No user data, no playlists."""

    def __init__(self, token_cache: SpotifyAppToken | None = None) -> None:
        self.tokens = token_cache or app_token

    async def _get(self, path: str, params: dict | None = None) -> dict:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_S) as client:

            async def send(bearer: str) -> httpx.Response:
                return await client.get(
                    f"{SPOTIFY_API_BASE}{path}",
                    headers={"Authorization": f"Bearer {bearer}"},
                    params=params or {},
                )

            token = await self.tokens.get()
            response = await send(token)

            if response.status_code == 401:
                # Revoked or expired early: refresh once and retry.
                await self.tokens.invalidate(token)
                token = await self.tokens.get()
                response = await send(token)
                if response.status_code == 401:
                    logger.error("Spotify rejected a fresh app token for %s", path)
                    raise HTTPException(status_code=502, detail="spotify_unavailable")

            if response.status_code == 429:
                wait = retry_after_seconds(response)
                if wait > MAX_INLINE_RETRY_AFTER:
                    raise rate_limited(response)
                await asyncio.sleep(wait)
                response = await send(token)
                if response.status_code == 429:
                    raise rate_limited(response)

        raise_for_status(response, path)
        return response.json()

    async def search_tracks(self, query: str, limit: int = 10, offset: int = 0) -> dict:
        data = await self._get(
            "/search",
            {"q": query, "type": "track", "limit": min(limit, SEARCH_LIMIT_CAP), "offset": offset},
        )
        return map_search(data)

    async def get_track(self, spotify_track_id: str) -> dict:
        data = await self._get(f"/tracks/{spotify_track_id}")
        return _map_track(data)


class TrackLookup:
    """Search / track metadata for a signed-in user, whichever token they can use."""

    def __init__(self, user: User, db: AsyncSession) -> None:
        self.user = user
        self.db = db

    async def _call(self, method: str, *args, **kwargs) -> dict:
        try:
            if user_has_spotify(self.user):
                try:
                    return await getattr(SpotifyClient(self.user, self.db), method)(*args, **kwargs)
                except SpotifyAuthError:
                    # Their Spotify link is broken (revoked, expired refresh token).
                    # Search and track metadata don't need their token, so carry on.
                    logger.info("User %s Spotify token rejected; using app token", self.user.id)
            return await getattr(SpotifyAppClient(), method)(*args, **kwargs)
        except httpx.HTTPStatusError as exc:
            if method == "get_track" and track_not_found(exc):
                raise HTTPException(status_code=404, detail="spotify_track_not_found") from exc
            logger.warning("Spotify %s failed: %s", method, exc.response.status_code)
            raise HTTPException(status_code=502, detail="spotify_unavailable") from exc
        except httpx.TransportError as exc:
            logger.warning("Spotify %s transport error: %s", method, type(exc).__name__)
            raise HTTPException(status_code=502, detail="spotify_unavailable") from exc

    async def search_tracks(self, query: str, limit: int = 10, offset: int = 0) -> dict:
        return await self._call("search_tracks", query=query, limit=limit, offset=offset)

    async def get_track(self, spotify_track_id: str) -> dict:
        if not is_spotify_id(spotify_track_id):
            raise HTTPException(status_code=404, detail="spotify_track_not_found")
        return await self._call("get_track", spotify_track_id)


def track_lookup(user: User, db: AsyncSession) -> TrackLookup:
    return TrackLookup(user, db)
