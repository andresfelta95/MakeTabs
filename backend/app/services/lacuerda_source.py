"""
La Cuerda as a source for the tab and chiptune pipelines.

Order in both pipelines: Songsterr (exact notes) → La Cuerda (human chords,
timed from the recording) → ML transcription. A Songsterr rate limit no longer
ends the job if La Cuerda has the song.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.services import chordsheet
from app.services.lacuerda_client import (
    LaCuerdaClient,
    LaCuerdaUnavailable,
    Page,
    enabled,
    versions_for,
)

logger = logging.getLogger(__name__)

_MAX_VERSIONS_TRIED = 2
_MIN_CHORD_TOKENS = 4
_MIN_DISTINCT_CHORDS = 2


@dataclass
class SheetHit:
    sheet: chordsheet.ChordSheet
    page: Page

    def source_info(self, transpose: int = 0, confidence: float | None = None) -> dict:
        info = {
            "name": "La Cuerda",
            "url": self.page.url,
            "version": self.page.version,
            "transpose": transpose if transpose <= 6 else transpose - 12,
        }
        if confidence is not None:
            info["confidence"] = round(confidence, 2)
        return info


def _usable(sheet: chordsheet.ChordSheet) -> bool:
    chords = sheet.chords_in_order()
    return len(chords) >= _MIN_CHORD_TOKENS and len(sheet.vocabulary()) >= _MIN_DISTINCT_CHORDS


def find_sheet(title: str, artist: str, on_step=lambda _s: None) -> SheetHit | None:
    """The best-ranked usable La Cuerda version of this song, or None."""
    if not enabled():
        return None
    try:
        with LaCuerdaClient() as client:
            on_step("searching_lacuerda")
            found = client.find_song(artist, title)
            if not found:
                logger.info("La Cuerda: no match for %s — %s", artist, title)
                return None
            artist_slug, song = found
            on_step("fetching_lacuerda")
            for version in versions_for(artist_slug, song)[:_MAX_VERSIONS_TRIED]:
                page = client.fetch_page(artist_slug, song, version)
                if page is None:
                    continue
                sheet = chordsheet.parse(page.body_html, markup=True)
                if _usable(sheet):
                    logger.info(
                        "La Cuerda: %s/%s v%d (%d chords, %d distinct)",
                        artist_slug, song.slug, version.number,
                        len(sheet.chords_in_order()), len(sheet.vocabulary()),
                    )
                    return SheetHit(sheet, page)
            logger.info("La Cuerda: %s — %s found but no usable chord sheet", artist, title)
            return None
    except LaCuerdaUnavailable as e:
        logger.warning("La Cuerda unavailable for %s — %s: %s", artist, title, e)
        return None
