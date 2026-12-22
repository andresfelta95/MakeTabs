"""
La Cuerda (lacuerda.net) client: Spanish-language chord sheets and tabs.

OFF by default. La Cuerda's legal notice limits its transcriptions to private
use, so this must only be enabled (LACUERDA_ENABLED=true) with confirmed
permission from La Cuerda — see docs/permissions/lacuerda.md. When enabled it
fetches only on end-user request and keeps **at least 5 seconds between
consecutive requests**, process-wide; that delay can't be configured lower.

How songs are found (no API exists; these are the public pages):
  1. Artist page  acordes.lacuerda.net/{artist_slug}/  lists every song as
     <li lcd='TR-21'><a href="{song_slug}">Title <em>acordes</em></a>
     `lcd` = one letter per version (T = tab, R = chords…), then the versions
     ranked best-first ("21" = version 2 is the favourite).
  2. If the artist slug guessed from the name isn't there, the site search
     (busca.php?exp=…) gives the artist's link.
  3. Version n lives at /{artist}/{song}.shtml (n = 1) or /{song}-{n}.shtml.

Every page is cached on disk for CACHE_TTL, so a tab and a 16-bit request for
the same song, or a regeneration, don't hit La Cuerda again.
"""

from __future__ import annotations

import hashlib
import html
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

BASE = "https://acordes.lacuerda.net"
USER_AGENT = (
    "MakeTabs/1.0 (+https://tabs.paisbru.com)"
)
AGREEMENT_MIN_INTERVAL = 5.0  # seconds, from the authorization agreement
CACHE_TTL = float(os.environ.get("LACUERDA_CACHE_TTL_SECONDS", str(30 * 24 * 3600)))
CACHE_DIR = Path(os.environ.get("LACUERDA_CACHE_DIR", "/app/audio/lacuerda-cache"))


def enabled() -> bool:
    """Off unless explicitly enabled; see docs/permissions/lacuerda.md."""
    return os.environ.get("LACUERDA_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")


def min_interval() -> float:
    """Spacing between requests: the configured value, never below the agreement's 5 s."""
    try:
        configured = float(os.environ.get("LACUERDA_MIN_INTERVAL", AGREEMENT_MIN_INTERVAL))
    except ValueError:
        configured = AGREEMENT_MIN_INTERVAL
    return max(AGREEMENT_MIN_INTERVAL, configured)


class LaCuerdaError(Exception):
    pass


class LaCuerdaUnavailable(LaCuerdaError):
    """Disabled, rate-limited, server error or network failure — not "song missing"."""


# ── politeness ────────────────────────────────────────────────────────────────

_lock = threading.Lock()
_last_request_at = 0.0


def _wait_for_slot() -> None:
    global _last_request_at
    with _lock:
        wait = _last_request_at + min_interval() - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()


def _cache_path(key: str) -> Path:
    return CACHE_DIR / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".html")


def _cache_get(key: str) -> str | None:
    p = _cache_path(key)
    try:
        if time.time() - p.stat().st_mtime < CACHE_TTL:
            return p.read_text(encoding="utf-8")
    except OSError:
        pass
    return None


def _cache_put(key: str, text: str) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        p = _cache_path(key)
        tmp = p.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        logger.warning("La Cuerda cache write failed", exc_info=True)


# ── names ─────────────────────────────────────────────────────────────────────

def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def slugify(name: str) -> str:
    """La Cuerda's URL slugs: 'Sin Ánimo de Lucro' → 'sin_animo_de_lucro', 'sueños' → 'suenios'."""
    s = name.strip().lower().replace("ñ", "ni")
    s = _strip_accents(s).replace("&", "y")
    s = re.sub(r"['’`´]", "", s)
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


_TITLE_NOISE = re.compile(
    r"\s*[-–(\[].*?(remaster|version|versión|acustic|acústic|live|en vivo|directo|feat|ft\.|edit|mix|unplugged).*$",
    re.IGNORECASE,
)


def normalize_title(title: str) -> str:
    """Comparable form of a song title: no accents, case, punctuation or '(Remastered)'-style suffixes."""
    t = _TITLE_NOISE.sub("", title)
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = _strip_accents(t.lower().replace("ñ", "n"))
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def title_score(wanted: str, candidate: str) -> float:
    a, b = normalize_title(wanted), normalize_title(candidate)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.8
    ta, tb = set(a.split()), set(b.split())
    return 0.7 * len(ta & tb) / len(ta | tb)


# ── data ──────────────────────────────────────────────────────────────────────

@dataclass
class SongEntry:
    slug: str
    title: str
    kinds: str  # one letter per version, e.g. "TR"
    ranking: list[int] = field(default_factory=list)  # version numbers, best first


@dataclass
class Version:
    number: int
    kind: str
    url: str


@dataclass
class Page:
    url: str
    version: int
    artist_slug: str
    song_slug: str
    title: str
    body_html: str  # inner HTML of the transcription <PRE>


_LI_RE = re.compile(
    r"<li[^>]*\blcd=['\"]([A-Za-z]+)-(\d+)['\"][^>]*>\s*<a\s+href=['\"]([a-z0-9_]+)['\"][^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)


def parse_artist_page(text: str) -> list[SongEntry]:
    songs = []
    for kinds, rank, slug, label in _LI_RE.findall(text):
        title = html.unescape(re.sub(r"<em>.*?</em>|<[^>]+>", "", label, flags=re.I | re.S)).strip()
        ranking = [int(d) for d in rank] if len(rank) == len(kinds) else list(range(1, len(kinds) + 1))
        songs.append(SongEntry(slug=slug, title=title, kinds=kinds.upper(), ranking=ranking))
    return songs


def versions_for(artist_slug: str, song: SongEntry) -> list[Version]:
    out = []
    for n in song.ranking:
        if not (1 <= n <= len(song.kinds)):
            continue
        suffix = "" if n == 1 else f"-{n}"
        out.append(Version(n, song.kinds[n - 1], f"{BASE}/{artist_slug}/{song.slug}{suffix}.shtml"))
    return out


_PRE_RE = re.compile(r"<div id=['\"]?t_body['\"]?>\s*<PRE>(.*?)</PRE>", re.IGNORECASE | re.DOTALL)
_TITLE_RE = re.compile(r"<div id=['\"]?tH1['\"]?>(.*?)</div>", re.IGNORECASE | re.DOTALL)


def extract_body(text: str) -> str | None:
    m = _PRE_RE.search(text)
    return m.group(1) if m else None


# ── client ────────────────────────────────────────────────────────────────────

class LaCuerdaClient:
    """Synchronous; used from pipeline worker threads."""

    def __init__(self, timeout: float = 20.0) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "es,en;q=0.8"},
            timeout=timeout,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "LaCuerdaClient":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def _get(self, url: str, params: dict | None = None) -> str | None:
        """Page text, or None for 404. Cached; spaced ≥ 5 s apart; never runs when disabled."""
        if not enabled():
            raise LaCuerdaUnavailable("La Cuerda integration is disabled (LACUERDA_ENABLED=false)")
        key = url + ("?" + "&".join(f"{k}={v}" for k, v in sorted(params.items())) if params else "")
        cached = _cache_get(key)
        if cached is not None:
            return cached
        _wait_for_slot()
        try:
            resp = self._client.get(url, params=params)
        except httpx.HTTPError as e:
            raise LaCuerdaUnavailable(f"La Cuerda request failed: {type(e).__name__}") from e
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise LaCuerdaUnavailable(f"La Cuerda returned {resp.status_code}")
        _cache_put(key, resp.text)
        return resp.text

    def artist_songs(self, artist_slug: str) -> list[SongEntry] | None:
        if not artist_slug:
            return None
        text = self._get(f"{BASE}/{artist_slug}/")
        if text is None:
            return None
        songs = parse_artist_page(text)
        return songs or None

    def search_artist_slug(self, artist: str) -> str | None:
        text = self._get(f"{BASE}/busca.php", {"exp": artist, "lang": "ES"})
        if not text:
            return None
        want = slugify(artist)
        slugs = re.findall(r"<a href=['\"]/([a-z0-9_]+)/['\"]", text)
        for s in slugs:
            if s == want:
                return s
        return slugs[0] if slugs else None

    def find_song(self, artist: str, title: str) -> tuple[str, SongEntry] | None:
        """(artist_slug, song) for the best title match, or None."""
        artist_slug = slugify(artist)
        songs = self.artist_songs(artist_slug)
        if songs is None:
            found = self.search_artist_slug(artist)
            if found and found != artist_slug:
                artist_slug = found
                songs = self.artist_songs(artist_slug)
        if not songs:
            return None
        best = max(songs, key=lambda s: title_score(title, s.title))
        if title_score(title, best.title) < 0.5:
            return None
        return artist_slug, best

    def fetch_page(self, artist_slug: str, song: SongEntry, version: Version) -> Page | None:
        text = self._get(version.url)
        if text is None:
            return None
        body = extract_body(text)
        if body is None:
            return None
        m = _TITLE_RE.search(text)
        shown = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split() if m else []
        return Page(
            url=version.url,
            version=version.number,
            artist_slug=artist_slug,
            song_slug=song.slug,
            title=" ".join(shown) or song.title,
            body_html=body,
        )
