"""Data factories, constants and small helpers for the access tests."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import Base
from app.models.chiptune import ChiptuneGeneration, UserChiptuneRequest
from app.models.folder import Folder
from app.models.tab import TabGeneration, UserTabRequest
from app.models.track import Track
from app.models.user import User
from app.routes import chiptune as chiptune_routes
from app.routes import tabs as tab_routes
from app.services.token_service import encrypt

APP_TOKEN = "app-token-1"
USER_ACCESS = "user-access-1"
USER_REFRESHED = "user-access-2"

ROLES = ("guest", "account", "spotify")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def login(client, user: User | None) -> None:
    client.auth_state.user_id = user.id if user else None


def spotify_track_json(spotify_id: str, title: str = "Song", artist: str = "Band") -> dict:
    return {
        "id": spotify_id,
        "name": title,
        "artists": [{"name": artist}],
        "album": {"name": "Album", "images": [{"url": "https://img/x.jpg"}]},
        "duration_ms": 200000,
        "preview_url": None,
    }


def bearer_tokens(route) -> list[str]:
    return [c.request.headers.get("Authorization", "") for c in route.calls]


# ── Data factories ──────────────────────────────────────────────────────────


def _nullable(column: str) -> bool:
    return User.__table__.c[column].nullable


async def make_user(db: AsyncSession, role: str) -> User | None:
    """`guest` → None; `account` → no Spotify link; `spotify` → linked, valid token."""
    if role == "guest":
        return None
    uid = str(uuid.uuid4())
    if role == "spotify":
        user = User(
            id=uid,
            spotify_id=f"sp-{uid[:8]}",
            display_name="Linked",
            access_token_enc=encrypt(USER_ACCESS),
            refresh_token_enc=encrypt("user-refresh"),
            token_expires_at=_now() + timedelta(hours=1),
        )
    else:
        # Works with today's NOT NULL columns and with the nullable ones the
        # auth workstream introduces.
        user = User(
            id=uid,
            spotify_id=None if _nullable("spotify_id") else f"nolink-{uid[:8]}",
            display_name="Email user",
            access_token_enc=None if _nullable("access_token_enc") else "",
            refresh_token_enc=None if _nullable("refresh_token_enc") else "",
            token_expires_at=None if _nullable("token_expires_at") else _now(),
        )
    db.add(user)
    await db.commit()
    return user


async def make_track(db, title="Song", artist="Band", spotify_id=None) -> Track:
    track = Track(spotify_id=spotify_id or f"t-{uuid.uuid4().hex[:10]}", title=title, artist=artist,
                  album="Album", duration_ms=180000)
    db.add(track)
    await db.commit()
    return track


async def make_tab(db, track, status="done", age_minutes=0, algorithm=None, tab_data=None, source="ml") -> TabGeneration:
    created = _now() - timedelta(minutes=age_minutes)
    gen = TabGeneration(
        track_id=track.id, status=status, created_at=created,
        completed_at=created + timedelta(seconds=30) if status == "done" else None,
        algorithm_version=algorithm or tab_routes.CURRENT_ALGORITHM,
        tab_data=tab_data if tab_data is not None else ({"heavy": True} if status == "done" else None),
        source=source,
    )
    db.add(gen)
    await db.commit()
    return gen


async def make_chip(db, track, status="done", age_minutes=0, algorithm=None) -> ChiptuneGeneration:
    created = _now() - timedelta(minutes=age_minutes)
    gen = ChiptuneGeneration(
        track_id=track.id, status=status, created_at=created,
        completed_at=created + timedelta(seconds=30) if status == "done" else None,
        algorithm_version=algorithm or chiptune_routes.CURRENT_ALGORITHM,
        chiptune_data={"heavy": True} if status == "done" else None,
    )
    db.add(gen)
    await db.commit()
    return gen


async def make_tab_request(db, user, gen, age_minutes=0) -> UserTabRequest:
    row = UserTabRequest(user_id=user.id, track_id=gen.track_id, tab_generation_id=gen.id,
                         requested_at=_now() - timedelta(minutes=age_minutes))
    db.add(row)
    await db.commit()
    return row


async def make_chip_request(db, user, gen, age_minutes=0) -> UserChiptuneRequest:
    row = UserChiptuneRequest(user_id=user.id, track_id=gen.track_id, chiptune_generation_id=gen.id,
                              requested_at=_now() - timedelta(minutes=age_minutes))
    db.add(row)
    await db.commit()
    return row


async def make_folder(db, user, name="Faves") -> Folder:
    folder = Folder(user_id=user.id, name=name)
    db.add(folder)
    await db.commit()
    return folder


async def row_counts(db: AsyncSession) -> dict[str, int]:
    counts = {}
    for table in Base.metadata.sorted_tables:
        counts[table.name] = (await db.execute(text(f"SELECT count(*) FROM {table.name}"))).scalar_one()
    return counts
