import httpx
import pytest

from app.auth.csrf import origin_of
from app.main import app
from conftest import FRONTEND

pytestmark = pytest.mark.asyncio(loop_scope="session")


def bare_client(**headers) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://testserver", headers=headers)


async def test_post_without_origin_or_referer_is_rejected():
    async with bare_client() as c:
        r = await c.post("/auth/logout")
    assert r.status_code == 403 and r.json() == {"detail": "bad_origin"}


@pytest.mark.parametrize(
    "origin",
    [
        "https://evil.example",
        "http://tabs.example.test",  # scheme differs
        "https://tabs.example.test.evil.example",
        "https://sub.tabs.example.test",
        "https://tabs.example.test:8443",
    ],
)
async def test_foreign_origin_is_rejected(origin):
    async with bare_client(Origin=origin) as c:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            r = await c.request(method, "/auth/sessions/revoke-others")
            assert r.status_code == 403 and r.json() == {"detail": "bad_origin"}


async def test_matching_origin_passes():
    async with bare_client(Origin=FRONTEND) as c:
        assert (await c.post("/auth/logout")).status_code == 200
    async with bare_client(Origin="https://TABS.example.test:443") as c:
        assert (await c.post("/auth/logout")).status_code == 200


async def test_referer_fallback():
    async with bare_client(Referer=f"{FRONTEND}/account?x=1") as c:
        assert (await c.post("/auth/logout")).status_code == 200
    # Opaque "null" origin falls back to the Referer.
    async with bare_client(Origin="null", Referer=f"{FRONTEND}/") as c:
        assert (await c.post("/auth/logout")).status_code == 200
    async with bare_client(Referer="https://evil.example/") as c:
        assert (await c.post("/auth/logout")).status_code == 403
    # A present, wrong Origin is not rescued by a good Referer.
    async with bare_client(Origin="https://evil.example", Referer=f"{FRONTEND}/") as c:
        assert (await c.post("/auth/logout")).status_code == 403


async def test_safe_methods_need_no_origin():
    async with bare_client() as c:
        assert (await c.get("/auth/providers")).status_code == 200
        assert (await c.head("/health")).status_code in (200, 405)
        r = await c.options(
            "/auth/logout", headers={"Origin": FRONTEND, "Access-Control-Request-Method": "POST"}
        )
        assert r.status_code == 200


async def test_apple_callback_is_exempt():
    async with bare_client(Origin="https://appleid.apple.com") as c:
        r = await c.post("/auth/apple/callback", data={"state": "nope", "code": "x"})
    # Reaches the route (no 403); unknown state -> login error redirect.
    assert r.status_code == 303
    assert r.headers["location"] == f"{FRONTEND}/login?error=state_invalid"


async def test_exemption_is_exact():
    async with bare_client(Origin="https://appleid.apple.com") as c:
        r = await c.post("/auth/apple/callback/", data={})
        assert r.status_code == 403
        r = await c.post("/auth/google/callback", data={})
        assert r.status_code == 403


async def test_origin_of():
    assert origin_of("https://Tabs.Example.test/x?y") == "https://tabs.example.test"
    assert origin_of("https://a.test:443") == "https://a.test"
    assert origin_of("http://a.test:80/") == "http://a.test"
    assert origin_of("http://localhost:5173") == "http://localhost:5173"
    assert origin_of("null") is None
    assert origin_of("javascript:alert(1)") is None
    assert origin_of("https://a.test:99999") is None
    assert origin_of(None) is None
