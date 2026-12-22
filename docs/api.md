# API reference

Paths as the backend sees them. The browser puts `/api` in front
(`/api/tabs/history`); nginx, or the Vite dev server, removes it.

Everything answers JSON, except the audio file and the sign-in redirects.
Sign-in (`/auth/*`), sessions, error codes and the full table of who may call
what are in [accounts.md](accounts.md). Short version: guests can read, an
account can ask for songs and keep folders, and playlists need a linked Spotify.

A request that needs an account answers 401 `{"detail": "auth_required"}`.
Requests that change something must come from the site itself (`Origin` check).

## Shapes

**Track**
```json
{
  "spotify_id": "track_id", "title": "Neon Harbor", "artist": "The Static Pines",
  "album": "Album 1", "duration_ms": 382000, "preview_url": null,
  "image_url": "https://…", "has_guitar": true
}
```

**Tab job**
```json
{
  "job_id": "uuid",
  "status": "pending | processing | done | failed",
  "current_step": "transcribing",
  "has_guitar": true,
  "tab_data": { },
  "source": "ml | lacuerda",
  "error": null,
  "track": { },
  "created_at": "iso", "completed_at": "iso"
}
```
`tab_data` is `null` until the job is done (format:
[architecture.md](architecture.md#tab-json-format)). `has_guitar` is `null`
until the pipeline has checked.

## Tabs

| Method & path | Who | Notes |
|---|---|---|
| `POST /tabs/generate` `{spotify_track_id, force?}` | account | Tab job. Reuses the stored tab unless it failed, is from an older algorithm, or `force` is true. 429 `generation_rate_limited` over the hourly limit |
| `GET /tabs/history?limit=` | account | Your tab jobs, newest request first, one per song |
| `GET /tabs/{job_id}` | any | One tab job. Poll it while `pending` or `processing` |
| `GET /tabs/{job_id}/audio` | any | The rendered audio file. 404 if there is none (only La Cuerda tabs get one) |
| `GET /tabs/track/{spotify_id}` | account | Latest tab job of a song, 404 if none |
| `GET /tabs/statuses?ids=a,b` | any | `{spotify_id: {status, job_id}}`, first 100 ids |

## Catalog

| Method & path | Who | Notes |
|---|---|---|
| `GET /catalog/tabs?q=&limit=&offset=` | any | `{items: [tab job], total}`: finished tabs, one per song, newest first. `tab_data` is always `null` here |

## Spotify

| Method & path | Who | Notes |
|---|---|---|
| `GET /spotify/search?q=&limit=&offset=` | account | `{items: [track], total, limit, offset}`. Spotify gives at most 10 per page |
| `GET /spotify/tracks/{id}` | account | One track |
| `GET /spotify/playlists?limit=&offset=` | Spotify linked | `{items: [{id, name, track_count, image_url, shared}], total, limit, offset}`. `shared: false` means you only follow it |
| `GET /spotify/playlists/{id}/tracks?limit=&offset=` | Spotify linked | Same shape as search. `unavailable: true` when Spotify won't share the songs of a playlist that isn't yours |

## Folders

All need an account. Up to 50 folders each.

| Method & path | Notes |
|---|---|
| `GET /folders` | `[{id, name, created_at, tab_count}]` |
| `POST /folders` `{name}` | The new folder. 409 if the name is taken, 400 at the limit |
| `PATCH /folders/{id}` `{name}` | Rename |
| `DELETE /folders/{id}` | 204. The tabs themselves stay |
| `GET /folders/{id}` | `{id, name, created_at, items: [{id, item_type, added_at, track, job_id, job_status}]}` |
| `POST /folders/{id}/items` `{spotify_track_id}` | Save a song |
| `DELETE /folders/{id}/items?spotify_track_id=` | 204 |
| `GET /folders/memberships` | `{spotify_track_id: [folder_id]}` for every song you saved |

`item_type` can be sent too, but `"tab"` is its only value and the default. Songs
that were saved as 16-bit before that feature moved to 8bitify are still in the
database and never listed.

## Health

`GET /health` → `{"status": "ok"}`. nginx also serves it without `/api`, for
uptime monitors.
