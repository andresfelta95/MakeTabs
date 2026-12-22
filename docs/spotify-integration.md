# Spotify integration

Spotify gives MakeTabs song search, song details and (if you link it) your
playlists. It never provides audio. It is also one of the ways to sign in, see
[accounts.md](accounts.md).

## Create the Spotify app

1. Open the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
   and click **Create app**.
2. Redirect URI: the `/callback` page of the **frontend**. It must match
   `SPOTIFY_REDIRECT_URI` in `backend/.env` exactly (see `backend/.env.example`).
   Production uses `https://tabs.paisbru.com/callback`.
3. Select **Web API**, save, and copy the client ID and secret to `backend/.env`.

While the app is in development mode, only Spotify users you add in the dashboard
can sign in with it.

## Sign-in flow

Authorization Code flow. The backend keeps the secret and makes every Spotify
call, so tokens never reach the browser.

```
Browser                     Backend                    Spotify
   |-- GET /auth/login ------->|                          |
   |<-- redirect to Spotify ---|                          |
   |-- the user agrees --------------------------------->|
   |<-- back to /callback?code=…&state=… ----------------|
   |-- POST /auth/exchange --->|-- code for tokens ------>|
   |<-- session cookie --------|   (tokens stored encrypted)
```

## Scopes

| Scope | Why |
|-------|-----|
| `user-read-private` | Name |
| `user-read-email` | Contact email |
| `playlist-read-private` | Your private playlists |
| `playlist-read-collaborative` | Playlists you share with others |
| `user-library-read` | Saved songs (asked for, not used yet) |

## Tokens

- Access tokens last one hour. The backend renews them with the refresh token.
- Both are encrypted at rest with AES-256-GCM (`ENCRYPTION_KEY_V2`). The old
  `ENCRYPTION_KEY` (Fernet) is only for reading values from before that change.
- Accounts without Spotify search with the app's own token.

## Endpoints used

| Endpoint | For |
|----------|---------|
| `GET /v1/me` | Profile |
| `GET /v1/me/playlists` | Your playlists |
| `GET /v1/playlists/{id}/items` | Songs of a playlist. Spotify refuses this for playlists you only follow |
| `GET /v1/search?type=track` | Song search, at most 10 per page |
| `GET /v1/tracks/{id}` | One song |

What happens when Spotify is busy, down or refuses is in
[accounts.md](accounts.md#access-rules).
