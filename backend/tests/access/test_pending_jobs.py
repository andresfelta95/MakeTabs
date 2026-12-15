"""A queued job is not started twice; an orphaned one (pending for >10 min) is restarted."""

import pytest

from .helpers import login, make_chip, make_tab, make_track, make_user

pytestmark = pytest.mark.asyncio

CASES = [("/tabs/generate", make_tab, "tab"), ("/chiptune/generate", make_chip, "chiptune")]


@pytest.mark.parametrize("path,make_gen,kind", CASES)
async def test_reposting_a_fresh_pending_job_does_not_rerun_it(path, make_gen, kind, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    track = await make_track(db, "Queued", spotify_id="queued-1")
    gen = await make_gen(db, track, status="pending", age_minutes=1)
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "queued-1"})

    assert response.status_code == 200
    assert response.json()["job_id"] == gen.id
    assert pipeline == []


@pytest.mark.parametrize("path,make_gen,kind", CASES)
async def test_an_orphaned_pending_job_is_restarted(path, make_gen, kind, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    track = await make_track(db, "Orphan", spotify_id="orphan-1")
    gen = await make_gen(db, track, status="pending", age_minutes=30)
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "orphan-1"})

    assert response.status_code == 200
    assert pipeline == [(kind, gen.id)]
