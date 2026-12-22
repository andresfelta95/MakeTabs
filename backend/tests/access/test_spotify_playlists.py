"""Playlists after Spotify's February 2026 Web API change.

GET /playlists/{id}/tracks was removed (it answers 403) for /playlists/{id}/items,
each entry's song moved from `track` to `item`, and a playlist's `tracks` object
became `items`. Spotify only shares the songs of playlists you own or collaborate on.
"""

import pytest
from httpx import Response

from .helpers import login, make_user, spotify_track_json, track_id

pytestmark = pytest.mark.asyncio


async def test_playlist_songs_come_from_the_items_endpoint(client, db, spotify):
    spotify.routes["playlist_tracks"].mock(return_value=Response(200, json={
        "items": [
            {"item": spotify_track_json("a", "First")},
            {"track": spotify_track_json("b", "Old shape")},
            {"item": {"id": None, "name": "Local file", "type": "track"}},
            {"item": {"id": "ep1", "name": "Podcast", "type": "episode"}},
            {"item": None},
        ],
        "total": 5, "limit": 50, "offset": 0,
    }))
    login(client, await make_user(db, "spotify"))

    response = await client.get("/spotify/playlists/" + track_id("p1") + "/tracks?limit=50")

    assert response.status_code == 200
    body = response.json()
    assert [t["spotify_id"] for t in body["items"]] == ["a", "b"]
    assert body["unavailable"] is False
    assert f"/playlists/{track_id('p1')}/items" in str(spotify.routes["playlist_tracks"].calls[-1].request.url)


@pytest.mark.parametrize("status", [403, 404])
async def test_a_playlist_spotify_will_not_share_is_unavailable_not_empty(client, db, spotify, status):
    spotify.routes["playlist_tracks"].mock(return_value=Response(status))
    login(client, await make_user(db, "spotify"))

    response = await client.get("/spotify/playlists/" + track_id("p1") + "/tracks")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["unavailable"] is True


async def test_playlists_say_which_ones_spotify_shares_and_count_the_new_items_field(client, db, spotify):
    user = await make_user(db, "spotify")
    spotify.routes["playlists"].mock(return_value=Response(200, json={
        "items": [
            {"id": "mine", "name": "Mine", "owner": {"id": user.spotify_id}, "items": {"total": 7}, "images": []},
            {"id": "followed", "name": "Followed", "owner": {"id": "someone"}, "tracks": {"total": 3}, "images": []},
            {"id": "collab", "name": "Collab", "owner": {"id": "someone"}, "collaborative": True,
             "items": {"total": 2}, "images": []},
            None,
        ],
        "total": 3, "limit": 50, "offset": 0,
    }))
    login(client, user)

    items = (await client.get("/spotify/playlists?limit=50")).json()["items"]

    assert [(p["id"], p["track_count"], p["shared"]) for p in items] == [
        ("mine", 7, True), ("followed", 3, False), ("collab", 2, True),
    ]
