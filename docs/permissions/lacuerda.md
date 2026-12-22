# La Cuerda (lacuerda.net): permission status

**Status: not confirmed — the integration ships disabled (`LACUERDA_ENABLED=false`).**

La Cuerda's legal notice (https://lacuerda.net/Extras/legal.php) says its
transcriptions are for exclusive private use and prohibits reproduction and
retransmission. Automatically fetching their pages and showing the results
publicly therefore needs La Cuerda's own permission.

As of 2026-12-09 we have a draft authorization (Dec 9), but it can't serve as
that permission: it names **paisbru.com** as the "Authorized Website" (the grant
covers content hosted on and downloaded from that site, not lacuerda.net), and
nothing in it can be traced back to La Cuerda. No copy is kept in this repo.

## To enable

1. Get confirmation from La Cuerda itself, e.g. a reply from an `@lacuerda.net`
   address (contact form: https://lacuerda.net/Extras/contacto.php) that covers:
   automated fetching of lacuerda.net pages on user request, and public display
   of the resulting tabs and generated audio.
2. Store that confirmation here and update this file with what it allows.
3. Set `LACUERDA_ENABLED=true` in `maketabs.env` and restart `maketabs-backend`.

## How the code behaves when enabled

| Rule | Where |
|---|---|
| Fetch only when a user requests a song, never in bulk | `services/lacuerda_source.find_sheet`, called only from the tab/chiptune jobs |
| ≥ 5 s between requests, process-wide; can't be configured lower | `lacuerda_client.min_interval()` / `_wait_for_slot()` |
| Each page downloaded once | disk cache, 30 days (`LACUERDA_CACHE_DIR`, default `/app/audio/lacuerda-cache`) |
| Identify ourselves | User-Agent `MakeTabs/1.0 (+https://tabs.paisbru.com)` |
| Link every result to its source | `source_info.url` → "Chords · La Cuerda" badge and chord-sheet panel |
| Stop immediately | `LACUERDA_ENABLED=false` + restart; no request is made while disabled |
