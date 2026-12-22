/**
 * Hand-drawn pixel art, stored as character grids.
 *
 * Every sprite is authored on a 16×16 grid and rendered to SVG rects by
 * <PixelSprite>, so it stays crisp at any scale and ships as markup rather
 * than as an image. `.` is transparent; every other character indexes into the
 * sprite's own palette.
 *
 * Two palette values are special:
 *   "@"        → `currentColor`, so a sprite can inherit the text colour
 *   "var(--x)" → a CSS variable, so a sprite re-themes with light/dark mode
 *
 * The subject matter is the product: picks, amps, cassettes, notes.
 *
 * `assertSprites()` at the bottom checks row shape in development, so a
 * mis-typed row fails loudly instead of silently drawing a hole.
 */
export interface Sprite {
  w: number;
  h: number;
  palette: Record<string, string>;
  rows: string[];
}

/* ── Objects ──────────────────────────────────────────────────────────── */

/** Guitar plectrum. The brand mark. */
const pick: Sprite = {
  w: 16,
  h: 16,
  palette: { d: "var(--pix-shade)", g: "@", l: "var(--pix-light)" },
  rows: [
    "................",
    ".....dddddd.....",
    "....dggggggd....",
    "...dllggggggd...",
    "...dlgggggggd...",
    "...dggggggggd...",
    "....dggggggd....",
    "....dggggggd....",
    ".....dggggd.....",
    ".....dggggd.....",
    "......dggd......",
    "......dggd......",
    ".......dd.......",
    ".......dd.......",
    "................",
    "................",
  ],
};

/** Amp cabinet: control panel with knobs over a woven speaker grille. */
const amp: Sprite = {
  w: 16,
  h: 16,
  palette: {
    c: "@",
    d: "var(--pix-body)",
    o: "@",
    s: "var(--pix-mesh-a)",
  },
  rows: [
    "................",
    ".cccccccccccccc.",
    ".cddddddddddddc.",
    ".cdoddoddoddodc.",
    ".cddddddddddddc.",
    ".cssssssssssssc.",
    ".cddddddddddddc.",
    ".cssssssssssssc.",
    ".cddddddddddddc.",
    ".cssssssssssssc.",
    ".cddddddddddddc.",
    ".cssssssssssssc.",
    ".cddddddddddddc.",
    ".cccccccccccccc.",
    "..c..........c..",
    "................",
  ],
};

/** Cassette. Marks a saved library. */
const cassette: Sprite = {
  w: 16,
  h: 16,
  palette: {
    c: "@",
    l: "var(--pix-light)",
    b: "var(--pix-body)",
    w: "var(--pix-hi)",
  },
  rows: [
    "................",
    "................",
    "................",
    ".cccccccccccccc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cbbbbbbbbbbbbc.",
    ".cbwwbbbbbbwwbc.",
    ".cbwwbbbbbbwwbc.",
    ".cbbbbbbbbbbbbc.",
    ".cllllllllllllc.",
    ".cllllbbbbllllc.",
    ".cccccccccccccc.",
    "................",
    "................",
    "................",
  ],
};

/** Folder tab. Used by the folder chips. */
const folder: Sprite = {
  w: 16,
  h: 16,
  palette: { c: "@", l: "var(--pix-light)" },
  rows: [
    "................",
    "................",
    "................",
    "..cccc..........",
    ".cccccccccccccc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cllllllllllllc.",
    ".cccccccccccccc.",
    "................",
    "................",
    "................",
  ],
};

/** Beamed eighth notes. Generic "there is music here". */
const notes: Sprite = {
  w: 16,
  h: 16,
  palette: { g: "@" },
  rows: [
    "................",
    "................",
    "................",
    "....gggggggg....",
    "....gggggggg....",
    "....g......g....",
    "....g......g....",
    "....g......g....",
    "....g......g....",
    "....g......g....",
    ".gggg...gggg....",
    ".gggg...gggg....",
    ".gggg...gggg....",
    "................",
    "................",
    "................",
  ],
};

/** Magnifier. The search field. */
const magnifier: Sprite = {
  w: 16,
  h: 16,
  palette: { g: "@" },
  rows: [
    "................",
    "................",
    "....gggg........",
    "...g....g.......",
    "..g......g......",
    "..g......g......",
    "..g......g......",
    "...g....g.......",
    "....gggg........",
    "........gg......",
    ".........gg.....",
    "..........gg....",
    "...........gg...",
    "................",
    "................",
    "................",
  ],
};

export const SPRITES = {
  pick,
  amp,
  cassette,
  folder,
  notes,
  magnifier,
} satisfies Record<string, Sprite>;

/* Development-only shape check: a row of the wrong length would otherwise
   just draw a short line and look like a design choice. */
if (import.meta.env.DEV) {
  for (const [name, sprite] of Object.entries(SPRITES)) {
    if (sprite.rows.length !== sprite.h) {
      throw new Error(`sprite "${name}": ${sprite.rows.length} rows, expected ${sprite.h}`);
    }
    sprite.rows.forEach((row, y) => {
      if (row.length !== sprite.w) {
        throw new Error(`sprite "${name}" row ${y}: ${row.length} px, expected ${sprite.w}`);
      }
      for (const ch of row) {
        if (ch !== "." && !(ch in sprite.palette)) {
          throw new Error(`sprite "${name}" row ${y}: "${ch}" is not in the palette`);
        }
      }
    });
  }
}
