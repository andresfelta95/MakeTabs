"""`alembic upgrade head` from e7a1b2c3d4f5 on a database holding a legacy Spotify user."""

import uuid
from datetime import datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.services.crypto import decrypt
from conftest import LEGACY_FERNET_KEY, MIGRATION_DB, db_url, recreate_databases, run_alembic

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
    assert rev == "f8c2a1d4b6e9"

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
