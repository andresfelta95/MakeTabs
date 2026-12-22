# Design: "backstage amp-rig" in pixel art

One idea drives the whole frontend: **a backstage amp-rig at night**, warm
tube-amber glow on stage-black. Light mode is the daylight version: warm paper,
darker amber. On top of it sits a **pixel-art layer**: sprites, a sequencer-roll
backdrop, a bitmap display typeface and square corners.

## Colours (`frontend/src/index.css`)

Everything themes through CSS variables. Components use the utility classes, not
raw colours. **Keep the class names** (`bg-base`, `bg-elevated`, `bg-card`,
`bg-card-hover`, `text-primary`, `text-secondary`, `border-theme`): every page and
the players depend on them.

| Token | Dark (default) | Light |
|---|---|---|
| `--bg-base` | `#0f0d0a` stage-black | `#f6f2ea` warm paper |
| `--bg-elevated` / `--bg-card` / `--bg-hover` | warm blacks | warm whites |
| `--text-primary` / `--text-secondary` | `#f4eee3` / `#a3988a` | `#1c1712` / `#6e6353` |
| `--accent` | `#fbbf24` tube-glow amber | `#b45309` amber-700 (AA on paper) |
| `--on-accent` | near-black | near-white |
| `--chip` | `#a78bfa` violet | `#7c5cd6` violet |

- **Amber is the product colour.** Violet (`chip`) is a quiet second colour, used
  for chord names, the La Cuerda badge and the text download. The name is left
  over from the 16-bit feature.
- **Use `text-on-accent` on amber fills.** Amber flips from light (dark mode) to
  dark (light mode), so a fixed `text-black` breaks contrast in light mode.
- **Spotify green is only for the "Continue with Spotify" button** (their brand
  rule).

### Pixel tokens

Sprites use `"@"` (`currentColor`) for their main colour and these for the fixed
parts, so **one grid works in both themes**:

| Token | Role |
|---|---|
| `--pix-body` | cabinet / shell interior, dark in both themes |
| `--pix-light` | panel face, folder fill: a translucent lift |
| `--pix-hi` | tape reels, highlights, bright in both themes |
| `--pix-shade` | outline / shadow side |
| `--pix-mesh-a` | speaker grille slats |
| `--pix-grid`, `--pix-playhead`, `--pix-voice-*` | sequencer-roll backdrop |

## The pixel art

There are **no image files**, everything is generated markup.

- `src/lib/sprites.ts`: six 16×16 character grids (pick, amp, cassette, folder,
  notes, magnifier), each with its palette (`.` is transparent). In development a
  wrong row length or an unknown colour throws an error, so a typo can't draw a
  silent hole.
- `src/components/PixelSprite.tsx`: draws a grid as SVG, sharp at any size.
- `src/lib/tracker.ts` + `PianoRollBackdrop.tsx`: the backdrop, a sequencer roll
  with a playhead. It is seeded, so it never changes between renders.
- `src/components/pixel.tsx`: panels, headings, lights, meters and tags.
- `src/components/StepRack.tsx`: the steps of a job as a rack of channel strips.

## Type

Loaded in `frontend/index.html` (Google Fonts):

- **Press Start 2P** (`.font-pixel`): **short, fixed strings only**, such as the
  brand, section headers, badges and buttons. It is unreadable as running text.
- **Bricolage Grotesque**: headings with variable length, such as song titles.
  `h1`–`h3` get it automatically.
- **Space Grotesk**: body text.
- **JetBrains Mono** (`font-mono`): durations, counts, tunings, error text.

If a string comes from a user or an API, it is **not** `font-pixel`.

## Atmosphere

- A fixed radial stage-light glow falls from above the header, which has an amber
  hairline.
- Corner brackets (two per panel, opposite corners) replace rounded corners.
- **Glow is dark mode only** (`.pix-glow`). On paper it looks like a printing
  error, so light mode uses weight and borders.
- Moving bars (`animate-eq1/2/3`) mean "working on it".

## UX rules (learned, keep them)

- **Never hide the main actions behind hover.** Buttons on a song row are always
  visible and labelled.
- Search is the main action on the home page. The big heading folds away while
  searching.
- Library cards work with the keyboard (`role="button"`, `tabIndex`, Enter).
- Amber focus ring everywhere. `prefers-reduced-motion` stops animations and hides
  the playhead.
- Entrances (`.pix-rise`) are CSS, not JS, so content is readable even when the
  bundle is slow.
