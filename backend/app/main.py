import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import update

from app.auth.csrf import OriginCheckMiddleware
from app.config import settings
from app.database import engine
from app.models.tab import TabGeneration
from app.routes import auth, catalog, folders, spotify, tabs

# uvicorn only configures its own loggers; without this the pipeline
# logger.info lines never reach docker logs.
logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
# httpx logs every URL it calls, query included.
logging.getLogger("httpx").setLevel(logging.WARNING)


def _short_access_line(record: logging.LogRecord) -> bool:
    """uvicorn's request log without the client address and the query string."""
    _client, method, path, http_version, status = record.args
    record.args = ("-", method, path.partition("?")[0], http_version, status)
    return True


logging.getLogger("uvicorn.access").addFilter(_short_access_line)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Reset any jobs that were left in 'processing' by a previous crash/restart
    async with engine.begin() as conn:
        await conn.execute(
            update(TabGeneration)
            .where(TabGeneration.status == "processing")
            .values(status="failed", error_message="Job interrupted by server restart")
        )
    yield


app = FastAPI(
    lifespan=lifespan,
    title="MakeTabs API",
    description="Generate guitar tabs from Spotify tracks",
    version="0.1.0",
)

# Sessions are server-side (app.auth.sessions); no cookie-session middleware.

# CSRF: state-changing requests must come from FRONTEND_URL (Origin, else Referer).
app.add_middleware(OriginCheckMiddleware, allowed_origin=settings.frontend_url)

# Added last = outermost, so preflights and 403s still get CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(spotify.router)
app.include_router(tabs.router)
app.include_router(folders.router)
app.include_router(catalog.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
