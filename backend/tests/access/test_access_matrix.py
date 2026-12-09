"""
The "Access rules" table from docs/accounts.md, endpoint by endpoint, for
guest / account without Spotify / account with Spotify linked.
"""

import pytest

from app.routes import tabs as tab_routes

from .helpers import (
    APP_TOKEN,
    ROLES,
    USER_ACCESS,
    bearer_tokens,
    login,
    make_chip,
    make_folder,
    make_tab,
    make_track,
    make_user,
)

pytestmark = pytest.mark.asyncio

ANY = (200, 200, 200)
ACCOUNT = (401, 200, 200)
ACCOUNT_204 = (401, 204, 204)
SPOTIFY = (401, 403, 200)

# name → (method, url template, kwargs, expected statuses for ROLES)
ENDPOINTS = {
    "catalog_tabs": ("GET", "/catalog/tabs", {}, ANY),
    "catalog_chiptunes": ("GET", "/catalog/chiptunes", {}, ANY),
    "tab_detail": ("GET", "/tabs/{tab_id}", {}, ANY),
    "tab_audio": ("GET", "/tabs/{tab_id}/audio", {}, ANY),
    "chiptune_detail": ("GET", "/chiptune/{chip_id}", {}, ANY),
    "tab_statuses": ("GET", "/tabs/statuses", {"params": {"ids": "{sid}"}}, ANY),
    "tab_generate": ("POST", "/tabs/generate", {"json": {"spotify_track_id": "brandnew"}}, ACCOUNT),
    "chiptune_generate": ("POST", "/chiptune/generate", {"json": {"spotify_track_id": "brandnew"}}, ACCOUNT),
    "tab_history": ("GET", "/tabs/history", {}, ACCOUNT),
    "chiptune_history": ("GET", "/chiptune/history", {}, ACCOUNT),
    "tab_by_track": ("GET", "/tabs/track/{sid}", {}, ACCOUNT),
    "folders_list": ("GET", "/folders", {}, ACCOUNT),
    "folders_create": ("POST", "/folders", {"json": {"name": "New one"}}, ACCOUNT),
    "folders_memberships": ("GET", "/folders/memberships", {"params": {"item_type": "tab"}}, ACCOUNT),
    "folders_rename": ("PATCH", "/folders/{fid}", {"json": {"name": "Renamed"}}, ACCOUNT),
    "folders_delete": ("DELETE", "/folders/{fid}", {}, ACCOUNT_204),
    "folders_detail": ("GET", "/folders/{fid}", {}, ACCOUNT),
    "folders_add_item": (
        "POST", "/folders/{fid}/items", {"json": {"spotify_track_id": "{sid}", "item_type": "tab"}}, ACCOUNT,
    ),
    "folders_remove_item": (
        "DELETE", "/folders/{fid}/items", {"params": {"spotify_track_id": "{sid}", "item_type": "tab"}},
        ACCOUNT_204,
    ),
    "spotify_search": ("GET", "/spotify/search", {"params": {"q": "song"}}, ACCOUNT),
    "spotify_track": ("GET", "/spotify/tracks/abc123", {}, ACCOUNT),
    "spotify_playlists": ("GET", "/spotify/playlists", {}, SPOTIFY),
    "spotify_playlist_tracks": ("GET", "/spotify/playlists/p1/tracks", {}, SPOTIFY),
}

CASES = [
    pytest.param(name, role, expected[i], id=f"{name}-{role}")
    for name, (_, _, _, expected) in ENDPOINTS.items()
    for i, role in enumerate(ROLES)
]


def _fill(value, ids):
    if isinstance(value, str):
        return value.format(**ids)
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    return value


@pytest.fixture
def audio_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(tab_routes, "AUDIO_DIR", tmp_path)
    return tmp_path


@pytest.mark.parametrize("name, role, expected", CASES)
async def test_access_rule(name, role, expected, client, db, pipeline, spotify, audio_dir):
    user = await make_user(db, role)
    # Folders belong to the caller; a guest gets someone else's (and must still get 401).
    owner = user or await make_user(db, "account")
    track = await make_track(db, "Known Song", "Known Band")
    tab = await make_tab(db, track)
    chip = await make_chip(db, track)
    folder = await make_folder(db, owner)
    (audio_dir / f"{tab.id}.wav").write_bytes(b"RIFF....WAVE")
    login(client, user)

    method, url, kwargs, _ = ENDPOINTS[name]
    ids = {"tab_id": tab.id, "chip_id": chip.id, "sid": track.spotify_id, "fid": folder.id}
    response = await client.request(method, _fill(url, ids), **_fill(kwargs, ids))

    assert response.status_code == expected, response.text
    if expected == 401:
        assert response.json() == {"detail": "auth_required"}
        assert pipeline == []
        assert len(spotify.calls) == 0, "guests must never cause a Spotify call"
    if expected == 403:
        assert response.json() == {"detail": "spotify_not_linked"}
        assert len(spotify.calls) == 0


@pytest.mark.parametrize("role, token", [("account", APP_TOKEN), ("spotify", USER_ACCESS)])
@pytest.mark.parametrize("path", ["/spotify/search?q=song", "/spotify/tracks/abc123"])
async def test_spotify_lookups_use_the_right_token(role, token, path, client, db, spotify):
    user = await make_user(db, role)
    login(client, user)

    response = await client.get(path)

    assert response.status_code == 200
    route = spotify.routes["search"] if "search" in path else spotify.routes["track"]
    assert bearer_tokens(route) == [f"Bearer {token}"]
    # Only accounts without Spotify need the client-credentials token.
    assert spotify.routes["token"].call_count == (1 if role == "account" else 0)


async def test_search_response_shape(client, db, spotify):
    login(client, await make_user(db, "account"))
    body = (await client.get("/spotify/search", params={"q": "x"})).json()
    assert body["items"][0] == {
        "spotify_id": "s1", "title": "Found", "artist": "Someone", "album": "Album",
        "duration_ms": 200000, "preview_url": None, "image_url": "https://img/x.jpg", "has_guitar": None,
    }
    assert body["total"] == 1


async def test_public_job_detail_includes_heavy_data(client, db):
    track = await make_track(db)
    tab = await make_tab(db, track)
    chip = await make_chip(db, track)
    login(client, None)

    tab_body = (await client.get(f"/tabs/{tab.id}")).json()
    chip_body = (await client.get(f"/chiptune/{chip.id}")).json()

    assert tab_body["tab_data"] == {"heavy": True}
    assert chip_body["chiptune_data"] == {"heavy": True}


async def test_guest_statuses(client, db):
    track = await make_track(db, spotify_id="known")
    tab = await make_tab(db, track)
    login(client, None)

    body = (await client.get("/tabs/statuses", params={"ids": "known,unknown,known"})).json()

    assert body == {"known": {"status": "done", "job_id": tab.id}}


async def test_missing_job_is_404_for_guests(client):
    login(client, None)
    assert (await client.get("/tabs/nope")).status_code == 404
    assert (await client.get("/tabs/nope/audio")).status_code == 404
    assert (await client.get("/chiptune/nope")).status_code == 404


async def test_playlist_routes_declare_require_spotify_user():
    """Playlists must be gated by the dependency itself, not only by SpotifyClient's own check."""
    from app.auth import deps
    from app.main import app

    playlist_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/spotify/playlists")]
    assert len(playlist_routes) == 2
    for route in playlist_routes:
        assert deps.require_spotify_user in [d.call for d in route.dependant.dependencies], route.path
