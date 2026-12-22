"""The 16-bit feature moved to its own app. Its saved folder items stay in the
database but are never listed or counted, and its endpoints are gone."""

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.models.folder import Folder, FolderItem

from .helpers import login, make_folder, make_tab, make_track, make_user, track_id

pytestmark = pytest.mark.asyncio


async def item_types(db) -> list[str]:
    return sorted((await db.execute(select(FolderItem.item_type))).scalars().all())


@pytest_asyncio.fixture
async def mixed(client, db):
    """A folder with one song saved as a tab, and two hidden items (one of them the same song)."""
    user = await make_user(db, "account")
    folder = await make_folder(db, user)
    both = await make_track(db, "Both", spotify_id=track_id("both"))
    hidden = await make_track(db, "Hidden", spotify_id=track_id("hidden"))
    tab = await make_tab(db, both)
    db.add_all([
        FolderItem(folder_id=folder.id, track_id=both.id, item_type="tab"),
        FolderItem(folder_id=folder.id, track_id=both.id, item_type="chiptune"),
        FolderItem(folder_id=folder.id, track_id=hidden.id, item_type="chiptune"),
    ])
    await db.commit()
    login(client, user)
    return folder, tab


async def test_counts_and_listings_leave_hidden_items_out(mixed, client):
    folder, tab = mixed

    [listed] = (await client.get("/folders")).json()
    detail = (await client.get(f"/folders/{folder.id}")).json()

    assert set(listed) == {"id", "name", "created_at", "tab_count"}
    assert listed["tab_count"] == 1
    assert [(i["track"]["title"], i["item_type"], i["job_id"], i["job_status"]) for i in detail["items"]] == [
        ("Both", "tab", tab.id, "done")
    ]
    assert (await client.get(f"/folders/{folder.id}", params={"item_type": "tab"})).json() == detail
    assert (await client.get("/folders/memberships")).json() == {track_id("both"): [folder.id]}


async def test_saving_and_removing_a_tab_leaves_hidden_items_alone(mixed, client, db):
    folder, _ = mixed
    url = f"/folders/{folder.id}/items"

    added = await client.post(url, json={"spotify_track_id": track_id("hidden")})
    assert added.status_code == 200 and added.json()["item_type"] == "tab"
    assert await item_types(db) == ["chiptune", "chiptune", "tab", "tab"]

    for spotify_id in (track_id("hidden"), track_id("both")):
        assert (await client.delete(url, params={"spotify_track_id": spotify_id})).status_code == 204
    assert await item_types(db) == ["chiptune", "chiptune"]


async def test_a_folder_with_hidden_items_can_be_deleted(mixed, client, db):
    folder, _ = mixed

    assert (await client.delete(f"/folders/{folder.id}")).status_code == 204

    assert (await db.execute(select(func.count()).select_from(Folder))).scalar_one() == 0
    assert await item_types(db) == []


@pytest.mark.parametrize("item_type", ["chiptune", "other"])
async def test_any_other_item_type_is_rejected(item_type, mixed, client, db):
    folder, _ = mixed
    url, song = f"/folders/{folder.id}/items", {"spotify_track_id": track_id("both"), "item_type": item_type}

    responses = [
        await client.get("/folders/memberships", params={"item_type": item_type}),
        await client.get(f"/folders/{folder.id}", params={"item_type": item_type}),
        await client.post(url, json=song),
        await client.delete(url, params=song),
    ]

    assert [r.status_code for r in responses] == [422] * 4
    assert await item_types(db) == ["chiptune", "chiptune", "tab"]


@pytest.mark.parametrize("role", ["guest", "account"])
@pytest.mark.parametrize("method, path", [
    ("POST", "/chiptune/generate"),
    ("GET", "/chiptune/history"),
    ("GET", "/chiptune/some-id"),
    ("GET", "/catalog/chiptunes"),
])
async def test_removed_endpoints_are_404(method, path, role, client, db):
    login(client, await make_user(db, role))
    body = {"json": {"spotify_track_id": track_id("x")}} if method == "POST" else {}
    assert (await client.request(method, path, **body)).status_code == 404
