# MakeTabs — Dos & Don'ts (hard-won lessons)

Practical rules for working on this project safely. Most were learned the hard
way during the 2026-06-14 chiptune work, where a batch of well-intentioned
changes broke a mix the user was happy with. Read this before touching the
chiptune pipeline or deploying.

## Deployment

- **DO remember there are TWO services**, both of which COPY code into their
  image (no bind mount): `maketabs-backend` (FastAPI) and `maketabs-frontend`
  (React build served by nginx). Compose: `docker/compose/maketabs.yml`.
- **DO rebuild the service whose code you changed.** Anything under `frontend/`
  (incl. `ChiptunePlayer.tsx` — playback, channels, gains, mute defaults) only
  takes effect after rebuilding **`maketabs-frontend`**. Rebuilding only the
  backend leaves player changes invisible.
  ```bash
  docker compose -f docker/compose/maketabs.yml build maketabs-backend maketabs-frontend
  docker compose -f docker/compose/maketabs.yml up -d --force-recreate maketabs-backend maketabs-frontend
  ```
- **DO bump `CURRENT_ALGORITHM`** (`backend/app/services/chiptune_pipeline.py`)
  whenever you change chiptune **output** logic — any setting in
  `stem_transcriber.py` (`Params`, `MELODY_LINE`, `BASS_LINE`) or
  `chiptune_builder.py`. Never reuse 2.x versions (they mark retired rows).
  `routes/chiptune.py` only regenerates a stored job when
  `job.algorithm_version != CURRENT_ALGORITHM`. Forget the bump and you'll see
  "nothing changed" because the cached job is served.
- **DO verify the deploy actually landed** before drawing conclusions: check the
  served JS bundle hash / contents and the backend's running `CURRENT_ALGORITHM`
  (`docker exec maketabs-backend python -c "from app.services.chiptune_pipeline import CURRENT_ALGORITHM; print(CURRENT_ALGORITHM)"`).
- **DON'T conclude "my change didn't work"** until you've confirmed it is both
  deployed (right service rebuilt) and, for audio, actually heard.
- **DO keep all backend routes under `/api`.** Since 2026-07 nginx proxies only
  `/api/*` (prefix stripped) and `/health` to the backend; every other path is
  the SPA. This removed the old SPA/API path collision — refreshing
  `/chiptune/<id>` or `/tab/<id>` now works. New backend routers need no nginx
  change; new frontend calls must go through the axios client (baseURL `/api`).

## Change discipline

- **DO make ONE change at a time**, deploy it, have the user listen, *then*
  decide the next step. Audio quality is subjective and can't be verified from
  the server.
- **DO keep changes minimal and additive** when the user is happy with the
  current state. Adding an opt-in voice is safe; rewriting the existing mix is
  not.
- **DON'T batch multiple experimental changes into one deploy.** When the result
  is worse you can't tell which change caused it, and you can wreck a good
  baseline in one shot. (This is exactly what went wrong: 32nd-note grid +
  looser detection + a new lead channel + drums-on were deployed together and
  made songs unrecognizable.)
- **DON'T pile changes onto a pipeline the user calls "good" / "almost
  perfect."** The core mix is **melody (vocals) + harmony (rhythm) + bass**.
  Preserve it byte-for-byte unless explicitly asked to change it.
- **DON'T enable drums or any new voice by default.** New voices are opt-in via
  their mute toggle.

## Chiptune model facts (so you don't relearn them)

- Since algo `3.1.0` (2026-12) chiptunes are **MakeTabs' own transcription,
  part by part from Demucs stems** (no Songsterr): vocals → `melody` (square),
  bass → `bass` (triangle), guitar+piano+other → `harmony` (sawtooth, via
  basic-pitch), drums → `drums` (noise, kick/snare/hi-hat). See
  `stem_transcriber.py` and docs/ACCURACY.md.
- `3.0.0` (full mix, no separation) was accurate but unmusical: half the song
  missing, blips, no drums. Don't go back to it.
- Every note and drum hit carries its exact time in seconds (`t`, `len`) and
  loudness (`vel`); the player uses those. `beat`/`dur`/`measure` are only the
  display grid. Drums play by default for transcribed songs.
- **DON'T tune by ear or on real songs alone.** Change settings through
  `bench/stem_bench.py tune` (generated songs with an exact answer key, tuned
  on seeds 0–39, reported on 40–59), then check real songs. Record the new
  numbers in docs/ACCURACY.md.
- `bench/real_songs.py` runs the production path on real recordings and renders
  `bench/listen/*_chip.mp3` + `*_overlay.mp3` (left: recording, right: chip) —
  listen before deploying any change.
- **This is still the model for changing the pipeline:** one isolated change,
  measured, deployed and listened to on its own.

## Safety / rollback

- **`main` is the live, known-good state.** Do experimental work on a branch and
  never merge/deploy it without explicit user approval.
- **DO roll back fast if production breaks:** `git checkout main`, rebuild both
  images, force-recreate both containers. (Stored jobs auto-regenerate on next
  view because their algorithm_version no longer matches.)
- The `feat/chiptune-32nd-resolution` branch is **reference only** — it bundled
  the changes that broke the mix. Do not redeploy it. Re-introduce any single
  idea from it only on request, one at a time, with the user listening.
