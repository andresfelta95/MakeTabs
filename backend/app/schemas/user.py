from datetime import datetime

from pydantic import BaseModel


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
