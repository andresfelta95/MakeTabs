#!/bin/sh
# Run the backend test suites. Each suite configures the app differently
# (settings are read once at import), so they run as separate pytest processes.
#
# Needs a disposable PostgreSQL in DATABASE_URL (an admin URL; the suites
# create, truncate and drop their own databases/tables on it). Never point it
# at the real database.
set -e
case "$DATABASE_URL" in
  *@postgres:5432/maketabs*) echo "refusing to run against the production database" >&2; exit 1 ;;
esac
pytest -q -p no:cacheprovider -o asyncio_default_fixture_loop_scope=session tests/auth "$@"
pytest -q -p no:cacheprovider tests/access "$@"
pytest -q -p no:cacheprovider tests/pipeline "$@"
