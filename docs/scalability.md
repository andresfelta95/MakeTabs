# Scalability notes

What is already in place, and what is still missing before MakeTabs could serve
many people at once.

## In place

- PostgreSQL in production, through SQLAlchemy and Alembic.
- Many accounts, server-side sessions, encrypted tokens and rate limits
  ([accounts.md](accounts.md)).
- Tabs are made in the background and the page polls for the result.
- One stored tab per song, shared by everybody. It is made again only when the
  algorithm version changes.
- Each account can start 20 new jobs per hour.
- HTTPS through Cloudflare.

## Still missing

**A real job queue.** Jobs run inside the web process, one at a time, and die if
it restarts. With more users: a queue (Celery or RQ with Redis) and separate
workers, so the site and the pipeline can restart and grow on their own.

**Audio storage.** Generated audio sits in a Docker volume on one machine. Object
storage (S3, R2) would let several workers share it.

**Live updates.** The page asks every 2 seconds. Server-sent events or a WebSocket
would be lighter with many open pages.

**Spotify quota.** Apps in development mode allow only a short list of Spotify
users. Email and Google sign-in avoid that limit, but playlists need Spotify. A
public launch needs a quota extension from the Spotify dashboard.

**Database.** `JSONB` for `tab_data` if it ever has to be searched, and connection
pooling when there is more than one backend process.

## Legal points to settle before going big

- **yt-dlp** is fine for personal use, not for a public hosted service. That needs
  a licensed audio source.
- **Spotify's terms** restrict what may be stored. Read them again first.
- **Copyright:** generated tabs are a grey area. Many tab sites have licences with
  publishers.
