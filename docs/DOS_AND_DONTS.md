# MakeTabs: dos and don'ts

Working rules, most of them learned the hard way. Read this before touching the
tab pipeline or deploying.

The rules and measurements about 16-bit songs (and `ACCURACY.md`) moved to the
8bitify project in 2026-12, together with that feature.

## Deployment

- **DO remember there are two services**, and both copy the code into their image
  (nothing is mounted): `maketabs-backend` (FastAPI) and `maketabs-frontend`
  (the React build, served by nginx). Compose file: `docker/compose/maketabs.yml`.
- **DO rebuild the service whose code you changed.** Anything under `frontend/`,
  the tab player included, only changes after rebuilding `maketabs-frontend`.
  ```bash
  docker compose -f docker/compose/maketabs.yml build maketabs-backend maketabs-frontend
  docker compose -f docker/compose/maketabs.yml up -d --force-recreate maketabs-backend maketabs-frontend
  ```
- **DO check which branch is checked out before building.** The compose file
  builds whatever is in the checkout it points at, not `main`.
- **DO bump `CURRENT_ALGORITHM`** (`backend/app/routes/tabs.py`) when you change
  what the tab pipeline produces. A stored tab is made again only when somebody
  asks for the song and its version differs. Opening an old tab by its link still
  shows the old one. Without the bump you'll see "nothing changed", because the
  stored tab is served.
- **DO check that the deploy landed** before drawing conclusions: look at the
  JS bundle that is served, and at the version the backend runs:
  `docker exec maketabs-backend python -c "from app.routes.tabs import CURRENT_ALGORITHM; print(CURRENT_ALGORITHM)"`.
- **DO keep all backend routes under `/api`.** nginx sends only `/api/*` (prefix
  removed) and `/health` to the backend. `/16bit` and `/chiptune/…` redirect to
  8bitify, and every other path is the web app. New backend routes need no nginx
  change. Frontend calls go through the axios client (base URL `/api`).
- **DON'T add an `add_header` inside a `location`** of `frontend/nginx.conf`
  without repeating the security headers there: nginx drops the inherited ones.
- **DON'T write the backend's name straight into `proxy_pass`.** nginx would look
  it up once, at start, and answer 502 after the backend container is recreated.
  That is why it sits in the `$backend` variable.

## Changing things

- **DO make one change at a time**: deploy it, let the user listen, then decide
  the next step. Whether a tab sounds right can't be checked from the server.
- **DON'T put several experiments in one deploy.** When the result is worse you
  can't tell which one did it.
- **DON'T pile changes onto something the user calls "good".** Leave it as it is
  unless asked.
- **DON'T say "my change didn't work"** until you know it is deployed (right
  service rebuilt) and, for audio, that somebody heard it.

## Safety and rollback

- **`main` is meant to be the live, known-good state.** Do experiments on a
  branch. Never merge or deploy one without the user's clear approval.
- **DO roll back fast if the live site breaks:** check out the last good commit,
  rebuild both images, recreate both containers.
- **DO look at the migrations before going back.** The backend runs
  `alembic upgrade head` when it starts, and an older version doesn't know the
  newer migrations, so it won't start on that database until you downgrade it.
  ```bash
  # from any version that still has the 16-bit feature: run this with the NEW
  # image, before starting the older one
  docker exec maketabs-backend alembic downgrade f8c2a1d4b6e9
  ```
  Don't restart the new container after that, or it upgrades the database again.
