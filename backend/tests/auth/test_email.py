import asyncio
import logging
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import func, select, update

from _support import email_sign_in
from app.auth.security import utcnow
from app.config import settings
from app.models.auth import AuthEvent, EmailLoginToken
from app.models.user import User
from app.services import email as email_service
from conftest import FRONTEND, make_client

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


@pytest.mark.parametrize("email", ["\u212aim@example.com", "ana@ex\u0430mple.com", "\u00f1@example.com"])
async def test_only_ascii_addresses(client, outbox, email):
    r = await client.post("/auth/email/start", json={"email": email})
    assert r.status_code == 422 and r.json() == {"detail": "invalid_email"}
    r = await client.post("/auth/email/verify", json={"email": email, "code": "123456"})
    assert r.status_code == 400 and r.json() == {"detail": "invalid_code"}
    assert outbox == []


async def test_the_code_goes_to_the_address_that_gets_signed_in(client, outbox):
    await client.post("/auth/email/start", json={"email": " Mixed@Example.com "})
    assert [m["to"] for m in outbox] == ["mixed@example.com"]


async def test_limits_count_requests_at_the_same_time(client, outbox):
    async def start(email, ip):
        return (await client.post("/auth/email/start", json={"email": email}, headers={"CF-Connecting-IP": ip})).status_code

    one_address = await asyncio.gather(*(start("same@example.com", f"203.0.113.{i}") for i in range(9)))
    assert sorted(one_address) == [202] * 5 + [429] * 4
    one_ip = await asyncio.gather(*(start(f"p{i}@example.com", "198.51.100.1") for i in range(24)))
    assert sorted(one_ip) == [202] * 20 + [429] * 4


async def test_code_attempts_count_requests_at_the_same_time(client, outbox, db):
    await client.post("/auth/email/start", json={"email": "race@example.com"})
    good = outbox.last_for("race@example.com")["code"]
    bad = "000000" if good != "000000" else "111111"

    async def verify(code, ip):
        body = {"email": "race@example.com", "code": code}
        return await client.post("/auth/email/verify", json=body, headers={"CF-Connecting-IP": ip})

    replies = await asyncio.gather(*(verify(bad, f"203.0.113.{i}") for i in range(12)))
    assert [r.json()["detail"] for r in replies].count("invalid_code") == 4
    assert (await db.execute(select(EmailLoginToken.attempts))).scalar_one() == 5
    assert (await verify(good, "203.0.113.99")).json() == {"detail": "too_many_attempts"}

    replies = await asyncio.gather(*(verify(bad, "198.51.100.2") for _ in range(36)))
    assert sorted(r.status_code for r in replies) == [400] * 30 + [429] * 6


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


async def test_log_has_no_addresses(client, outbox, caplog):
    caplog.set_level(logging.INFO)
    async with make_client(**{"CF-Connecting-IP": "203.0.113.77"}) as c:
        await email_sign_in(c, outbox, "private@example.com")
    assert "event=email_verify_ok" in caplog.text
    assert "203.0.113.77" not in caplog.text and "private@" not in caplog.text


async def test_development_log_has_the_code_but_not_the_address(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(settings, "resend_api_key", None)
    monkeypatch.setattr(settings, "environment", "development")
    await email_service.send_login_email("private@example.com", "123456", "https://x/y")
    assert "123456" in caplog.text and "private@" not in caplog.text


async def test_outbound_urls_are_not_logged(mock_http, caplog):
    caplog.set_level(logging.INFO)
    mock_http.get("https://api.spotify.com/v1/search").mock(return_value=httpx.Response(200))
    async with httpx.AsyncClient() as c:
        await c.get("https://api.spotify.com/v1/search", params={"q": "words"})
    assert "words" not in caplog.text


async def test_request_log_has_no_address_or_query(caplog):
    # The arguments uvicorn logs a request with.
    args = ("203.0.113.77:1234", "GET", "/auth/google/callback?code=abc&state=def", "1.1", 302)
    logger = logging.getLogger("uvicorn.access")
    record = logger.makeRecord(logger.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None)
    assert logger.filter(record)
    assert record.getMessage() == '- - "GET /auth/google/callback HTTP/1.1" 302'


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
