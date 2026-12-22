"""Settings that only a separate test deployment uses."""

from app.config import Settings

BASE = {"spotify_client_id": "x", "spotify_client_secret": "x", "_env_file": None}


def test_everyone_is_allowed_by_default():
    assert Settings(**BASE, allowed_emails="").email_allowed("a@b.c")
    assert Settings(**BASE, allowed_emails="").email_allowed(None)


def test_only_listed_emails_when_set():
    s = Settings(**BASE, allowed_emails="Me@Example.com, you@example.com")
    assert s.email_allowed("me@example.com") and s.email_allowed("you@example.com")
    assert not s.email_allowed("other@example.com") and not s.email_allowed(None)


def test_spotify_sign_in_can_be_hidden():
    assert Settings(**BASE).spotify_enabled
    assert not Settings(**BASE, spotify_login=False).spotify_enabled
