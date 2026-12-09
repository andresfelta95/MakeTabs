"""Guests can read the catalog but can never start a pipeline job or write a row."""

import pytest

from app.routes import tabs as tab_routes

from .helpers import login, make_chip, make_folder, make_tab, make_track, make_user, row_counts

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("path", ["/tabs/generate", "/chiptune/generate"])
@pytest.mark.parametrize("track_state", ["unknown", "known_failed", "known_done"])
@pytest.mark.parametrize("force", [False, True])
async def test_guest_cannot_generate(path, track_state, force, client, db, pipeline, spotify):
    spotify_id = "never-seen"
    if track_state != "unknown":
        track = await make_track(db, spotify_id="seen")
        status = "failed" if track_state == "known_failed" else "done"
        await make_tab(db, track, status=status)
        await make_chip(db, track, status=status)
        spotify_id = "seen"
    before = await row_counts(db)
    login(client, None)

    response = await client.post(path, json={"spotify_track_id": spotify_id, "force": force})

    assert response.status_code == 401
    assert response.json() == {"detail": "auth_required"}
    assert pipeline == []
    assert len(spotify.calls) == 0
    assert await row_counts(db) == before


async def test_guest_folder_writes_change_nothing(client, db, spotify):
    owner = await make_user(db, "account")
    track = await make_track(db, spotify_id="seen")
    await make_tab(db, track)
    folder = await make_folder(db, owner)
    before = await row_counts(db)
    login(client, None)

    attempts = [
        client.post("/folders", json={"name": "Mine"}),
        client.patch(f"/folders/{folder.id}", json={"name": "Hijacked"}),
        client.delete(f"/folders/{folder.id}"),
        client.post(f"/folders/{folder.id}/items", json={"spotify_track_id": "seen", "item_type": "tab"}),
        client.delete(f"/folders/{folder.id}/items", params={"spotify_track_id": "seen", "item_type": "tab"}),
    ]
    for attempt in attempts:
        assert (await attempt).status_code == 401

    assert await row_counts(db) == before
    assert len(spotify.calls) == 0


async def test_guest_browsing_writes_nothing(client, db, pipeline, spotify, tmp_path, monkeypatch):
    monkeypatch.setattr(tab_routes, "AUDIO_DIR", tmp_path)
    track = await make_track(db, spotify_id="seen")
    tab = await make_tab(db, track)
    chip = await make_chip(db, track)
    (tmp_path / f"{tab.id}.wav").write_bytes(b"RIFF")
    before = await row_counts(db)
    login(client, None)

    for path in [
        "/catalog/tabs", "/catalog/chiptunes", f"/tabs/{tab.id}", f"/tabs/{tab.id}/audio",
        f"/chiptune/{chip.id}", "/tabs/statuses?ids=seen",
    ]:
        assert (await client.get(path)).status_code == 200, path

    assert await row_counts(db) == before
    assert pipeline == []
    assert len(spotify.calls) == 0


async def test_account_generate_schedules_exactly_one_job(client, db, pipeline, spotify):
    """Control for the guest tests: the same request from an account does start a job."""
    user = await make_user(db, "account")
    login(client, user)

    tab = await client.post("/tabs/generate", json={"spotify_track_id": "fresh"})
    chip = await client.post("/chiptune/generate", json={"spotify_track_id": "fresh"})

    assert tab.status_code == 200 and chip.status_code == 200
    assert pipeline == [("tab", tab.json()["job_id"]), ("chiptune", chip.json()["job_id"])]
    # The track was looked up once (tabs), then reused from the cache (chiptune).
    assert spotify.routes["track"].call_count == 1
