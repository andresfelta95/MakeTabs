"""GET /catalog/tabs: filtering, dedupe, order, paging, q."""

import pytest

from .helpers import login, make_tab, make_track

pytestmark = pytest.mark.asyncio

PATH = "/catalog/tabs"


def titles(body) -> list[str]:
    return [item["track"]["title"] for item in body["items"]]


async def test_only_done_one_per_track_newest_first(client, db):
    a = await make_track(db, "Alpha", "Band A")
    b = await make_track(db, "Bravo", "Band B")
    c = await make_track(db, "Charlie", "Band C")
    d = await make_track(db, "Delta", "Band D")

    old_a = await make_tab(db, a, age_minutes=300)
    new_a = await make_tab(db, a, age_minutes=10)       # latest done for Alpha
    await make_tab(db, a, status="failed", age_minutes=1)  # newer but failed: ignored
    await make_tab(db, b, age_minutes=60)
    await make_tab(db, b, status="processing", age_minutes=2)
    await make_tab(db, c, age_minutes=30)
    await make_tab(db, d, status="pending")              # never finished: not listed
    login(client, None)

    body = (await client.get(PATH)).json()

    assert titles(body) == ["Alpha", "Charlie", "Bravo"]
    assert body["total"] == 3
    assert body["items"][0]["job_id"] == new_a.id != old_a.id
    assert all(item["status"] == "done" for item in body["items"])
    # Heavy payloads stay out of the list; the detail endpoint has them.
    assert all(item["tab_data"] is None for item in body["items"])
    assert body["items"][0]["track"]["artist"] == "Band A"
    assert set(body["items"][0]) >= {"job_id", "status", "current_step", "track", "created_at", "completed_at"}


async def test_pagination(client, db):
    for i in range(7):
        await make_tab(db, await make_track(db, f"Song {i}", "Band"), age_minutes=100 - i)  # Song 6 newest
    login(client, None)

    first = (await client.get(PATH, params={"limit": 3})).json()
    second = (await client.get(PATH, params={"limit": 3, "offset": 3})).json()
    last = (await client.get(PATH, params={"limit": 3, "offset": 6})).json()
    beyond = (await client.get(PATH, params={"limit": 3, "offset": 50})).json()

    assert titles(first) == ["Song 6", "Song 5", "Song 4"]
    assert titles(second) == ["Song 3", "Song 2", "Song 1"]
    assert titles(last) == ["Song 0"]
    assert beyond["items"] == []
    assert first["total"] == second["total"] == last["total"] == beyond["total"] == 7


async def test_default_limit_is_30(client, db):
    for i in range(32):
        await make_tab(db, await make_track(db, f"S{i}", "B"))
    body = (await client.get(PATH)).json()
    assert len(body["items"]) == 30
    assert body["total"] == 32


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"q": "x" * 101}])
async def test_bad_params(params, client):
    assert (await client.get(PATH, params=params)).status_code == 422


async def test_q_matches_title_or_artist_case_insensitive(client, db):
    await make_tab(db, await make_track(db, "Stairway to Heaven", "Led Zeppelin"), age_minutes=3)
    await make_tab(db, await make_track(db, "Black Dog", "Led Zeppelin"), age_minutes=2)
    await make_tab(db, await make_track(db, "Heaven", "Some Band"), age_minutes=1)
    await make_tab(db, await make_track(db, "100% Pure", "Percent"), age_minutes=0)
    failed = await make_track(db, "Heaven Failed", "Nobody")
    await make_tab(db, failed, status="failed")

    async def search(q):
        return (await client.get(PATH, params={"q": q})).json()

    heaven = await search("HEAVEN")
    assert titles(heaven) == ["Heaven", "Stairway to Heaven"]
    assert heaven["total"] == 2

    zep = await search("zeppelin")
    assert titles(zep) == ["Black Dog", "Stairway to Heaven"]

    # LIKE wildcards in q are literal, not patterns.
    assert titles(await search("100%")) == ["100% Pure"]
    assert (await search("%"))["total"] == 1
    assert (await search("_"))["total"] == 0

    blank = await search("   ")
    assert blank["total"] == 4

    nothing = await search("no such thing")
    assert nothing == {"items": [], "total": 0}


async def test_two_queries_regardless_of_page_size(client, db, statements):
    for i in range(12):
        await make_tab(db, await make_track(db, f"Song {i}", "Band"))
    statements.clear()

    body = (await client.get(PATH, params={"limit": 12})).json()

    assert len(body["items"]) == 12
    assert all(item["track"]["title"].startswith("Song") for item in body["items"])
    app_queries = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    assert len(app_queries) == 2, app_queries
    # The heavy JSON column is never selected.
    assert all("tab_data" not in q for q in app_queries)
