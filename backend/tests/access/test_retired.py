"""Results built from sources MakeTabs no longer uses (Songsterr) are never
served: not in the catalog, reported as failed with a regenerate message, and
rebuilt when requested (app/services/retired.py)."""

import pytest

from app.services.retired import RETIRED_MESSAGE

from .helpers import login, make_chip, make_tab, make_track, make_user

pytestmark = pytest.mark.asyncio

SONGSTERR_ERA = "2.6.0"   # last chiptune algorithm before our own transcription
STALE_EXPERIMENT = "2.8.0"  # leftover rows from a reverted experiment


async def test_catalog_leaves_out_retired_rows(client, db):
    a = await make_track(db, "Alpha", "Band")
    b = await make_track(db, "Bravo", "Band")
    c = await make_track(db, "Charlie", "Band")
    await make_tab(db, a, source="songsterr")
    await make_tab(db, b, source="ml")
    await make_chip(db, a, algorithm=SONGSTERR_ERA)
    await make_chip(db, b, algorithm=STALE_EXPERIMENT)
    await make_chip(db, c)
    login(client, None)

    tabs = (await client.get("/catalog/tabs")).json()
    chips = (await client.get("/catalog/chiptunes")).json()

    assert [i["track"]["title"] for i in tabs["items"]] == ["Bravo"]
    assert tabs["total"] == 1
    assert [i["track"]["title"] for i in chips["items"]] == ["Charlie"]
    assert chips["total"] == 1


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


@pytest.mark.parametrize("version", [SONGSTERR_ERA, STALE_EXPERIMENT, "1.0.0"])
async def test_retired_chiptune_detail_is_a_failed_job_without_data(version, client, db):
    track = await make_track(db)
    chip = await make_chip(db, track, algorithm=version)
    login(client, None)

    body = (await client.get(f"/chiptune/{chip.id}")).json()

    assert body["status"] == "failed"
    assert body["chiptune_data"] is None
    assert body["error"] == RETIRED_MESSAGE


async def test_statuses_report_retired_tabs_as_failed(client, db):
    track = await make_track(db, spotify_id="old")
    await make_tab(db, track, source="songsterr")
    login(client, None)

    body = (await client.get("/tabs/statuses", params={"ids": "old"})).json()

    assert body["old"]["status"] == "failed"


@pytest.mark.parametrize("path, make, kwargs", [
    ("/tabs/generate", make_tab, {"source": "songsterr"}),
    ("/chiptune/generate", make_chip, {"algorithm": SONGSTERR_ERA}),
])
async def test_requesting_a_retired_song_rebuilds_it(path, make, kwargs, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    track = await make_track(db, spotify_id="retired")
    old = await make(db, track, **kwargs)
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "retired"})

    assert response.status_code == 200
    assert response.json()["job_id"] != old.id
    assert len(pipeline) == 1
