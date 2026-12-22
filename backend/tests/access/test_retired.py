"""Results built from sources MakeTabs no longer uses (Songsterr) are never
served: not in the catalog, reported as failed with a regenerate message, and
rebuilt when requested (app/services/retired.py)."""

import pytest

from app.services.retired import RETIRED_MESSAGE

from .helpers import login, make_tab, make_track, make_user, track_id

pytestmark = pytest.mark.asyncio


async def test_catalog_leaves_out_retired_rows(client, db):
    a = await make_track(db, "Alpha", "Band")
    b = await make_track(db, "Bravo", "Band")
    await make_tab(db, a, source="songsterr")
    await make_tab(db, b, source="ml")
    login(client, None)

    tabs = (await client.get("/catalog/tabs")).json()

    assert [i["track"]["title"] for i in tabs["items"]] == ["Bravo"]
    assert tabs["total"] == 1


async def test_retired_tab_detail_is_a_failed_job_without_data(client, db):
    track = await make_track(db)
    tab = await make_tab(db, track, source="songsterr")
    login(client, None)

    body = (await client.get(f"/tabs/{tab.id}")).json()

    assert body["status"] == "failed"
    assert body["tab_data"] is None
    assert body["source"] is None
    assert body["error"] == RETIRED_MESSAGE
    assert (await client.get(f"/tabs/{tab.id}/audio")).status_code == 404


async def test_statuses_report_retired_tabs_as_failed(client, db):
    track = await make_track(db, spotify_id=track_id("old"))
    await make_tab(db, track, source="songsterr")
    login(client, None)

    body = (await client.get("/tabs/statuses", params={"ids": track.spotify_id})).json()

    assert body[track.spotify_id]["status"] == "failed"


async def test_requesting_a_retired_song_rebuilds_it(client, db, pipeline, spotify):
    user = await make_user(db, "account")
    track = await make_track(db, spotify_id=track_id("retired"))
    old = await make_tab(db, track, source="songsterr")
    login(client, user)

    response = await client.post("/tabs/generate", json={"spotify_track_id": track_id("retired")})

    assert response.status_code == 200
    assert response.json()["job_id"] != old.id
    assert len(pipeline) == 1
