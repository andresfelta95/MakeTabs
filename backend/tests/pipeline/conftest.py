"""Setup for tests/pipeline: Songsterr client and pipeline fallback rules.

No database. Settings get dummy values before the app is imported; the
Songsterr cache goes to a temp dir and request spacing is turned off unless
a test turns it on.
"""

import base64
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

os.environ.setdefault("SPOTIFY_CLIENT_ID", "x")
os.environ.setdefault("SPOTIFY_CLIENT_SECRET", "x")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("ENCRYPTION_KEY_V2", base64.b64encode(os.urandom(32)).decode())
os.environ.setdefault("AUTH_PEPPER", base64.b64encode(os.urandom(32)).decode())

from app.services import lacuerda_client as lc  # noqa: E402
from app.services import songsterr_client as sc  # noqa: E402


@pytest.fixture(autouse=True)
def songsterr_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "CACHE_DIR", tmp_path / "songsterr-cache")
    monkeypatch.setattr(sc, "PAGE_MIN_INTERVAL", 0.0)
    monkeypatch.setattr(sc, "_last_page_at", 0.0)
    yield tmp_path / "songsterr-cache"


@pytest.fixture(autouse=True)
def lacuerda_sandbox(tmp_path, monkeypatch):
    """La Cuerda is OFF unless a test turns it on; its cache is a temp dir and the
    5 s spacing is replaced by a recorder so tests stay fast but can assert it."""
    monkeypatch.setenv("LACUERDA_ENABLED", "false")
    monkeypatch.setattr(lc, "CACHE_DIR", tmp_path / "lacuerda-cache")
    monkeypatch.setattr(lc, "_last_request_at", 0.0)
    waits: list[float] = []
    monkeypatch.setattr(lc, "_wait_for_slot", lambda: waits.append(lc.min_interval()))
    yield waits
