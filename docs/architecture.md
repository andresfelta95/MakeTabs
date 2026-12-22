# Architecture

MakeTabs is a React app and a FastAPI backend. The backend handles sign-in, talks
to Spotify, runs the tab pipeline and stores the results.

```
Browser ─► nginx (maketabs-frontend)
             ├─ /api/*, /health        ─► FastAPI (maketabs-backend) ─► PostgreSQL
             ├─ /16bit, /chiptune/…    ─► 302 to 8bitify.paisbru.com
             └─ everything else        ─► the React app
```

## From song to tab

`POST /tabs/generate` stores a job and starts it in the background
(`backend/app/services/audio_pipeline.py`). The page polls `GET /tabs/{id}` every
2 seconds until it is done.

```
yt-dlp              finds and downloads the recording          downloading
  ▼
Demucs htdemucs_6s  separates the guitar                       separating
  ▼
energy check        stops here if there is no guitar           detecting
  ▼
beat tracking + basic-pitch   notes on a beat grid             transcribing
  ▼
tab builder         string and fret for every note             building
  ▼
database            stored once, shared by everybody
```

Lyrics come from Genius when a token is set. If La Cuerda is enabled, its chord
sheet is tried first (off by default, see
[permissions/lacuerda.md](permissions/lacuerda.md)).

One job runs at a time in the app. The GPU steps also take a lock file shared
with 8bitify, so the two apps don't use the graphics card at once.

## Backend

```
backend/app/
├── main.py        # app, CORS, Origin check, routers
├── config.py      # settings from the environment
├── database.py    # SQLAlchemy engine and session
├── auth/          # sessions, OIDC, account linking, rate limits
├── models/        # tables
├── schemas/       # request and response shapes
├── routes/        # auth, spotify, tabs, folders, catalog
└── services/      # tab pipeline, Spotify clients, email, crypto, lyrics, La Cuerda
```

## Frontend

```
frontend/src/
├── App.tsx        # routes
├── pages/         # Landing, TabsLibrary, TabViewer, Login, EmailVerify, Callback, Account
├── components/    # Layout, the tab and its players, rows, dialogs
├── hooks/         # data and page logic, no markup
├── api/           # axios client and calls
├── lib/           # tab to bars and sounds (timeline), player, tab as text, helpers
├── context/       # colours and animations, remembered
├── app.css        # layout; the look comes from pixelkit (vendor/)
└── types/         # shared types
```

Page logic lives in hooks so that the markup can change without it:
`useSignedInHome` (Landing), `useMyTabs` and `useCatalogPages` (TabsLibrary),
`useEmailLogin` (Login). `lib/tabText.ts` turns a tab into text; `lib/timeline.ts`
turns it into bars and sounds with times, which the player, the sheet and the
guitarist all follow.

## Tables

The models in `backend/app/models/` are the reference.

| Table | What |
|---|---|
| `users`, `auth_identities`, `sessions`, `oauth_states`, `email_login_tokens`, `auth_events` | Accounts, see [accounts.md](accounts.md) |
| `tracks` | Spotify song details, shared by all users |
| `tab_generations` | One row per tab job: status, step, result, source, algorithm version |
| `user_tab_requests` | Who asked for which tab, and when |
| `folders`, `folder_items` | Personal folders |

The 16-bit tables and folder items from before the move to 8bitify stay in the
database, unused.

## Tab JSON format

```json
{
  "tuning": ["E", "A", "D", "G", "B", "e"],
  "bpm": 120.0,
  "source": "ml",
  "guitars": [
    {
      "name": "Guitar",
      "sections": [
        {
          "name": "Section 1",
          "lyrics_section": 0,
          "measures": [
            { "notes": [{ "string": 1, "fret": 0, "beat": 0, "duration": 2 }] }
          ]
        }
      ]
    }
  ],
  "lyrics_sections": [{ "name": "Verse 1", "text": "…" }]
}
```

- `string` 1 is the low E, 6 the high e.
- `beat` is the slot in the measure, 0 to 15 (sixteenth notes). `duration` counts
  the same slots.
- `guitars` has two entries when the lead and the rhythm guitar are clearly apart.
- La Cuerda tabs also carry `chord_sheet` and `source_info`.
- Older tabs have `sections` at the top level instead of `guitars`.

The data is structured, not text, so the page decides how to draw it.
