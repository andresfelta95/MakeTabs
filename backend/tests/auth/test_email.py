import logging
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import func, select, update

from _support import email_sign_in
from app.auth.security import utcnow
from app.models.auth import AuthEvent, EmailLoginToken
from app.models.user import User
from app.services import email as email_service
from conftest import FRONTEND

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_start_sends_code_and_link_and_never_reveals_existence(client, outbox, db):
    # Existing account vs. unknown email: identical response.
    await email_sign_in(client, outbox, "known@example.com")
    r1 = await client.post("/auth/email/start", json={"email": "known@example.com"})
    r2 = await client.post("/auth/email/start", json={"email": "nobody@example.com"})
    assert r1.status_code == r2.status_code == 202
    assert r1.json() == r2.json() == {"sent": True}

    msg = outbox.last_for("nobody@example.com")
    assert len(msg["code"]) == 6 and msg["code"].isdigit()
    link = urlsplit(msg["link"])
    assert f"{link.scheme}://{link.netloc}{link.path}" == f"{FRONTEND}/auth/email"
    token = parse_qs(link.query)["token"][0]
    assert len(token) >= 43

    # Only HMACs are stored, never the code or the token.
    rows = (await db.execute(select(EmailLoginToken))).scalars().all()
    for row in rows:
        assert msg["code"] not in (row.code_hash, row.token_hash)
        assert token not in (row.code_hash, row.token_hash)


async def test_verify_with_code_signs_in_and_creates_account(client, outbox):
    me = await email_sign_in(client, outbox, "  Ana@Example.COM ")
    assert me["email"] == "ana@example.com"
    assert me["email_verified"] is True
    assert me["providers"] == ["email"]
    assert me["has_spotify"] is False and me["spotify_id"] is None

    r = await client.get("/auth/me")
    assert r.status_code == 200 and r.json()["id"] == me["id"]

    # Same mailbox, different spelling -> same account.
    me2 = await email_sign_in(client, outbox, "ana@example.com")
    assert me2["id"] == me["id"]


async def test_session_cookie_attributes(client, outbox):
    await client.post("/auth/email/start", json={"email": "c@example.com"})
    r = await client.post(
        "/auth/email/verify", json={"email": "c@example.com", "code": outbox.last_for("c@example.com")["code"]}
    )
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-mt_session=")
    lowered = cookie.lower()
    for attr in ("secure", "httponly", "samesite=lax", "path=/", "max-age=2592000"):
        assert attr in lowered
    assert "domain=" not in lowered


async def test_magic_link_token_signs_in_once(client, outbox):
    await client.post("/auth/email/start", json={"email": "link@example.com", "next": "/tabs/42"})
    link = outbox.last_for("link@example.com")["link"]
    q = parse_qs(urlsplit(link).query)
    assert q["next"] == ["/tabs/42"]
    r = await client.post("/auth/email/verify", json={"token": q["token"][0]})
    assert r.status_code == 200 and r.json()["email"] == "link@example.com"
    r = await client.post("/auth/email/verify", json={"token": q["token"][0]})
    assert r.status_code == 400 and r.json() == {"detail": "invalid_code"}


async def test_unsafe_next_is_dropped_from_link(client, outbox):
    await client.post("/auth/email/start", json={"email": "n@example.com", "next": "//evil.example/x"})
    assert "next" not in parse_qs(urlsplit(outbox.last_for("n@example.com")["link"]).query)


async def test_wrong_code_then_attempt_limit(client, outbox):
    await client.post("/auth/email/start", json={"email": "w@example.com"})
    good = outbox.last_for("w@example.com")["code"]
    bad = "000000" if good != "000000" else "111111"
    for _ in range(4):
        r = await client.post("/auth/email/verify", json={"email": "w@example.com", "code": bad})
        assert r.status_code == 400 and r.json() == {"detail": "invalid_code"}
    r = await client.post("/auth/email/verify", json={"email": "w@example.com", "code": bad})
    assert r.json() == {"detail": "too_many_attempts"}
    # Even the right code is dead now.
    r = await client.post("/auth/email/verify", json={"email": "w@example.com", "code": good})
    assert r.status_code == 400 and r.json() == {"detail": "too_many_attempts"}


async def test_expired_code(client, outbox, db):
    await client.post("/auth/email/start", json={"email": "old@example.com"})
    await db.execute(update(EmailLoginToken).values(expires_at=utcnow() - timedelta(seconds=1)))
    await db.commit()
    code = outbox.last_for("old@example.com")["code"]
    r = await client.post("/auth/email/verify", json={"email": "old@example.com", "code": code})
    assert r.status_code == 400 and r.json() == {"detail": "expired"}


async def test_code_is_single_use(client, outbox):
    await client.post("/auth/email/start", json={"email": "once@example.com"})
    code = outbox.last_for("once@example.com")["code"]
    r = await client.post("/auth/email/verify", json={"email": "once@example.com", "code": code})
    assert r.status_code == 200
    r = await client.post("/auth/email/verify", json={"email": "once@example.com", "code": code})
    assert r.status_code == 400 and r.json() == {"detail": "invalid_code"}


async def test_new_code_invalidates_older_ones(client, outbox):
    await client.post("/auth/email/start", json={"email": "two@example.com"})
    first = outbox.last_for("two@example.com")
    await client.post("/auth/email/start", json={"email": "two@example.com"})
    second = outbox.last_for("two@example.com")
    first_token = parse_qs(urlsplit(first["link"]).query)["token"][0]
    if first["code"] != second["code"]:
        r = await client.post("/auth/email/verify", json={"email": "two@example.com", "code": first["code"]})
        assert r.json() == {"detail": "invalid_code"}
    r = await client.post("/auth/email/verify", json={"token": first_token})
    assert r.json() == {"detail": "invalid_code"}
    r = await client.post("/auth/email/verify", json={"email": "two@example.com", "code": second["code"]})
    assert r.status_code == 200


async def test_malformed_requests(client, outbox):
    r = await client.post("/auth/email/start", json={"email": "not-an-email"})
    assert r.status_code == 422
    r = await client.post("/auth/email/verify", json={})
    assert r.status_code == 400 and r.json() == {"detail": "invalid_code"}
    r = await client.post("/auth/email/verify", json={"email": "ghost@example.com", "code": "123456"})
    assert r.status_code == 400 and r.json() == {"detail": "invalid_code"}


async def test_per_email_rate_limit(client, outbox):
    for _ in range(5):
        r = await client.post("/auth/email/start", json={"email": "rl@example.com"})
        assert r.status_code == 202
    r = await client.post("/auth/email/start", json={"email": "RL@example.com"})
    assert r.status_code == 429 and r.json() == {"detail": "rate_limited"}


async def test_per_ip_start_rate_limit_uses_cf_connecting_ip(client, outbox):
    for i in range(20):
        r = await client.post(
            "/auth/email/start", json={"email": f"u{i}@example.com"}, headers={"CF-Connecting-IP": "203.0.113.9"}
        )
        assert r.status_code == 202
    r = await client.post(
        "/auth/email/start", json={"email": "u99@example.com"}, headers={"CF-Connecting-IP": "203.0.113.9"}
    )
    assert r.status_code == 429
    # A different client IP is unaffected.
    r = await client.post(
        "/auth/email/start", json={"email": "u99@example.com"}, headers={"CF-Connecting-IP": "203.0.113.10"}
    )
    assert r.status_code == 202


async def test_per_ip_verify_rate_limit(client, outbox):
    headers = {"CF-Connecting-IP": "198.51.100.7"}
    for i in range(30):
        r = await client.post("/auth/email/verify", json={"email": f"x{i}@example.com", "code": "123456"}, headers=headers)
        assert r.status_code == 400
    r = await client.post("/auth/email/verify", json={"email": "x@example.com", "code": "123456"}, headers=headers)
    assert r.status_code == 429 and r.json() == {"detail": "rate_limited"}


async def test_events_logged_without_secrets(client, outbox, db, caplog):
    caplog.set_level(logging.DEBUG)
    me = await email_sign_in(client, outbox, "audit@example.com")
    msg = outbox.last_for("audit@example.com")
    token = parse_qs(urlsplit(msg["link"]).query)["token"][0]
    events = (await db.execute(select(AuthEvent.event, AuthEvent.user_id))).all()
    assert ("email_start", None) in events
    assert ("email_verify_ok", me["id"]) in events
    session_cookie = client.cookies.get("__Host-mt_session")
    for secret in (msg["code"], token, session_cookie):
        assert secret and secret not in caplog.text


async def test_resend_request_shape(mock_http):
    route = mock_http.post(email_service.RESEND_URL).mock(return_value=httpx.Response(200, json={"id": "e1"}))
    await email_service.send_login_email("to@example.com", "123456", f"{FRONTEND}/auth/email?token=abc")
    assert route.called
    req = route.calls.last.request
    assert req.headers["authorization"] == "Bearer re_test_dummy"
    import json

    body = json.loads(req.content)
    assert body["subject"] == "Your MakeTabs sign-in code"
    assert body["to"] == ["to@example.com"]
    assert "123456" in body["text"] and "123456" in body["html"]
    assert "token=abc" in body["html"]


async def test_resend_failure_does_not_raise(mock_http):
    mock_http.post(email_service.RESEND_URL).mock(side_effect=httpx.ConnectError("down"))
    await email_service.send_login_email("to@example.com", "123456", "https://x/y")


async def test_user_count_unchanged_by_start(client, outbox, db):
    await client.post("/auth/email/start", json={"email": "lazy@example.com"})
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 0  # accounts are created on verification, not on request
