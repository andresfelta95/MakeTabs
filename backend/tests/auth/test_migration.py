"""The migrations on databases that hold data: a legacy Spotify user, and rows of the 16-bit feature."""

import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.services.crypto import decrypt
from conftest import BACKEND_DIR, LEGACY_FERNET_KEY, MIGRATION_DB, db_url, recreate_databases, run_alembic

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _exec(sql: str, **params):
    engine = create_async_engine(db_url(MIGRATION_DB), poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            result = await conn.execute(text(sql), params)
            return result.fetchall() if result.returns_rows else None
    finally:
        await engine.dispose()


async def test_upgrade_from_folder_tables_with_legacy_user():
    await recreate_databases(MIGRATION_DB)
    run_alembic("upgrade", "e7a1b2c3d4f5", database=MIGRATION_DB)

    fernet = Fernet(LEGACY_FERNET_KEY.encode())
    user_id = str(uuid.uuid4())
    await _exec(
        "INSERT INTO users (id, spotify_id, display_name, email, access_token_enc, refresh_token_enc, token_expires_at)"
        " VALUES (:id, 'legacy-spotify', 'Legacy', 'legacy@example.com', :a, :r, :t)",
        id=user_id,
        a=fernet.encrypt(b"legacy-access").decode(),
        r=fernet.encrypt(b"legacy-refresh").decode(),
        t=datetime.utcnow() + timedelta(hours=1),
    )
    await _exec("INSERT INTO folders (id, user_id, name) VALUES (:id, :u, 'Mine')", id=str(uuid.uuid4()), u=user_id)

    run_alembic("upgrade", "head", database=MIGRATION_DB)

    [(access, refresh, email_n)] = await _exec(
        "SELECT access_token_enc, refresh_token_enc, email_normalized FROM users WHERE id = :id", id=user_id
    )
    assert access.startswith("v2:") and refresh.startswith("v2:")
    assert decrypt(access) == "legacy-access"
    assert decrypt(refresh) == "legacy-refresh"
    assert email_n is None  # a Spotify email is never treated as verified

    identities = await _exec("SELECT user_id, provider, subject FROM auth_identities")
    assert identities == [(user_id, "spotify", "legacy-spotify")]

    # Spotify columns are nullable now: an email-only user fits.
    await _exec("INSERT INTO users (id, email_normalized) VALUES (:id, 'new@example.com')", id=str(uuid.uuid4()))
    [(rev,)] = await _exec("SELECT version_num FROM alembic_version")
    assert rev == "a9d4c7e1b305"

    # Re-running is a no-op (idempotent data step).
    run_alembic("upgrade", "head", database=MIGRATION_DB)
    [(access2,)] = await _exec("SELECT access_token_enc FROM users WHERE id = :id", id=user_id)
    assert access2 == access


async def test_downgrade_restores_fernet_tokens_then_upgrades_again():
    await recreate_databases(MIGRATION_DB)
    run_alembic("upgrade", "e7a1b2c3d4f5", database=MIGRATION_DB)
    fernet = Fernet(LEGACY_FERNET_KEY.encode())
    user_id = str(uuid.uuid4())
    await _exec(
        "INSERT INTO users (id, spotify_id, access_token_enc, refresh_token_enc, token_expires_at)"
        " VALUES (:id, 'sp', :a, :r, :t)",
        id=user_id,
        a=fernet.encrypt(b"acc").decode(),
        r=fernet.encrypt(b"ref").decode(),
        t=datetime.utcnow(),
    )
    run_alembic("upgrade", "head", database=MIGRATION_DB)
    run_alembic("downgrade", "e7a1b2c3d4f5", database=MIGRATION_DB)
    [(access, refresh)] = await _exec(
        "SELECT access_token_enc, refresh_token_enc FROM users WHERE id = :id", id=user_id
    )
    assert fernet.decrypt(access.encode()) == b"acc"
    assert fernet.decrypt(refresh.encode()) == b"ref"
    run_alembic("upgrade", "head", database=MIGRATION_DB)


HIDDEN_TABLES = ("users", "tracks", "chiptune_generations", "user_chiptune_requests", "folders", "folder_items")


async def _seed_16_bit_rows() -> None:
    await _exec("INSERT INTO tracks (id, spotify_id, title, artist) VALUES ('t1', 'sp1', 'Song', 'Band')")
    await _exec(
        "INSERT INTO chiptune_generations (id, track_id, status, algorithm_version, chiptune_data)"
        " VALUES ('c1', 't1', 'done', '3.5.0', CAST(:data AS json))",
        data='{"bpm": 120}',
    )
    for user in ("u0", "u1"):
        await _exec("INSERT INTO users (id) VALUES (:u)", u=user)
        await _exec(
            "INSERT INTO user_chiptune_requests (id, user_id, track_id, chiptune_generation_id)"
            " VALUES (:u, :u, 't1', 'c1')", u=user,
        )
        await _exec("INSERT INTO folders (id, user_id, name) VALUES (:u, :u, 'Mine')", u=user)
        await _exec(
            "INSERT INTO folder_items (id, folder_id, track_id, item_type) VALUES (:u, :u, 't1', 'chiptune')", u=user
        )


async def _hidden_rows() -> dict[str, list]:
    """Every row of the tables involved, so nothing can change unnoticed."""
    return {t: await _exec(f"SELECT to_jsonb(r) FROM {t} r ORDER BY r.id") for t in HIDDEN_TABLES}


async def _user_fks() -> list[tuple[str, str]]:
    """(name, on-delete action) of the foreign keys on user_chiptune_requests.user_id: c = cascade, a = none."""
    rows = await _exec(
        "SELECT c.conname, c.confdeltype::text FROM pg_constraint c"
        " JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)"
        " WHERE c.contype = 'f' AND c.conrelid = 'user_chiptune_requests'::regclass AND a.attname = 'user_id'"
    )
    return [tuple(r) for r in rows]


@pytest.mark.parametrize("name", ["user_chiptune_requests_user_id_fkey", "some_older_name"])
async def test_16_bit_rows_survive_the_cascade_migration_both_ways(name):
    await recreate_databases(MIGRATION_DB)
    run_alembic("upgrade", "f8c2a1d4b6e9", database=MIGRATION_DB)
    [(current, _)] = await _user_fks()
    if current != name:
        await _exec(f"ALTER TABLE user_chiptune_requests RENAME CONSTRAINT {current} TO {name}")
    await _seed_16_bit_rows()
    before = await _hidden_rows()

    run_alembic("upgrade", "head", database=MIGRATION_DB)
    assert await _user_fks() == [(name, "c")]
    assert await _hidden_rows() == before

    run_alembic("downgrade", "f8c2a1d4b6e9", database=MIGRATION_DB)
    assert await _user_fks() == [(name, "a")]
    assert await _hidden_rows() == before


async def test_autogenerate_leaves_the_16_bit_tables_alone():
    await recreate_databases(MIGRATION_DB)
    run_alembic("upgrade", "head", database=MIGRATION_DB)
    # Not run_alembic: "check" exits non-zero for the known timestamp type differences.
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "check"], cwd=BACKEND_DIR, capture_output=True, text=True,
        env=dict(os.environ, DATABASE_URL=db_url(MIGRATION_DB)),
    )
    output = proc.stdout + proc.stderr
    assert "upgrade operations detected" in output
    assert "chiptune" not in output
