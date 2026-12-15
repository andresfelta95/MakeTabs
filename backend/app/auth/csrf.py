"""
Origin-based CSRF check (pure ASGI middleware).

Every non-GET/HEAD/OPTIONS request must carry an Origin (or, failing that,
a Referer) whose origin equals FRONTEND_URL's. The one exception is Apple's
cross-site form_post callback, which is protected by its single-use state.
Mismatch -> 403 {"detail": "bad_origin"}.
"""

from __future__ import annotations

import json
from urllib.parse import urlsplit

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
EXEMPT = {("POST", "/auth/apple/callback")}
_DEFAULT_PORTS = {"http": 80, "https": 443}


def origin_of(url: str | None) -> str | None:
    """scheme://host[:port], lowercased, default port dropped; None if unparsable."""
    if not url or url == "null":
        return None
    try:
        parts = urlsplit(url.strip())
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if scheme not in _DEFAULT_PORTS or not host:
        return None
    if port is None or port == _DEFAULT_PORTS[scheme]:
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


class OriginCheckMiddleware:
    def __init__(self, app, allowed_origin: str):
        self.app = app
        self.allowed = origin_of(allowed_origin)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in SAFE_METHODS:
            await self.app(scope, receive, send)
            return
        if (scope["method"], scope["path"]) in EXEMPT:
            await self.app(scope, receive, send)
            return

        headers = {}
        for k, v in scope.get("headers", []):
            name = k.decode("latin-1").lower()
            if name in ("origin", "referer") and name not in headers:
                headers[name] = v.decode("latin-1")

        origin = headers.get("origin")
        candidate = origin_of(origin) if origin and origin != "null" else origin_of(headers.get("referer"))
        if candidate is not None and candidate == self.allowed:
            await self.app(scope, receive, send)
            return

        body = json.dumps({"detail": "bad_origin"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
