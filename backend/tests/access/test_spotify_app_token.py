"""Client-credentials token cache, 401/429 handling, and user-token fallback."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from httpx import Response

from app.services import spotify_app_client
from app.services.spotify_app_client import SpotifyAppClient, app_token

from .helpers import APP_TOKEN, USER_REFRESHED, bearer_tokens, login, make_user, spotify_track_json, track_id

pytestmark = pytest.mark.asyncio


async def test_token_is_fetched_once_and_reused(spotify):
    client = SpotifyAppClient()
    await client.get_track("a")
    await client.search_tracks("b")
    await client.get_track("c")

    assert spotify.routes["token"].call_count == 1
    assert set(bearer_tokens(spotify.routes["track"])) == {f"Bearer {APP_TOKEN}"}


async def test_concurrent_requests_share_one_token_fetch(spotify):
    async def slow_token(request):
        await asyncio.sleep(0.05)
        return Response(200, json={"access_token": APP_TOKEN, "expires_in": 3600})

    spotify.routes["token"].mock(side_effect=slow_token)

    results = await asyncio.gather(*(SpotifyAppClient().get_track(f"t{i}") for i in range(10)))

    assert [r["spotify_id"] for r in results] == [f"t{i}" for i in range(10)]
    assert spotify.routes["token"].call_count == 1


async def test_token_refreshed_shortly_before_expiry(spotify, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(spotify_app_client.time, "monotonic", lambda: clock[0])
    tokens = iter(["first", "second"])
    spotify.routes["token"].mock(
        side_effect=lambda request: Response(200, json={"access_token": next(tokens), "expires_in": 3600})
    )

    assert await app_token.get() == "first"
    clock[0] += 3600 - 61  # still outside the 60 s margin
    assert await app_token.get() == "first"
    clock[0] += 2  # inside the margin
    assert await app_token.get() == "second"
    assert spotify.routes["token"].call_count == 2


async def test_401_refreshes_token_and_retries_once(spotify):
    tokens = iter(["stale", "fresh"])
    spotify.routes["token"].mock(
        side_effect=lambda request: Response(200, json={"access_token": next(tokens), "expires_in": 3600})
    )

    def track(request, tid):
        if request.headers["Authorization"] == "Bearer stale":
            return Response(401, json={"error": {"status": 401, "message": "The access token expired"}})
        return Response(200, json=spotify_track_json(tid))

    spotify.routes["track"].mock(side_effect=track)

    result = await SpotifyAppClient().get_track("abc")

    assert result["spotify_id"] == "abc"
    assert bearer_tokens(spotify.routes["track"]) == ["Bearer stale", "Bearer fresh"]
    assert spotify.routes["token"].call_count == 2


async def test_long_retry_after_becomes_429_for_the_caller(client, db, spotify):
    spotify.routes["search"].mock(return_value=Response(429, headers={"Retry-After": "30"}))
    login(client, await make_user(db, "account"))

    response = await client.get("/spotify/search", params={"q": "x"})

    assert response.status_code == 429
    assert response.json() == {"detail": "spotify_rate_limited"}
    assert response.headers["Retry-After"] == "30"
    assert spotify.routes["search"].call_count == 1  # no hammering


async def test_short_retry_after_is_waited_out(spotify, monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(spotify_app_client.asyncio, "sleep", fake_sleep)
    spotify.routes["track"].mock(side_effect=[
        Response(429, headers={"Retry-After": "1"}),
        Response(200, json=spotify_track_json("abc")),
    ])

    result = await SpotifyAppClient().get_track("abc")

    assert result["spotify_id"] == "abc"
    assert sleeps == [1.0]


async def test_bad_client_credentials_are_a_502(client, db, spotify):
    spotify.routes["token"].mock(return_value=Response(400, json={"error": "invalid_client"}))
    login(client, await make_user(db, "account"))

    response = await client.get("/spotify/tracks/" + track_id("abc"))

    assert response.status_code == 502
    assert response.json() == {"detail": "spotify_unavailable"}


async def test_unknown_track_is_404(client, db, spotify):
    spotify.routes["track"].mock(return_value=Response(400, json={"error": {"message": "invalid id"}}))
    login(client, await make_user(db, "account"))

    assert (await client.get("/spotify/tracks/" + track_id("bogus"))).json() == {"detail": "spotify_track_not_found"}
    response = await client.post("/tabs/generate", json={"spotify_track_id": track_id("bogus")})
    assert response.status_code == 404


async def test_linked_user_with_expired_token_refreshes_it(client, db, spotify):
    user = await make_user(db, "spotify")
    user.token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    await db.commit()
    login(client, user)

    assert (await client.get("/spotify/tracks/" + track_id("abc"))).status_code == 200
    assert bearer_tokens(spotify.routes["track"]) == [f"Bearer {USER_REFRESHED}"]
    assert b"grant_type=refresh_token" in spotify.routes["token"].calls[0].request.content


async def test_linked_user_with_revoked_token_falls_back_to_app_token(client, db, spotify):
    def token(request):
        if b"grant_type=refresh_token" in request.content:
            return Response(400, json={"error": "invalid_grant"})
        return Response(200, json={"access_token": APP_TOKEN, "expires_in": 3600})

    spotify.routes["token"].mock(side_effect=token)
    spotify.routes["track"].mock(side_effect=lambda request, tid: (
        Response(401) if request.headers["Authorization"] != f"Bearer {APP_TOKEN}"
        else Response(200, json=spotify_track_json(tid))
    ))
    login(client, await make_user(db, "spotify"))

    response = await client.get("/spotify/tracks/" + track_id("abc"))

    assert response.status_code == 200
    assert bearer_tokens(spotify.routes["track"])[-1] == f"Bearer {APP_TOKEN}"


async def test_revoked_link_on_playlists_reads_as_not_linked(client, db, spotify):
    spotify.routes["token"].mock(return_value=Response(400, json={"error": "invalid_grant"}))
    spotify.routes["playlists"].mock(return_value=Response(401))
    login(client, await make_user(db, "spotify"))

    response = await client.get("/spotify/playlists")

    assert response.status_code == 403
    assert response.json() == {"detail": "spotify_not_linked"}


async def test_account_generate_uses_app_token_for_unknown_track(client, db, pipeline, spotify):
    login(client, await make_user(db, "account"))

    response = await client.post("/tabs/generate", json={"spotify_track_id": track_id("newtrack")})

    assert response.status_code == 200
    assert response.json()["track"]["spotify_id"] == track_id("newtrack")
    assert bearer_tokens(spotify.routes["track"]) == [f"Bearer {APP_TOKEN}"]
    assert pipeline == [("tab", response.json()["job_id"])]


async def test_transport_errors_are_a_502(client, db, spotify):
    spotify.routes["search"].mock(side_effect=httpx.ConnectError("boom"))
    login(client, await make_user(db, "account"))

    response = await client.get("/spotify/search", params={"q": "x"})

    assert response.status_code == 502

