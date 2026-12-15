"""Per-user limit on new pipeline jobs: 429 generation_rate_limited."""

import pytest

from app.services.generation_limit import GENERATION_LIMIT_PER_HOUR, jobs_started_recently

from .helpers import (
    login,
    make_chip,
    make_chip_request,
    make_tab,
    make_tab_request,
    make_track,
    make_user,
    row_counts,
)

pytestmark = pytest.mark.asyncio

GENERATE = ["/tabs/generate", "/chiptune/generate"]


async def started_jobs(db, user, count, age_minutes=5):
    """`count` request rows that each started their own generation, tabs and chiptunes mixed."""
    for i in range(count):
        track = await make_track(db, f"Started {i}")
        if i % 2:
            gen = await make_chip(db, track, age_minutes=age_minutes)
            await make_chip_request(db, user, gen, age_minutes=age_minutes)
        else:
            gen = await make_tab(db, track, age_minutes=age_minutes)
            await make_tab_request(db, user, gen, age_minutes=age_minutes)


@pytest.mark.parametrize("path", GENERATE)
async def test_limit_blocks_new_jobs(path, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    await started_jobs(db, user, GENERATION_LIMIT_PER_HOUR)
    before = await row_counts(db)
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "one-too-many"})

    assert response.status_code == 429
    assert response.json() == {"detail": "generation_rate_limited"}
    assert pipeline == []
    assert len(spotify.calls) == 0  # checked before spending a Spotify call
    assert await row_counts(db) == before


@pytest.mark.parametrize("path", GENERATE)
async def test_below_limit_is_allowed(path, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    await started_jobs(db, user, GENERATION_LIMIT_PER_HOUR - 1)
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "last-one"})

    assert response.status_code == 200
    assert len(pipeline) == 1


@pytest.mark.parametrize("path, make", [("/tabs/generate", make_tab), ("/chiptune/generate", make_chip)])
async def test_cached_results_are_free_even_at_the_limit(path, make, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    await started_jobs(db, user, GENERATION_LIMIT_PER_HOUR)
    cached = await make_track(db, "Cached", spotify_id="cached")
    gen = await make(db, cached)
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "cached"})

    assert response.status_code == 200
    assert response.json()["job_id"] == gen.id
    assert pipeline == []


@pytest.mark.parametrize("path, make", [("/tabs/generate", make_tab), ("/chiptune/generate", make_chip)])
@pytest.mark.parametrize("why", ["force", "failed", "stale_algorithm"])
async def test_reprocessing_counts_as_a_new_job(path, make, why, client, db, pipeline, spotify):
    user = await make_user(db, "account")
    await started_jobs(db, user, GENERATION_LIMIT_PER_HOUR)
    track = await make_track(db, "Known", spotify_id="known")
    await make(
        db, track,
        status="failed" if why == "failed" else "done",
        algorithm="0.0.1" if why == "stale_algorithm" else None,
    )
    login(client, user)

    response = await client.post(path, json={"spotify_track_id": "known", "force": why == "force"})

    assert response.status_code == 429
    assert pipeline == []


async def test_old_requests_and_cache_hits_do_not_count(db):
    user = await make_user(db, "account")
    other = await make_user(db, "account")

    await started_jobs(db, user, 5, age_minutes=61)  # outside the window
    await started_jobs(db, user, 3, age_minutes=10)  # count

    # Cache hits: someone else started the job, this user requested it later.
    for i in range(4):
        track = await make_track(db, f"Shared {i}")
        tab = await make_tab(db, track, age_minutes=30)
        await make_tab_request(db, other, tab, age_minutes=30)
        await make_tab_request(db, user, tab, age_minutes=5)
        chip = await make_chip(db, track, age_minutes=30)
        await make_chip_request(db, other, chip, age_minutes=30)
        await make_chip_request(db, user, chip, age_minutes=5)

    assert await jobs_started_recently(db, user) == 3
    assert await jobs_started_recently(db, other) == 8


async def test_limit_is_per_user(client, db, pipeline, spotify):
    busy = await make_user(db, "account")
    fresh = await make_user(db, "account")
    await started_jobs(db, busy, GENERATION_LIMIT_PER_HOUR)
    login(client, fresh)

    assert (await client.post("/tabs/generate", json={"spotify_track_id": "x"})).status_code == 200


async def test_generate_records_count_toward_the_limit(client, db, pipeline, spotify):
    """End to end: rows written by the real generate routes are what the limiter counts."""
    user = await make_user(db, "account")
    login(client, user)

    await client.post("/tabs/generate", json={"spotify_track_id": "a"})
    await client.post("/chiptune/generate", json={"spotify_track_id": "a"})
    await client.post("/tabs/generate", json={"spotify_track_id": "a"})  # cache hit (pending job)
    await client.post("/chiptune/generate", json={"spotify_track_id": "a"})  # cache hit

    assert await jobs_started_recently(db, user) == 2
