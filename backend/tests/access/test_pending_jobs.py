"""A queued job is not started twice; an orphaned one (pending for >10 min) is restarted."""

import pytest

from .helpers import login, make_tab, make_track, make_user, track_id

pytestmark = pytest.mark.asyncio


async def test_reposting_a_fresh_pending_job_does_not_rerun_it(client, db, pipeline, spotify):
    user = await make_user(db, "account")
    track = await make_track(db, "Queued", spotify_id=track_id("queued-1"))
    gen = await make_tab(db, track, status="pending", age_minutes=1)
    login(client, user)

    response = await client.post("/tabs/generate", json={"spotify_track_id": track_id("queued-1")})

    assert response.status_code == 200
    assert response.json()["job_id"] == gen.id
    assert pipeline == []


async def test_an_orphaned_pending_job_is_restarted(client, db, pipeline, spotify):
    user = await make_user(db, "account")
    track = await make_track(db, "Orphan", spotify_id=track_id("orphan-1"))
    gen = await make_tab(db, track, status="pending", age_minutes=30)
    login(client, user)

    response = await client.post("/tabs/generate", json={"spotify_track_id": track_id("orphan-1")})

    assert response.status_code == 200
    assert pipeline == [("tab", gen.id)]
