"""ALLOWED_EMAILS on a preview deployment: accounts not on the list are treated as guests."""

import pytest

from _support import email_sign_in
from app.config import settings

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize("allowed, status", [("", 200), ("Ana@example.com", 200), ("other@example.com", 401)])
async def test_only_listed_accounts_are_signed_in(allowed, status, client, outbox, monkeypatch):
    monkeypatch.setattr(settings, "allowed_emails", allowed)
    await email_sign_in(client, outbox, "ana@example.com")
    assert (await client.get("/auth/me")).status_code == status
