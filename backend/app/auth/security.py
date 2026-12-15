"""Small security helpers shared by the auth layer: hashing, client IP, events, rate limits."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.auth import AuthEvent

logger = logging.getLogger("app.auth")

# Rate limits (docs/accounts.md). window = 1 hour.
RATE_WINDOW = timedelta(hours=1)
EMAIL_START_PER_EMAIL = 5
EMAIL_START_PER_IP = 20
VERIFY_PER_IP = 30
OAUTH_START_PER_IP = 30


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; treat them as UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _load_pepper() -> bytes:
    raw = settings.auth_pepper
    if raw:
        try:
            s = raw.strip()
            key = base64.urlsafe_b64decode((s + "=" * (-len(s) % 4)).replace("+", "-").replace("/", "_"))
        except (binascii.Error, ValueError) as e:
            raise RuntimeError("AUTH_PEPPER is not valid base64") from e
        if len(key) < 32:
            raise RuntimeError("AUTH_PEPPER must decode to at least 32 bytes")
        return key
    if settings.is_dev:
        logger.warning("AUTH_PEPPER not set: using an ephemeral development pepper")
        return os.urandom(32)
    raise RuntimeError("AUTH_PEPPER is required outside development")


_PEPPER = _load_pepper()


def peppered_hash(purpose: str, value: str) -> str:
    """HMAC-SHA-256 keyed with AUTH_PEPPER, domain-separated by `purpose`."""
    return hmac.new(_PEPPER, f"{purpose}\x00{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def constant_time_equals(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def client_ip(request: Request) -> str | None:
    # The backend is only reachable through cloudflared -> nginx, so the
    # Cloudflare header is trustworthy here.
    cf = request.headers.get("cf-connecting-ip")
    if cf:
        return cf.strip()[:64]
    return request.client.host if request.client else None


def user_agent(request: Request) -> str | None:
    ua = request.headers.get("user-agent")
    return ua[:512] if ua else None


def safe_next(next_path: str | None) -> str:
    """Only same-site absolute paths; anything else becomes "/"."""
    if not next_path or not isinstance(next_path, str):
        return "/"
    if (
        not next_path.startswith("/")
        or next_path.startswith("//")
        or "\\" in next_path
        or any(ord(c) < 0x20 for c in next_path)
        or len(next_path) > 512
    ):
        return "/"
    return next_path


def record_event(
    db: AsyncSession,
    event: str,
    request: Request | None,
    *,
    user_id: str | None = None,
    provider: str | None = None,
) -> None:
    """Add an audit row (caller commits) and log it. Never pass secrets here."""
    ip = client_ip(request) if request is not None else None
    db.add(
        AuthEvent(
            user_id=user_id,
            event=event,
            provider=provider,
            ip=ip,
            user_agent=user_agent(request) if request is not None else None,
            created_at=utcnow(),
        )
    )
    logger.info("auth_event event=%s provider=%s user=%s ip=%s", event, provider or "-", user_id or "-", ip or "-")


async def count_events(db: AsyncSession, events: list[str], *, ip: str | None) -> int:
    if ip is None:
        return 0
    since = utcnow() - RATE_WINDOW
    result = await db.execute(
        select(func.count())
        .select_from(AuthEvent)
        .where(AuthEvent.event.in_(events), AuthEvent.ip == ip, AuthEvent.created_at > since)
    )
    return int(result.scalar_one())


def rate_limited() -> HTTPException:
    return HTTPException(status_code=429, detail="rate_limited")
