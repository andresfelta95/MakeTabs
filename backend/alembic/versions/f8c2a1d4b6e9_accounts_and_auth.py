"""accounts and auth: identities, server-side sessions, oauth states, email login, audit log

- users: Spotify columns become nullable; add email_normalized (unique),
  email_verified_at, last_login_at.
- new tables: auth_identities, sessions, oauth_states, email_login_tokens, auth_events.
- data: backfill an auth_identities row for every existing Spotify user, and
  re-encrypt legacy Fernet tokens as AES-256-GCM "v2:" values.

Needs ENCRYPTION_KEY_V2 (and ENCRYPTION_KEY to read legacy rows) in the
environment, exactly like the app itself.

Revision ID: f8c2a1d4b6e9
Revises: e7a1b2c3d4f5
Create Date: 2026-12-08
"""
import logging
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f8c2a1d4b6e9"
down_revision: Union[str, None] = "e7a1b2c3d4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger("alembic.runtime.migration")

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("spotify_id", existing_type=sa.String(), nullable=True)
        batch.alter_column("access_token_enc", existing_type=sa.String(), nullable=True)
        batch.alter_column("refresh_token_enc", existing_type=sa.String(), nullable=True)
        batch.alter_column("token_expires_at", existing_type=sa.DateTime(), nullable=True)
        batch.add_column(sa.Column("email_normalized", sa.String(), nullable=True))
        batch.add_column(sa.Column("email_verified_at", TS, nullable=True))
        batch.add_column(sa.Column("last_login_at", TS, nullable=True))
    op.create_index(op.f("ix_users_email_normalized"), "users", ["email_normalized"], unique=True)

    op.create_table(
        "auth_identities",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("email_is_private", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", TS, server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "subject", name="uq_auth_identities_provider_subject"),
        sa.UniqueConstraint("user_id", "provider", name="uq_auth_identities_user_provider"),
    )
    op.create_index(op.f("ix_auth_identities_user_id"), "auth_identities", ["user_id"], unique=False)

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("user_agent", sa.String(), nullable=True),
        sa.Column("ip", sa.String(), nullable=True),
        sa.Column("revoked_at", TS, nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], unique=False)

    op.create_table(
        "oauth_states",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("state_hash", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("code_verifier_enc", sa.String(), nullable=True),
        sa.Column("nonce", sa.String(), nullable=True),
        sa.Column("next_path", sa.String(), nullable=False),
        sa.Column("link_user_id", sa.String(), nullable=True),
        sa.Column("browser_hash", sa.String(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS, nullable=True),
        sa.ForeignKeyConstraint(["link_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("state_hash"),
    )

    op.create_table(
        "email_login_tokens",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("email_normalized", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("code_hash", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("consumed_at", TS, nullable=True),
        sa.Column("ip", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        op.f("ix_email_login_tokens_email_normalized"), "email_login_tokens", ["email_normalized"], unique=False
    )

    op.create_table(
        "auth_events",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=True),
        sa.Column("ip", sa.String(), nullable=True),
        sa.Column("user_agent", sa.String(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_auth_events_event_ip_created", "auth_events", ["event", "ip", "created_at"], unique=False)
    op.create_index("ix_auth_events_user_created", "auth_events", ["user_id", "created_at"], unique=False)

    _backfill_spotify_identities()
    _reencrypt_legacy_tokens()


def _backfill_spotify_identities() -> None:
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT u.id, u.spotify_id, u.email FROM users u "
            "WHERE u.spotify_id IS NOT NULL AND NOT EXISTS ("
            "  SELECT 1 FROM auth_identities i WHERE i.provider = 'spotify' AND i.subject = u.spotify_id)"
        )
    ).fetchall()
    for user_id, spotify_id, email in rows:
        bind.execute(
            sa.text(
                "INSERT INTO auth_identities (id, user_id, provider, subject, email) "
                "VALUES (:id, :user_id, 'spotify', :subject, :email)"
            ),
            {"id": str(uuid.uuid4()), "user_id": user_id, "subject": spotify_id, "email": email},
        )
    if rows:
        log.info("backfilled %d spotify identities", len(rows))


def _reencrypt_legacy_tokens() -> None:
    """Fernet -> AES-256-GCM v2. Idempotent: rows already in v2 are skipped."""
    from app.services.crypto import DecryptionError, is_current, reencrypt

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, access_token_enc, refresh_token_enc FROM users "
            "WHERE (access_token_enc IS NOT NULL AND access_token_enc NOT LIKE 'v2:%') "
            "   OR (refresh_token_enc IS NOT NULL AND refresh_token_enc NOT LIKE 'v2:%')"
        )
    ).fetchall()
    done = failed = 0
    for user_id, access_enc, refresh_enc in rows:
        try:
            new_access = reencrypt(access_enc)
            new_refresh = reencrypt(refresh_enc)
        except DecryptionError:
            # Leave the row as is; the app still reads it if ENCRYPTION_KEY
            # becomes available, otherwise the user re-links Spotify.
            failed += 1
            continue
        if new_access == access_enc and new_refresh == refresh_enc:
            continue
        bind.execute(
            sa.text("UPDATE users SET access_token_enc = :a, refresh_token_enc = :r WHERE id = :id"),
            {"a": new_access, "r": new_refresh, "id": user_id},
        )
        assert is_current(new_access) and is_current(new_refresh)
        done += 1
    if rows:
        log.info("re-encrypted %d users' tokens to v2 (%d could not be decrypted)", done, failed)


def downgrade() -> None:
    bind = op.get_bind()
    orphans = bind.execute(sa.text("SELECT count(*) FROM users WHERE spotify_id IS NULL")).scalar()
    if orphans:
        raise RuntimeError(
            f"{orphans} users have no Spotify account; the pre-accounts schema cannot hold them. "
            "Delete them first if you really want to downgrade."
        )

    # v2 -> Fernet so the old code can read tokens again.
    from cryptography.fernet import Fernet

    from app.config import settings
    from app.services.crypto import decrypt

    if settings.encryption_key:
        fernet = Fernet(settings.encryption_key.encode())
        rows = bind.execute(
            sa.text(
                "SELECT id, access_token_enc, refresh_token_enc FROM users "
                "WHERE access_token_enc LIKE 'v2:%' OR refresh_token_enc LIKE 'v2:%'"
            )
        ).fetchall()
        for user_id, access_enc, refresh_enc in rows:
            def back(v):
                return fernet.encrypt(decrypt(v).encode()).decode() if v and v.startswith("v2:") else v

            bind.execute(
                sa.text("UPDATE users SET access_token_enc = :a, refresh_token_enc = :r WHERE id = :id"),
                {"a": back(access_enc), "r": back(refresh_enc), "id": user_id},
            )

    op.drop_index("ix_auth_events_user_created", table_name="auth_events")
    op.drop_index("ix_auth_events_event_ip_created", table_name="auth_events")
    op.drop_table("auth_events")
    op.drop_index(op.f("ix_email_login_tokens_email_normalized"), table_name="email_login_tokens")
    op.drop_table("email_login_tokens")
    op.drop_table("oauth_states")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_index(op.f("ix_auth_identities_user_id"), table_name="auth_identities")
    op.drop_table("auth_identities")
    op.drop_index(op.f("ix_users_email_normalized"), table_name="users")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("last_login_at")
        batch.drop_column("email_verified_at")
        batch.drop_column("email_normalized")
        batch.alter_column("token_expires_at", existing_type=sa.DateTime(), nullable=False)
        batch.alter_column("refresh_token_enc", existing_type=sa.String(), nullable=False)
        batch.alter_column("access_token_enc", existing_type=sa.String(), nullable=False)
        batch.alter_column("spotify_id", existing_type=sa.String(), nullable=False)
