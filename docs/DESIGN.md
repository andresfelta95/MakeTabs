# Design

MakeTabs looks like a rehearsal room: worn amps, lit keys and pixel musicians,
in amber on black or on paper. The look comes from **pixelkit**, a small library
shared with [8bitify](https://8bitify.paisbru.com). This app only lays pages out.

pixelkit is installed from `frontend/vendor/pixelkit-*.tgz`. Its own guide, with
every component, is `frontend/node_modules/pixelkit/docs/USING.md`.

## What comes from where

| pixelkit | This app |
|---|---|
| Colours (dark and light), fonts, title letters | `src/app.css`: columns, gaps, phone layout |
| Buttons, fields, dialogs, rows, icons, messages | Pages and what they say |
| Scenes: `GuitaristScene`, `ProgressScene` | `TabStage`: feeds the scene the notes you hear |
| Generated covers (`coverArt`) | `TabSheet`: the tab itself |

- Take controls from the kit. If one is missing, add it there, not here.
- Take colours from the kit's variables (`var(--accent-text)`, `var(--well)`, …).
- `npm test` fails on a raw colour or a home-made `<button>` or `<input>`.
- One exception: "Continue with Google / Apple / Spotify". Those buttons follow
  the rules of each company and live in `BrandButton.tsx`, `BrandIcons.tsx` and
  `brand.css`.

## The tab page

Reading and playing along come first.

- The tab is plain: numbers in the mono face on lines, no pixel letters and no
  effects. Only the number that sounds now is lit, like a key.
- The player sticks to the top of the window and the page scrolls with the music.
  If you scroll by hand, it waits 5 seconds before it moves again.
- The guitarist plays the notes of the tab, and stands still in silence. On
  windows under 900 px high it slides away as you scroll, so it never takes room
  from the tab. "Guitarist" switches it off, and the browser remembers it.
- Space plays and pauses. A press on a bar goes there.

## The wait for a tab

`ProgressScene` shows the real steps of the server; every finished step puts one
more musician on the stage. There is no time estimate, because the server does not
give one.

## Settings

Colours (dark, light, same as the device) and Animations, in the header. Both are
kept in the browser. Animations also follow the system's reduced motion setting.
The first visit is dark.

## Rules

- One main action (amber button) per screen.
- Short, plain sentences. Say what happens, then what to do.
- Actions are always visible, never only on hover.
- Anything you can press is at least 40 px high on a phone.
- Everything works with the keyboard, and the focus is always visible.
- Text meets WCAG AA in both themes.
- Pages fit in 360 px without scrolling sideways.
- Spacing is one of 4, 8, 12, 16, 24, 32 or 48 px.
