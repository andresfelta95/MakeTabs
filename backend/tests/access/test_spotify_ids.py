"""Only ids in Spotify's own format (22 letters and digits) are looked up; others don't exist."""

import pytest

from .helpers import login, make_folder, make_user, track_id

pytestmark = pytest.mark.asyncio

NOT_IDS = ["abc", track_id("a") + "0", track_id("a")[:-1] + "?", track_id("a")[:-1] + "-", track_id("a") + "\n", "\x00"]


@pytest.mark.parametrize("value", NOT_IDS)
@pytest.mark.parametrize("role", ["account", "spotify"])
async def test_other_track_ids_are_not_found(value, role, client, db, pipeline, spotify):
    user = await make_user(db, role)
    folder = await make_folder(db, user)
    items = f"/folders/{folder.id}/items"
    login(client, user)

    missing = [
        await client.post("/tabs/generate", json={"spotify_track_id": value}),
        await client.get("/tabs/track/" + _escaped(value)),
        await client.get("/spotify/tracks/" + _escaped(value)),
        await client.post(items, json={"spotify_track_id": value}),
    ]

    assert [r.status_code for r in missing] == [404] * 4
    assert missing[0].json() == missing[2].json() == {"detail": "spotify_track_not_found"}
    statuses = await client.get("/tabs/statuses", params={"ids": value})
    assert statuses.status_code == 200 and statuses.json() == {}
    assert (await client.delete(items, params={"spotify_track_id": value})).status_code == 204
    assert pipeline == [] and len(spotify.calls) == 0


async def test_other_playlist_ids_are_unavailable(client, db, spotify):
    login(client, await make_user(db, "spotify"))

    response = await client.get("/spotify/playlists/" + _escaped("abc?x=1") + "/tracks")

    assert response.status_code == 200
    assert response.json()["items"] == [] and response.json()["unavailable"] is True
    assert len(spotify.calls) == 0


def _escaped(value: str) -> str:
    return "".join(f"%{b:02X}" for b in value.encode())
