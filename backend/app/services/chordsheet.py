"""
Chord sheets (chords written above lyrics, with optional ASCII tab blocks).

Written for La Cuerda's markup, where chords are wrapped in <A>…</A> and tab
rows in <em>…</em> inside a <PRE>, but `parse_text` also accepts plain text
(a chord line is then a line made only of chord names).

The output keeps what a human wrote — sections, chord positions over the lyric,
riffs — and gives the aligner the chord vocabulary and the order chords are
played in. There is no timing in a chord sheet; that comes from the recording.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

# ── chord names ───────────────────────────────────────────────────────────────

_LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_LATIN = {"do": "C", "re": "D", "mi": "E", "fa": "F", "sol": "G", "la": "A", "si": "B"}
_CHORD_RE = re.compile(
    r"^(?P<root>Do|Re|Mi|Fa|Sol|La|Si|[A-G])(?P<acc>[#b♯♭]?)(?P<rest>[^/\s]*)(?:/(?P<bass>(?:Do|Re|Mi|Fa|Sol|La|Si|[A-G])[#b♯♭]?))?$"
)
_REST_RE = re.compile(
    r"^(m|min|maj|M|dim|º|°|aug|\+|sus|add|ø|Δ|[0-9]|\(|\)|b|#)*$"
)

# quality → intervals above the root
QUALITIES: dict[str, tuple[int, ...]] = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "dim": (0, 3, 6),
    "m7b5": (0, 3, 6, 10),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
}


def _pc(root: str, acc: str) -> int:
    root = _LATIN.get(root.lower(), root) if len(root) > 1 else root
    pc = _LETTER_PC[root]
    if acc in ("#", "♯"):
        pc += 1
    elif acc in ("b", "♭"):
        pc -= 1
    return pc % 12


@dataclass(frozen=True)
class Chord:
    label: str  # as written
    root: int  # pitch class 0–11
    quality: str  # key of QUALITIES
    bass: int | None = None

    @property
    def tones(self) -> tuple[int, ...]:
        return tuple((self.root + i) % 12 for i in QUALITIES[self.quality])

    @property
    def key(self) -> str:
        """Identity for alignment: same root + quality = same sound."""
        return f"{self.root}:{self.quality}"

    def transposed(self, semitones: int) -> "Chord":
        b = None if self.bass is None else (self.bass + semitones) % 12
        return Chord(self.label, (self.root + semitones) % 12, self.quality, b)


def _quality(rest: str) -> str:
    r = rest.replace("(", "").replace(")", "")
    if r.startswith(("maj7", "Maj7", "M7", "7M", "Δ")):
        return "maj7"
    if r.startswith(("m7b5", "m7(b5)", "ø")):
        return "m7b5"
    if r.startswith(("dim", "º", "°")):
        return "dim"
    if r.startswith(("aug", "+")):
        return "aug"
    if r.startswith("sus2"):
        return "sus2"
    if r.startswith("sus"):
        return "sus4"
    if r.startswith(("m", "min")) and not r.startswith("maj"):
        return "m7" if "7" in r or "9" in r else "min"
    if re.match(r"^(7|9|11|13)", r):
        return "7"
    return "maj"  # "", "6", "add9", "5", "maj", …


def parse_chord(token: str) -> Chord | None:
    t = token.strip().strip(",.;")
    m = _CHORD_RE.match(t)
    if not m or not _REST_RE.match(m.group("rest")):
        return None
    root = m.group("root")
    pc = _pc(root, m.group("acc"))
    bass = None
    if m.group("bass"):
        bm = re.match(r"(Do|Re|Mi|Fa|Sol|La|Si|[A-G])([#b♯♭]?)", m.group("bass"))
        if bm:
            bass = _pc(bm.group(1), bm.group(2))
    return Chord(label=t, root=pc, quality=_quality(m.group("rest")), bass=bass)


# ── sheet ─────────────────────────────────────────────────────────────────────

@dataclass
class ChordToken:
    col: int
    chord: Chord


@dataclass
class SheetLine:
    chords: list[ChordToken] = field(default_factory=list)
    lyric: str | None = None
    label: str | None = None  # e.g. "Intro:" written on the chord line

    def chord_text(self) -> str:
        """The chord line re-spaced as written (for display)."""
        out = ""
        for tok in self.chords:
            if len(out) < tok.col:
                out += " " * (tok.col - len(out))
            elif out:
                out += " "
            out += tok.chord.label
        if self.label:
            out = self.label + (" " if out and not out.startswith(" ") else "") + out.lstrip()
        return out


@dataclass
class TabBlock:
    rows: list[str]


@dataclass
class SheetSection:
    name: str
    items: list[SheetLine | TabBlock] = field(default_factory=list)


@dataclass
class ChordSheet:
    sections: list[SheetSection]

    def chords_in_order(self) -> list[Chord]:
        out = []
        for s in self.sections:
            for it in s.items:
                if isinstance(it, SheetLine):
                    out.extend(t.chord for t in it.chords)
        return out

    def vocabulary(self) -> list[Chord]:
        seen, out = set(), []
        for c in self.chords_in_order():
            if c.key not in seen:
                seen.add(c.key)
                out.append(c)
        return out

    def to_display(self) -> list[dict]:
        """JSON for the frontend's chord-sheet panel."""
        out = []
        for s in self.sections:
            items = []
            for it in s.items:
                if isinstance(it, TabBlock):
                    items.append({"kind": "tab", "rows": it.rows})
                else:
                    items.append({"kind": "line", "chords": it.chord_text(), "lyric": it.lyric or ""})
            if items:
                out.append({"name": s.name, "items": items})
        return out


_TAB_ROW = re.compile(r"^\s*([eBGDAEbgda])\s*[|:]?[-|0-9hpbr/\\~x()\s]{6,}$")
_SECTION = re.compile(
    r"^\s*\[?\s*((?:intro|coro|estribillo|verso|estrofa|puente|solo|final|outro|pre-?coro|interludio|riff|bridge|chorus|verse)"
    r"[^:\]]{0,30})\s*\]?\s*:?\s*$",
    re.IGNORECASE,
)
_HEADER_COLON = re.compile(r"^\s*([A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑa-záéíóúñ0-9 ()]{1,30})\s*:\s*$")


def _strip_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def _chord_line_from_markup(raw: str) -> SheetLine | None:
    """A line with <A>chord</A> tags → chords at their visual columns."""
    if "<A>" not in raw and "<a>" not in raw:
        return None
    col, tokens, label_parts = 0, [], []
    for part in re.split(r"(<[Aa]>.*?</[Aa]>)", raw):
        if not part:
            continue
        m = re.match(r"<[Aa]>(.*?)</[Aa]>", part)
        if m:
            name = _strip_tags(m.group(1)).strip()
            chord = parse_chord(name)
            if chord:
                tokens.append(ChordToken(col, chord))
            col += len(name)
        else:
            text = _strip_tags(part)
            if text.strip():
                label_parts.append(text.strip())
            col += len(text)
    if not tokens:
        return None
    return SheetLine(chords=tokens, label=" ".join(label_parts) or None)


def _chord_line_from_text(text: str) -> SheetLine | None:
    """Plain text: a line whose every word is a chord (allowing a short label like 'Intro:')."""
    words = list(re.finditer(r"\S+", text))
    if not words:
        return None
    label, tokens = None, []
    for i, w in enumerate(words):
        chord = parse_chord(w.group(0))
        if chord:
            tokens.append(ChordToken(w.start(), chord))
        elif i == 0 and w.group(0).endswith(":"):
            label = w.group(0)
        else:
            return None
    return SheetLine(chords=tokens, label=label) if tokens else None


def parse(body: str, markup: bool = True) -> ChordSheet:
    """Parse a chord sheet. `markup=True` for La Cuerda's <A>/<em> HTML, else plain text."""
    sections = [SheetSection("Intro")]
    pending: SheetLine | None = None  # chord line waiting for its lyric
    tab_rows: list[str] = []

    def flush_tab():
        nonlocal tab_rows
        if len(tab_rows) >= 4:
            sections[-1].items.append(TabBlock(tab_rows))
        tab_rows = []

    def flush_pending():
        nonlocal pending
        if pending is not None:
            sections[-1].items.append(pending)
            pending = None

    for raw in body.replace("\r", "").split("\n"):
        raw = re.sub(r"<div></div>|<div>\s*</div>", "", raw)
        text = _strip_tags(raw).rstrip()

        if _TAB_ROW.match(text):
            flush_pending()
            tab_rows.append(text.strip())
            continue
        flush_tab()

        line = _chord_line_from_markup(raw) if markup else None
        if line is None and not markup:
            line = _chord_line_from_text(text)
        if line is not None:
            flush_pending()
            pending = line
            continue

        if not text.strip():
            flush_pending()
            continue

        header = _SECTION.match(text) or _HEADER_COLON.match(text)
        if header and len(text.strip()) <= 40:
            flush_pending()
            name = header.group(1).strip().title()
            if sections[-1].items or sections[-1].name != "Intro":
                sections.append(SheetSection(name))
            else:
                sections[-1].name = name
            continue

        if pending is not None:
            pending.lyric = text.strip()
            sections[-1].items.append(pending)
            pending = None
        else:
            sections[-1].items.append(SheetLine(lyric=text.strip()))

    flush_pending()
    flush_tab()
    return ChordSheet([s for s in sections if s.items])
