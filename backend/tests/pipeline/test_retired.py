"""No trace of the source MakeTabs stopped using, and which stored rows count as built from it."""

import re
from pathlib import Path

import app
from app.services.retired import tab_is_retired


def test_no_songsterr_client_left_in_the_app():
    app_dir = Path(app.__file__).resolve().parent
    assert not list(app_dir.rglob("songsterr*.py"))
    sources = [p.read_text() for p in app_dir.rglob("*.py")]
    imports = re.compile(r"^\s*(from|import)\s+.*songsterr", re.IGNORECASE | re.MULTILINE)
    assert sources and not any(imports.search(s) for s in sources)
    assert "songsterr.com" not in "".join(sources)


def test_retired_rules():
    assert tab_is_retired("songsterr")
    assert not tab_is_retired("ml") and not tab_is_retired("lacuerda") and not tab_is_retired(None)
