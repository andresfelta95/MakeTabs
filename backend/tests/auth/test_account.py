import uuid

import pytest
from sqlalchemy import func, select

from _support import FakeIdP, email_sign_in, google_flow, spotify_flow
from app.models import (
    AuthEvent,
    AuthIdentity,
    AuthSession,
    ChiptuneGeneration,
    EmailLoginToken,
    Folder,
    FolderItem,
    TabGeneration,
    Track,
    User,
    UserChiptuneRequest,
    UserTabRequest,
)
from conftest import make_client

pytestmark = pytest.mark.asyncio(loop_scope="session")

COOKIE = "__Host-mt_session"


async def count(db, model) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def seed_history(db, user_id: str, track: Track) -> None:
    tab = TabGeneration(track_id=track.id, status="done")
    chip = ChiptuneGeneration(track_id=track.id, status="done")
    db.add_all([tab, chip])
    await db.flush()
    folder = Folder(user_id=user_id, name="Faves")
    db.add(folder)
    await db.flush()
    db.add_all([
        FolderItem(folder_id=folder.id, track_id=track.id, item_type="tab"),
        UserTabRequest(user_id=user_id, track_id=track.id, tab_generation_id=tab.id),
        UserChiptuneRequest(user_id=user_id, track_id=track.id, chiptune_generation_id=chip.id),
    ])
    await db.commit()


async def test_delete_account_removes_personal_data_keeps_catalog(client, mock_http, outbox, db):
    idp = FakeIdP()
    me = await email_sign_in(client, outbox, "gone@example.com")
    await google_flow(client, mock_http, idp, start="/auth/link/google", email="gone@example.com")
    await spotify_flow(client, mock_http, start="/auth/link/spotify")
    token = client.cookies.get(COOKIE)

    track = Track(spotify_id=f"trk-{uuid.uuid4()}", title="Song", artist="Band")
    db.add(track)
    await db.flush()
    await seed_history(db, me["id"], track)

    # Someone else's data must survive.
    async with make_client() as other:
        other_me = await email_sign_in(other, outbox, "stays@example.com")
    await seed_history(db, other_me["id"], track)

    r = await client.delete("/auth/account")
    assert r.status_code == 204
    assert "max-age=0" in r.headers["set-cookie"].lower()

    async with make_client() as replay:
        replay.cookies.set(COOKIE, token)
        assert (await replay.get("/auth/me")).status_code == 401

    db.expire_all()
    assert (await db.execute(select(User.id))).scalars().all() == [other_me["id"]]
    assert await count(db, AuthIdentity) == 0
    assert (await db.execute(select(AuthSession.user_id).distinct())).scalars().all() == [other_me["id"]]
    assert (await db.execute(select(Folder.user_id))).scalars().all() == [other_me["id"]]
    assert await count(db, FolderItem) == 1
    assert (await db.execute(select(UserTabRequest.user_id))).scalars().all() == [other_me["id"]]
    assert (await db.execute(select(UserChiptuneRequest.user_id))).scalars().all() == [other_me["id"]]
    assert (await db.execute(
        select(func.count()).select_from(EmailLoginToken).where(EmailLoginToken.email_normalized == "gone@example.com")
    )).scalar_one() == 0
    # Shared catalog stays.
    assert await count(db, Track) == 1
    assert await count(db, TabGeneration) == 2
    assert await count(db, ChiptuneGeneration) == 2
    # Audit trail survives without the user link.
    assert (await db.execute(select(func.count()).select_from(AuthEvent).where(AuthEvent.user_id == me["id"]))).scalar_one() == 0
    assert "account_deleted" in (await db.execute(select(AuthEvent.event))).scalars().all()


async def test_delete_account_requires_sign_in(client):
    r = await client.delete("/auth/account")
    assert r.status_code == 401 and r.json() == {"detail": "auth_required"}


async def test_delete_account_needs_matching_origin(outbox):
    async with make_client() as c:
        await email_sign_in(c, outbox, "csrf@example.com")
        r = await c.delete("/auth/account", headers={"Origin": "https://evil.example"})
        assert r.status_code == 403
        assert (await c.get("/auth/me")).status_code == 200
