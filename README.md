# MakeTabs

Guitar tabs for any song. Live at **https://tabs.paisbru.com**.

## What it does

1. Search a song by title or artist.
2. MakeTabs finds the recording, separates the guitar and writes down what it
   plays.
3. Play along: the tab, a built-in player, and a text download.

Anyone can play the tabs already in the library. Asking for a new song and
keeping folders needs an account (email code, Google or Spotify, no password).
See [docs/accounts.md](docs/accounts.md).

The look is a rehearsal room in pixel art, in amber on black or on paper: a
guitarist plays the notes of the tab while it runs. It comes from pixelkit, a
library shared with 8bitify. See [docs/DESIGN.md](docs/DESIGN.md).

> The 16-bit (chiptune) versions of songs moved to their own app,
> [8bitify](https://8bitify.paisbru.com), in 2026-12. Old `/16bit` and
> `/chiptune/…` links redirect there.

Before touching the pipeline or deploying, read
[docs/DOS_AND_DONTS.md](docs/DOS_AND_DONTS.md).

## Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React + Vite + TypeScript, look by pixelkit, served by nginx |
| Backend | Python 3.11 + FastAPI |
| Sign-in | Email code / magic link, Google, Spotify (Apple built, off) |
| Database | PostgreSQL in production, SQLite for local work |
| ORM | SQLAlchemy + Alembic |
| Audio | yt-dlp + Demucs + basic-pitch |

## Project structure

```
MakeTabs/
├── backend/       # FastAPI app and the tab pipeline
├── frontend/      # React app
└── docs/          # How it works, rules and contracts
```

## Getting started

You need Python 3.11, Node.js 20 or newer, and a Spotify developer app (see
[docs/spotify-integration.md](docs/spotify-integration.md)).

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # fill in your Spotify credentials
alembic upgrade head            # run migrations
uvicorn app.main:app --reload
```

### Frontend

```bash
cd frontend
npm ci
npm run dev                     # http://localhost:5173, sends /api to localhost:8000
npm run dev:mock                # same, with a fake API: no backend needed
```

## Documentation

- [Dos and don'ts](docs/DOS_AND_DONTS.md): working rules and deployment
- [Architecture](docs/architecture.md): how a song becomes a tab, tables, tab format
- [API reference](docs/api.md): backend endpoints
- [Accounts and guest mode](docs/accounts.md): sign-in, sessions, who may do what
- [Design](docs/DESIGN.md): the look, the tab page and the rules for screens
- [Spotify integration](docs/spotify-integration.md): app setup and API usage
- [Scalability notes](docs/scalability.md): what is still missing for many users
- [La Cuerda permission](docs/permissions/lacuerda.md): why that source is off

## Deploy

```bash
docker compose -f docker/compose/maketabs.yml up -d --build
```

- `maketabs-backend`: FastAPI on :8000, 8 GB memory limit and an NVIDIA GPU
  (Demucs and basic-pitch run on it). Model caches and generated audio live in
  named volumes, so rebuilds don't download models again.
- `maketabs-frontend`: nginx on :80, 128 MB / 0.25 CPU.
- Secrets come from an env file outside this repo.
- cloudflared routes `tabs.paisbru.com` to `maketabs-frontend:80`.

The two images are separate. Rebuild the one you changed: editing source does
nothing live until its image is rebuilt.

### Preview deployment

A second copy can run next to the live site. Build the frontend with
`VITE_TEST_VERSION=1` (shows a banner on every page) and
`BACKEND_HOST=<its backend container>`, and give the backend its own database
and audio volume, plus `SPOTIFY_LOGIN=false` and `ALLOWED_EMAILS`
(see `backend/.env.example`).

## Known problems

- A job dies if the container restarts while it runs. It is marked failed at the
  next start, and "Try again" on the tab page runs it again.
- Of the first 117 tabs (counted 2026-08-24) 10 failed: 7 because of restarts, 3
  because of pipeline bugs (a numpy "inhomogeneous shape" error, a Demucs
  timeout, a "tuple indices" error). The Demucs limit was 15 minutes then and is
  30 now; the other two were not checked again.
- Tabs built from Songsterr (dropped in 2026-12) stay in the database but are
  never shown. The page offers to make them again
  (`backend/app/services/retired.py`).
- Never load-tested with many users at once.
