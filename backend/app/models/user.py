import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # Set only while Spotify is linked (kept in sync with the spotify auth_identities row).
    spotify_id: Mapped[str | None] = mapped_column(String, unique=True, index=True, nullable=True)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    # Contact / display email. May come from an unverified source (Spotify);
    # never used for account matching.
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    # Lowercased + trimmed, set only from a *verified* source (completed email
    # login, or email_verified from Google/Apple). The only key accounts link on.
    email_normalized: Mapped[str | None] = mapped_column(String, unique=True, index=True, nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Spotify tokens, stored encrypted (AES-256-GCM "v2:") — never expose raw values.
    access_token_enc: Mapped[str | None] = mapped_column(String, nullable=True)
    refresh_token_enc: Mapped[str | None] = mapped_column(String, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
