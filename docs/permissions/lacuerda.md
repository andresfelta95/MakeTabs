# La Cuerda (lacuerda.net): permission to use their tabs

**Status:** in effect since 2026-12-09, until La Cuerda revokes it in writing with
reasonable notice. The copy in this folder
(`lacuerda-authorization-2026-12-09-unsigned.pdf`) is **unsigned**; the signed copy
was promised for 2026-12-10. Replace the file when it arrives.

## What the agreement allows

- **Automated fetching** of song files from lacuerda.net and its subdomains,
  **on end-user request**.
- **Public display and distribution** of the resulting tabs, transcriptions and
  generated audio to every MakeTabs user, guests included.
- **No per-item credit required.** We still link every La Cuerda-based tab and
  16-bit song to the exact version it came from; it costs nothing.

## What it requires

- **At least 5 seconds between consecutive automated requests.**

## How the code honours it

| Rule | Where |
|---|---|
| Fetch only when a user requests a song, never in bulk | `services/lacuerda_source.find_sheet` is called only from the tab/chiptune jobs |
| ≥ 5 s between requests, process-wide; can't be configured lower | `lacuerda_client.min_interval()` / `_wait_for_slot()` (`LACUERDA_MIN_INTERVAL` may only raise it) |
| Each page downloaded once | disk cache, 30 days (`LACUERDA_CACHE_DIR`, default `/app/audio/lacuerda-cache`) |
| Identify ourselves | User-Agent `MakeTabs/1.0 (+https://tabs.paisbru.com; automated access authorized by lacuerda.net)` |
| Stop immediately if revoked | set `LACUERDA_ENABLED=false` in `maketabs.env` and restart the backend; no request is made while disabled |

## If the permission is revoked

1. `LACUERDA_ENABLED=false`, restart `maketabs-backend`.
2. Decide with La Cuerda whether existing La Cuerda-based tabs stay up; they are
   `tab_generations.source = 'lacuerda'` and `chiptune_data->>'source' = 'lacuerda'`.
3. Clear the cache directory.
