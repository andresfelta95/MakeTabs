"""
Sign-in email via the Resend HTTP API.

In development without RESEND_API_KEY the code and link are logged instead
(the only place a code is ever logged).
"""

from __future__ import annotations

import html
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
SUBJECT = "Your MakeTabs sign-in code"


def render(code: str, link: str) -> tuple[str, str]:
    text = (
        f"Your MakeTabs sign-in code is {code}\n\n"
        f"Or open this link to sign in:\n{link}\n\n"
        "The code and link work once and expire in 15 minutes.\n"
        "If you didn't ask for this, you can ignore this email.\n"
    )
    safe_link = html.escape(link, quote=True)
    body = (
        '<div style="font-family:system-ui,sans-serif;font-size:15px;line-height:1.5;color:#111">'
        "<p>Your MakeTabs sign-in code is</p>"
        f'<p style="font-size:28px;font-weight:bold;letter-spacing:4px;margin:8px 0">{html.escape(code)}</p>'
        f'<p>Or <a href="{safe_link}">click here to sign in</a>.</p>'
        '<p style="color:#555;font-size:13px">The code and link work once and expire in 15 minutes. '
        "If you didn't ask for this, you can ignore this email.</p>"
        "</div>"
    )
    return text, body


async def send_login_email(to: str, code: str, link: str) -> None:
    """Send (or, in keyless development, log) the sign-in email. Never raises."""
    if not settings.resend_api_key:
        if settings.is_dev:
            logger.info("DEV sign-in email for %s: code=%s link=%s", to, code, link)
        else:
            logger.error("email sign-in requested but RESEND_API_KEY is not set")
        return
    text, body = render(code, link)
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                RESEND_URL,
                headers={"Authorization": f"Bearer {settings.resend_api_key}"},
                json={"from": settings.email_from, "to": [to], "subject": SUBJECT, "text": text, "html": body},
            )
        if resp.status_code >= 300:
            logger.error("Resend rejected sign-in email: status=%s", resp.status_code)
    except httpx.HTTPError as e:
        logger.error("Resend request failed: %s", type(e).__name__)
