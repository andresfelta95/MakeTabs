from datetime import datetime, timezone

from pydantic import BaseModel, field_validator


class MeOut(BaseModel):
    """The signed-in user as the frontend sees it (docs/accounts.md)."""

    id: str
    display_name: str | None
    email: str | None
    email_verified: bool
    providers: list[str]  # subset of ["email", "google", "apple", "spotify"]
    has_spotify: bool
    spotify_id: str | None
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        # users.created_at is `timestamp without time zone` in production (the
        # tz migration never reached it) and holds UTC. Without an offset the
        # browser reads it as local time and shows the wrong day.
        return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v


# Old name, kept importable.
UserOut = MeOut


class SessionOut(BaseModel):
    id: str
    created_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    current: bool


class ProvidersOut(BaseModel):
    email: bool
    google: bool
    apple: bool
    spotify: bool
