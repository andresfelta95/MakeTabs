# Accounts & guest mode — design and contract

Status: **in build** (2026-12-08). Branch `feat/accounts`.

This file is the contract between three workstreams (backend auth, backend
access/catalog, frontend). If you need to change an interface below, change
this file in the same commit and say so in your report.

## Goals

1. **Guests** can open the site without signing in and **play what already
   exists**: browse the tab and 16-bit libraries, open any finished tab or
   chiptune, play it, download its audio. Guests **cannot request** new tabs or
   chiptunes, search Spotify, or use folders. Every "generate" action shows a
   sign-in prompt instead.
2. **Accounts** through four doors, all landing on the same `users` row:
   - **Email, passwordless**: enter an email, get a 6-digit code and a magic
     link; either one signs you in. No passwords are ever stored.
   - **Google** (OpenID Connect).
   - **Apple** (Sign in with Apple, OIDC). Built and tested, but **off** until
     the Apple credentials exist (see "Apple" below).
   - **Spotify** (existing). Also linkable from the account page so an
     email/Google/Apple user can import playlists.
3. **Account protection**: server-side revocable sessions, rate limits,
   CSRF protection, no account enumeration, an auth audit log, session list,
   "sign out everywhere", unlink providers, delete account.
4. **Post-quantum posture** (see the section below).

Why this matters beyond guests: Spotify apps in development mode only let a
small allow-list of Spotify users sign in, so today almost nobody *can* log in.
Email and Google remove that ceiling.

## Post-quantum posture

What a quantum computer breaks is classical public-key crypto (RSA, ECDH,
ECDSA). Symmetric crypto and hashes only lose about half their bits (Grover),
so 256-bit keys stay safe. The design follows from that:

| Layer | Choice | PQ status |
|---|---|---|
| Browser ↔ Cloudflare edge | TLS 1.3, hybrid **X25519MLKEM768** (verified `kex=X25519MLKEM768` on tabs.paisbru.com) | PQ |
| Cloudflare ↔ origin | cloudflared tunnel over QUIC (post-quantum key agreement by default) | PQ |
| Sessions | Opaque 256-bit random tokens; DB stores only SHA-256 of the token. **No JWTs, no RSA/ECDSA signatures of our own.** | PQ (symmetric only) |
| Email codes / magic links | 256-bit link token, 6-digit code; both stored as **HMAC-SHA-256** with a server pepper; 15 min, single use, 5 attempts | PQ |
| Secrets at rest (OAuth refresh tokens) | **AES-256-GCM** with versioned keys, replacing Fernet (AES-128-CBC) | PQ |
| OAuth state / PKCE verifier | Stored server-side (`oauth_states`), looked up by SHA-256 of the state | PQ |
| Passwords | None — passwordless by design | n/a |

Honest limits: Google and Apple sign their ID tokens with RS256 / ES256. We
verify those signatures (we can't change them) and fetch the keys over PQ TLS.
Passkeys/WebAuthn are still ECDSA-only industry-wide, so they're out of scope.

## Data model (owner: backend-auth)

- `users`: `spotify_id`, `access_token_enc`, `refresh_token_enc`,
  `token_expires_at` become **nullable**. Add `email_normalized` (unique,
  lowercased + trimmed), `email_verified_at`, `last_login_at`.
- `auth_identities`: `user_id` (FK, cascade), `provider` (`google` | `apple` |
  `spotify`), `subject` (provider's stable user id), `email`,
  `email_is_private` (Apple relay address), `created_at`.
  Unique `(provider, subject)` and `(user_id, provider)` (one account per
  provider per user; unlink first to switch).
- `sessions`: `id`, `token_hash` (unique), `user_id`, `created_at`,
  `last_seen_at`, `expires_at` (absolute, 30 days), idle timeout 7 days,
  `user_agent`, `ip`, `revoked_at`.
- `oauth_states`: `state_hash`, `provider`, `code_verifier_enc`, `nonce`,
  `next_path`, `link_user_id` (nullable — set when linking a provider to a
  signed-in account), `browser_hash`, `created_at`, `expires_at` (10 min),
  `consumed_at`. `browser_hash` is SHA-256 of a random `__Host-mt_oauth`
  cookie (dev: `mt_oauth`; `Secure`, `HttpOnly`, `SameSite=None` so Apple's
  cross-site form_post carries it, 10 min) set when the flow starts; the
  callback/exchange must come from the same browser. This blocks login CSRF
  (replaying an attacker's callback URL in a victim's browser).
- `email_login_tokens`: `email_normalized`, `token_hash`, `code_hash`,
  `attempts`, `created_at`, `expires_at`, `consumed_at`, `ip`. Issuing a new
  token marks older unconsumed ones for that email consumed.
- `users.email` stays as a contact/display email and may be unverified
  (Spotify); only `email_normalized` (verified) is ever used for matching.
- `auth_events`: `user_id` (nullable), `event`, `provider`, `ip`,
  `user_agent`, `created_at`. Also the source for rate limiting.

Account linking rule: a provider identity links to an existing user **only**
by a **verified** email (`email_verified` true from Google/Apple, or a
completed email login). Spotify does not assert verified emails, so Spotify
never auto-links; it links explicitly from the account page.

## Backend interface (Python)

`app/auth/deps.py` — owner: backend-auth; everyone else only imports:

```python
async def get_optional_user(request, db) -> User | None   # never raises
async def get_current_user(request, db) -> User           # 401 {"detail": "auth_required"}
async def require_spotify_user(request, db) -> User       # 401 as above; 403 {"detail": "spotify_not_linked"}
```

`app.routes.auth.get_current_user` stays importable for compatibility.

## HTTP API (paths as the backend sees them; the browser prefixes `/api`)

### Auth (owner: backend-auth)

| Method & path | Who | Notes |
|---|---|---|
| `GET /auth/me` | any | 200 `MeOut` or 401 for guests |
| `GET /auth/providers` | any | `{"email": bool, "google": bool, "apple": bool, "spotify": bool}` — which are configured |
| `POST /auth/email/start` `{email, next?}` | any | **Always** 202 `{"sent": true}` (no enumeration). Sends code + link `FRONTEND_URL/auth/email?token=…` |
| `POST /auth/email/verify` `{email, code}` or `{token}` | any | 200 `MeOut` + session cookie; 400 `{"detail": "invalid_code"}` / `"expired"` / `"too_many_attempts"` |
| `GET /auth/google/login?next=/path` | any | 302 to Google. `redirect_uri` = `FRONTEND_URL/api/auth/google/callback` |
| `GET /auth/google/callback` | Google | Sets cookie, 302 to `FRONTEND_URL{next}`; on failure 302 `/login?error=<code>` |
| `GET /auth/apple/login?next=/path` | any | 302 to Apple, `response_mode=form_post` |
| `POST /auth/apple/callback` | Apple | form_post; same redirect behaviour as Google (303) |
| `GET /auth/login` (alias `/auth/spotify/login`) `?next=&link=1` | any | 302 to Spotify (existing flow, state now server-side) |
| `POST /auth/exchange` `{code, state}` | frontend `/callback` | unchanged contract; returns `MeOut` |
| `POST /auth/logout` | user | revokes current session. (`GET` kept one release for old clients) |
| `GET /auth/sessions` | user | `[{id, created_at, last_seen_at, user_agent, current}]` |
| `DELETE /auth/sessions/{id}` | user | revoke one |
| `POST /auth/sessions/revoke-others` | user | sign out everywhere else |
| `GET /auth/link/{provider}` | user | starts OAuth with `link_user_id` set (google/apple/spotify) |
| `DELETE /auth/identities/{provider}` | user | 409 `{"detail": "last_sign_in_method"}` if it's the only way in |
| `DELETE /auth/account` | user | deletes the user, identities, sessions, folders and request history (generated tabs/chiptunes stay — they're shared catalog) |

`MeOut`:

```json
{
  "id": "uuid",
  "display_name": "string|null",
  "email": "string|null",
  "email_verified": true,
  "providers": ["email", "google", "apple", "spotify"],
  "has_spotify": true,
  "spotify_id": "string|null",
  "created_at": "iso"
}
```

Login error codes (`/login?error=`): `oauth_failed`, `state_invalid`,
`email_unverified`, `already_linked`, `provider_disabled`. When the flow had a
`next`, it is appended: `/login?error=…&next=%2Fpath`.

Response details (backend-auth, refined during build):

- `POST /auth/email/start`: 202 `{"sent": true}`; 422 for a malformed email;
  429 when rate limited; 404 when email sign-in is off (production without
  `RESEND_API_KEY`). The link is `FRONTEND_URL/auth/email?token=…[&next=/path]`.
  Accounts are created on verification, not on request.
- `POST /auth/email/verify`: a request with neither `{token}` nor
  `{email, code}` is 400 `invalid_code`. Wrong code 5 times kills that code
  (`too_many_attempts`, also for the right code afterwards).
- `POST /auth/exchange`: 400 `{"detail": "State mismatch"}` (unchanged) for a
  bad/used/expired state or another browser; 400 `oauth_failed` if Spotify
  rejects the code; 409 `already_linked` when linking a Spotify account that
  belongs to someone else. The stored `next` comes back in the `X-Next-Path`
  response header. When linking (`/auth/link/spotify` or `/auth/login?link=1`)
  no new session is issued; the current one stays.
- `/auth/login?link=1` as a guest: 401 `auth_required`.
- `GET /auth/link/{provider}?next=` defaults `next` to `/account`; on success
  Google/Apple redirect to `FRONTEND_URL{next}` without changing the session.
- `DELETE /auth/identities/{provider}`: `provider` may also be `email`
  (clears the verified email as a sign-in method). 200 `MeOut`; 404
  `{"detail": "not_linked"}`; 409 `last_sign_in_method`.
- `POST /auth/logout` (and `GET`): 200 `{"message": "Logged out"}`, cookie cleared.
- `DELETE /auth/sessions/{id}`: 204; 404 `{"detail": "not_found"}` for an
  unknown/foreign/already-revoked id. Revoking the current one clears the cookie.
- `POST /auth/sessions/revoke-others`: 200 `{"revoked": <count>}`.
- `DELETE /auth/account`: 204, cookie cleared. Audit events are kept with
  `user_id` set to null.

### Access rules (owner: backend-access)

| Endpoint | Guest | Account | Spotify linked |
|---|---|---|---|
| `GET /catalog/tabs?q=&limit=&offset=` → `{items: TabJobOut[], total}` | ✅ | ✅ | ✅ |
| `GET /catalog/chiptunes?q=&limit=&offset=` → `{items: ChiptuneJobOut[], total}` | ✅ | ✅ | ✅ |
| `GET /tabs/{id}`, `GET /tabs/{id}/audio`, `GET /chiptune/{id}` | ✅ | ✅ | ✅ |
| `GET /tabs/statuses?ids=` (first 100 distinct ids) | ✅ | ✅ | ✅ |
| `POST /tabs/generate`, `POST /chiptune/generate` | 401 | ✅ (limit below) | ✅ (limit below) |
| `GET /tabs/history`, `GET /chiptune/history` | 401 | ✅ | ✅ |
| `GET /tabs/track/{spotify_id}` | 401 | ✅ | ✅ |
| `/folders/*` | 401 | ✅ | ✅ |
| `GET /spotify/search`, `GET /spotify/tracks/{id}` | 401 | ✅ (app token) | ✅ |
| `GET /spotify/playlists*` | 401 | 403 `spotify_not_linked` | ✅ |

Guests never start a pipeline job, write a row, or cause a Spotify call.

**Catalog.** Lists **done** generations only, one per track (that track's
latest done generation), newest first (by `completed_at`, falling back to
`created_at`). `q` (≤ 100 chars) is a case-insensitive substring match on
track title or artist; `%` and `_` are literal. `limit` 1–100 (default 30),
`offset` ≥ 0; `total` counts all matching tracks. Items have the
`TabJobOut` / `ChiptuneJobOut` shape, but the heavy fields are trimmed:
`tab_data`, `chiptune_data` and `error` are always `null` in catalog items
(library cards only read `job_id`, `status`, `current_step`, `track`). Fetch
`GET /tabs/{id}` / `GET /chiptune/{id}` for the full payload.

**Spotify tokens.** Search and track lookups (including the track fetch
inside `POST /…/generate`) use the user's own token when Spotify is linked,
and the **client-credentials** app token otherwise
(`app/services/spotify_app_client.py`: cached in-process until ~60 s before
expiry, one fetch at a time behind an asyncio lock). If a linked user's token
is revoked, search/track lookups fall back to the app token, and playlists
answer 403 `spotify_not_linked` (reconnect). Spotify errors map to:

| Situation | Response |
|---|---|
| Spotify 429 with `Retry-After` ≤ 2 s | waited out, retried once |
| Spotify 429 otherwise | 429 `{"detail": "spotify_rate_limited"}` + `Retry-After` |
| Spotify 401 | token refreshed, retried once |
| Unknown / malformed track id | 404 `{"detail": "spotify_track_not_found"}` |
| Bad app credentials, Spotify 5xx, network error | 502 `{"detail": "spotify_unavailable"}` |

**Generation limit.** Each account may *start* at most **20 new pipeline
jobs per rolling hour**, tabs and chiptunes combined (env
`GENERATION_LIMIT_PER_HOUR` overrides). Exceeding it → 429
`{"detail": "generation_rate_limited"}`. Only requests that create a new
generation count (new track, failed, stale algorithm, `force`); requests
served from an existing generation are never counted or blocked. A request
counts when it is the first `user_*_requests` row for its generation. The
check runs before any Spotify call.

## Cookies, CSRF, rate limits (owner: backend-auth)

- Session cookie `__Host-mt_session` (dev over http: `mt_session`):
  `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`. New token on every sign-in.
- Every non-GET/HEAD/OPTIONS request must carry an `Origin` (or `Referer`)
  matching `FRONTEND_URL`, except `POST /auth/apple/callback` (protected by
  state). Mismatch → 403 `{"detail": "bad_origin"}`.
- Client IP: `CF-Connecting-IP`, else the socket address.
- Limits: email start 5/hour per email and 20/hour per IP; verify 5 attempts
  per token and 30/hour per IP; OAuth starts 30/hour per IP. Exceeded → 429
  `{"detail": "rate_limited"}`.
- Email via the Resend HTTP API (`RESEND_API_KEY`, `EMAIL_FROM`). Without a
  key in development, log the code instead of sending.

## Frontend (owner: web)

- No route requires auth except `/account`. `useAuth()` exposes
  `{user, isGuest, isLoading, hasSpotify}`.
- `/login`: "Continue with Google", "Continue with Apple" (only if
  `/auth/providers` says so), "Continue with Spotify", and an email field →
  code entry (6 boxes, paste-friendly) with "or click the link we sent".
  Reads `?next=` and `?error=`.
- `/auth/email?token=…`: verifies the magic link, then goes to `next`.
- Guest landing: catalog search over the libraries + a clear "sign in to
  request any song" call to action. Signed-in landing: as today (Spotify
  search; playlists only when `hasSpotify`, otherwise a "Connect Spotify"
  card).
- Every generate/save-to-folder control, for guests, opens one shared
  `SignInPrompt` dialog (accessible: focus trap, Esc, labelled) that sends
  them to `/login?next=<current path>`.
- `/account`: profile, linked sign-in methods (link/unlink), active sessions
  (revoke one, sign out everywhere), delete account (typed confirmation).
- 401 `auth_required` from any call → open `SignInPrompt`; 403
  `spotify_not_linked` → "Connect Spotify" prompt.
- Security headers in `frontend/nginx.conf`: CSP, HSTS, `nosniff`,
  `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`,
  `frame-ancestors 'none'`.

What the frontend assumes of the backend (refinements, as built):

- `next` is always a same-origin relative path (`safeNext()` in
  `src/lib/safeNext.ts` drops anything else, including `//host`, backslashes
  and dot-segment tricks). The backend should still validate it.
- **Magic link**: `/auth/email` reads `next` from its own query string, so the
  emailed link should be `FRONTEND_URL/auth/email?token=…&next=<next given to
  /auth/email/start>` (omit `next` for `/`).
- **Link flows**: the SPA calls `GET /auth/link/{provider}?next=/account` (or
  the page you were on). Google/Apple should 302 to `next` afterwards; on
  failure `/login?error=<code>` is fine (a signed-in visitor sees the message
  and a link back to the account page).
- **Spotify**: `/auth/exchange` only returns `MeOut`, so the SPA remembers
  where to go (and whether it was a link) in `sessionStorage` before leaving
  for Spotify. If the exchange fails with a `detail` that is a login error
  code (e.g. `already_linked`) the SPA shows that message; anything else reads
  as a generic Spotify failure.
- `/auth/me` answers 401 for guests; it is called with the interceptor off.
  Any other 401 `auth_required` while the SPA thought you were signed in is
  treated as an ended session (UI flips to guest, prompt says so).
- `DELETE /auth/identities/{provider}` is only offered for `google`, `apple`,
  `spotify`; the email door has no unlink button.
- Dev: `npm run dev:mock` serves `frontend/dev/mock-api.mjs`, an in-memory
  mock of this contract (fixed codes/tokens exercise each error).

## Configuration

New env (`/home/server_pc/docker/maketabs.env`):

```
ENCRYPTION_KEY_V2=        # 32 random bytes, base64 (AES-256-GCM)
AUTH_PEPPER=              # 32 random bytes, base64 (HMAC for codes/tokens)
RESEND_API_KEY=
EMAIL_FROM=MakeTabs <login@paisbru.com>
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
APPLE_CLIENT_ID=          # the Services ID, e.g. com.paisbru.tabs.web
APPLE_TEAM_ID=
APPLE_KEY_ID=
APPLE_PRIVATE_KEY=        # contents of the .p8 (PEM)
```

A provider whose settings are empty reports `false` in `/auth/providers` and
its routes return 404.

`ENCRYPTION_KEY_V2` and `AUTH_PEPPER` are **required** outside development
(the app and the migration refuse to start without them; in development an
ephemeral key is generated with a warning). Keep the old `ENCRYPTION_KEY`
(Fernet) set: the migration `f8c2a1d4b6e9` needs it to re-encrypt existing
Spotify tokens to AES-256-GCM, and reads of any leftover legacy value use it.
`SESSION_SECRET_KEY` is no longer used (sessions are server-side) and may be
removed. Deploying logs everyone out once (old Starlette cookies are ignored).

## Apple — what it takes

1. An **Apple Developer Program** membership (paid yearly).
2. An **App ID** with the *Sign in with Apple* capability, then a
   **Services ID** (this is `APPLE_CLIENT_ID`) configured for the web with
   domain `tabs.paisbru.com` and return URL
   `https://tabs.paisbru.com/api/auth/apple/callback`.
3. A **Sign in with Apple key** (`.p8`, gives `APPLE_KEY_ID`) and your
   `APPLE_TEAM_ID`. The backend signs a short-lived ES256 client secret from it
   (Apple caps it at 6 months; we mint a fresh one per request).
4. **Private email relay**: users can hide their email, giving a
   `…@privaterelay.appleid.com` address. To email them (magic links,
   notices) register the sending domain/address under *Sign in with Apple for
   Email Communication*, with SPF and DKIM passing.
5. Apple sends the user's **name only on the first sign-in**, so it's saved
   then.
