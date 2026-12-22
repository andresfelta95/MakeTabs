# MakeTabs backend

FastAPI + PostgreSQL. Accounts, Spotify search, folders, and the pipeline that
turns a recording into guitar tabs.

- Settings: copy `.env.example` to `.env`; each variable is explained there.
- Endpoints: [../docs/api.md](../docs/api.md). Accounts: [../docs/accounts.md](../docs/accounts.md).
- How it fits together: [../docs/architecture.md](../docs/architecture.md).
- Before changing or deploying anything: [../docs/DOS_AND_DONTS.md](../docs/DOS_AND_DONTS.md).

```
app/
├── main.py       entry point, middleware
├── config.py     settings
├── auth/         sessions, sign-in methods, accounts
├── models/       database tables
├── schemas/      request and response types
├── routes/       endpoints
└── services/     tab pipeline (audio_pipeline.py), Spotify, email, limits
```

## Database

```bash
alembic upgrade head
alembic revision --autogenerate -m "describe change"
```

Tables left over from the 16-bit feature have no model on purpose; autogenerate
ignores them.

## Tests

`run_tests.sh`, with `DATABASE_URL` pointing at a throwaway PostgreSQL.
