// Dev-only mock of the MakeTabs API (docs/accounts.md + docs/api.md shapes).
//
// Never part of the production bundle: Vite only loads it from vite.config.ts
// when MOCK_API=1 (`npm run dev:mock`), and it can run standalone as a fake
// backend for testing the nginx image (`node dev/mock-api.mjs 8000`).
//
// State is in memory and global (one "browser" at a time). Handy switches:
//   GET /__mock/state                    → current state
//   GET /__mock/login?as=email|google|spotify → sign in without the UI
//   GET /__mock/logout                   → back to guest
//   GET /__mock/apple?on=1               → toggle the Apple provider
// Email codes: 123456 signs in; 000000 → invalid_code; 111111 → expired;
// 222222 → too_many_attempts; 333333 → 429 rate_limited.
// Magic-link tokens: "good" signs in; "expired" → expired; anything else → invalid.
// An email containing "ratelimit" makes /auth/email/start answer 429.

import http from "node:http";

const ARTISTS = ["The Static Pines", "Velvet Arcade", "Kilowatt Choir", "Mira Sol", "Paper Lanterns", "Night Bus"];
const TITLES = [
  "Neon Harbor", "Cassette Summer", "Low Battery", "Glass Highway", "Pixel Rain", "Midnight Diner",
  "Copper Sky", "Slow Static", "Paper Planes Over Lisbon", "Echo Valley", "Vapor Trails", "Gold Tooth",
  "Northern Wire", "Tape Hiss Lullaby", "Basement Comets", "Rust & Bloom", "Weekend Satellite",
  "Signal Fire", "Orchard Lights", "Sunday Engine", "Bitcrush Heart", "Lighthouse Radio",
  "Second Verse", "Thunder Tape", "Velour", "Half Moon Motel", "Overdrive Prayer", "Static Bloom",
];

const iso = (minsAgo) => new Date(Date.now() - minsAgo * 60_000).toISOString();

function track(i) {
  return {
    spotify_id: `trk${String(i).padStart(4, "0")}`,
    title: TITLES[i % TITLES.length],
    artist: ARTISTS[i % ARTISTS.length],
    album: `Album ${1 + (i % 5)}`,
    duration_ms: 150_000 + i * 3_000,
    preview_url: null,
    // One real-CDN-shaped URL so CSP img-src is exercised; the rest use the
    // pixel placeholder.
    image_url: i === 0 ? "https://i.scdn.co/image/ab67616d0000b2730000000000000000000000ff" : null,
    has_guitar: true,
  };
}

function tabData() {
  const riff = (base) => ({
    notes: [0, 2, 4, 6, 8, 10, 12, 14].map((beat, k) => ({
      string: 6 - (k % 3),
      fret: base + (k % 4),
      beat,
      duration: 2,
    })),
  });
  return {
    tuning: ["E", "A", "D", "G", "B", "E"],
    bpm: 112,
    guitars: [
      {
        name: "Guitar 1",
        sections: [
          { name: "Intro", lyrics_section: 0, measures: [riff(0), riff(2), riff(3), riff(0)] },
          { name: "Verse", lyrics_section: 1, measures: [riff(5), riff(7), riff(5), riff(3)] },
        ],
      },
      { name: "Guitar 2", sections: [{ name: "Intro", measures: [riff(7), riff(9)] }] },
    ],
    lyrics_sections: [
      { name: "Intro", text: "(instrumental)" },
      { name: "Verse 1", text: "Lights on the water\nhum like a radio" },
    ],
  };
}

function chiptuneData() {
  // Shape of a transcribed song (algo 3.0.0): exact times in seconds (t, len),
  // loudness (vel), no drums, and the self-check the backend stores.
  const bpm = 132;
  const slot = 60 / bpm / 4;
  const tonal = (waveform, base) => ({
    waveform,
    sections: [
      {
        name: "Section 1",
        measures: [0, 1, 2, 3].map((m) => ({
          notes: [0, 4, 8, 12].map((beat, k) => ({
            pitch: base + ((m * 2 + k * 3) % 12),
            beat,
            dur: 3,
            t: Number(((m * 16 + beat) * slot + 0.011 * k).toFixed(4)),
            len: Number((3 * slot * (0.8 + 0.1 * k)).toFixed(4)),
            vel: [1, 0.7, 0.85, 0.55][k],
          })),
        })),
      },
    ],
  });
  return {
    bpm,
    source: "transcribed",
    accuracy: { supported: 0.9, coverage: 0.8, notes: 48, drum_hits: 32 },
    tracks: {
      melody: tonal("square", 72),
      harmony: tonal("sawtooth", 64),
      bass: tonal("triangle", 40),
      drums: {
        waveform: "noise",
        patterns: [0, 1, 2, 3].flatMap((measure) =>
          [[0, "kick"], [4, "snare"], [8, "kick"], [12, "snare"], [0, "hihat"], [4, "hihat"], [8, "hihat"], [12, "hihat"]]
            .map(([beat, type]) => ({ measure, beat, type, t: Number(((measure * 16 + beat) * slot).toFixed(4)), vel: 0.8 })),
        ),
      },
    },
  };
}

const TAB_JOBS = Array.from({ length: 46 }, (_, i) => ({
  job_id: `tab-${i}`,
  status: "done",
  current_step: null,
  has_guitar: true,
  source: "ml",
  tab_data: tabData(),
  error: null,
  track: track(i),
  created_at: iso(i * 90),
  completed_at: iso(i * 90 - 5),
}));

const CHIP_JOBS = Array.from({ length: 23 }, (_, i) => ({
  job_id: `chip-${i}`,
  status: "done",
  current_step: null,
  chiptune_data: chiptuneData(),
  error: null,
  track: track(i + 3),
  created_at: iso(i * 120),
  completed_at: iso(i * 120 - 5),
}));

const state = {
  user: null,
  apple: false,
  sessions: [],
  folders: [],
};

function makeUser(kind) {
  const base = {
    id: "user-1",
    display_name: kind === "spotify" ? "Ada Spotify" : kind === "google" ? "Ada Lovelace" : null,
    email: "ada@example.com",
    email_verified: kind !== "spotify",
    providers: [kind],
    has_spotify: kind === "spotify",
    spotify_id: kind === "spotify" ? "ada_spotify" : null,
    created_at: iso(60 * 24 * 40),
  };
  return base;
}

function signIn(kind) {
  state.user = makeUser(kind);
  state.sessions = [
    {
      id: "sess-current",
      created_at: iso(5),
      last_seen_at: iso(0),
      user_agent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      current: true,
    },
    {
      id: "sess-phone",
      created_at: iso(60 * 24 * 3),
      last_seen_at: iso(60 * 5),
      user_agent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
      current: false,
    },
    {
      id: "sess-laptop",
      created_at: iso(60 * 24 * 12),
      last_seen_at: iso(60 * 24 * 2),
      user_agent: "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) Gecko/20100101 Firefox/133.0",
      current: false,
    },
  ];
  return state.user;
}

function addProvider(p) {
  if (!state.user) return;
  if (!state.user.providers.includes(p)) state.user.providers.push(p);
  if (p === "spotify") {
    state.user.has_spotify = true;
    state.user.spotify_id = "ada_spotify";
  }
}

// ── tiny response helpers ────────────────────────────────────────────────

function send(res, status, body, headers = {}) {
  const data = body === undefined ? "" : JSON.stringify(body);
  res.writeHead(status, { "Content-Type": "application/json", ...headers });
  res.end(data);
}
const redirect = (res, to, status = 302) => {
  res.writeHead(status, { Location: to });
  res.end();
};
const authRequired = (res) => send(res, 401, { detail: "auth_required" });

async function readJson(req) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    return {};
  }
}

function page(list, url) {
  const q = (url.searchParams.get("q") || "").toLowerCase();
  const limit = Math.min(Number(url.searchParams.get("limit") || 40), 100);
  const offset = Number(url.searchParams.get("offset") || 0);
  const filtered = q
    ? list.filter((j) => j.track.title.toLowerCase().includes(q) || j.track.artist.toLowerCase().includes(q))
    : list;
  return { items: filtered.slice(offset, offset + limit), total: filtered.length };
}

/** A 2-second, 22.05 kHz mono WAV: a soft A-minor arpeggio. */
function wav() {
  const rate = 22050;
  const n = rate * 2;
  const buf = Buffer.alloc(44 + n * 2);
  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + n * 2, 4);
  buf.write("WAVEfmt ", 8);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(rate, 24);
  buf.writeUInt32LE(rate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(n * 2, 40);
  const notes = [220, 261.63, 329.63, 440];
  for (let i = 0; i < n; i++) {
    const f = notes[Math.floor((i / n) * 4)];
    const env = 1 - ((i * 4) % n) / n;
    buf.writeInt16LE(Math.round(Math.sin((2 * Math.PI * f * i) / rate) * 8000 * env), 44 + i * 2);
  }
  return buf;
}

const PLAYLISTS = [
  { id: "pl-1", name: "Practice set", track_count: 6, image_url: null },
  { id: "pl-2", name: "Road trip", track_count: 4, image_url: null },
  { id: "pl-3", name: "Chill riffs", track_count: 5, image_url: null },
  { id: "pl-4", name: "Someone else's mix", track_count: 30, image_url: null, shared: false },
];

// ── router ───────────────────────────────────────────────────────────────

export async function handle(req, res) {
  const url = new URL(req.url, "http://mock.local");
  let path = url.pathname.replace(/^\/api(?=\/)/, "");
  const m = req.method;
  const u = state.user;

  // Test switches
  if (path === "/__mock/state") return send(res, 200, state);
  if (path === "/__mock/login") return send(res, 200, signIn(url.searchParams.get("as") || "email"));
  if (path === "/__mock/logout") {
    state.user = null;
    return send(res, 200, { ok: true });
  }
  if (path === "/__mock/apple") {
    state.apple = url.searchParams.get("on") === "1";
    return send(res, 200, { apple: state.apple });
  }
  if (path === "/health") return send(res, 200, { status: "ok" });

  // ── auth
  if (path === "/auth/me") return u ? send(res, 200, u) : authRequired(res);
  if (path === "/auth/providers")
    return send(res, 200, { email: true, google: true, apple: state.apple, spotify: true });
  if (path === "/auth/email/start" && m === "POST") {
    const body = await readJson(req);
    if (String(body.email || "").includes("ratelimit")) return send(res, 429, { detail: "rate_limited" });
    console.log(`[mock] email code for ${body.email}: 123456 (next=${body.next})`);
    return send(res, 202, { sent: true });
  }
  if (path === "/auth/email/verify" && m === "POST") {
    const body = await readJson(req);
    if (body.token !== undefined) {
      if (body.token === "good") return send(res, 200, signIn("email"));
      return send(res, 400, { detail: body.token === "expired" ? "expired" : "invalid_code" });
    }
    const errs = { "000000": [400, "invalid_code"], "111111": [400, "expired"], "222222": [400, "too_many_attempts"], "333333": [429, "rate_limited"] };
    if (body.code === "123456") return send(res, 200, signIn("email"));
    const [status, detail] = errs[body.code] || [400, "invalid_code"];
    return send(res, status, { detail });
  }
  const oauth = path.match(/^\/auth\/(google|apple)\/login$/);
  if (oauth) {
    signIn(oauth[1]);
    return redirect(res, url.searchParams.get("next") || "/");
  }
  if (path === "/auth/login" || path === "/auth/spotify/login")
    return redirect(res, "/callback?code=mockcode&state=mockstate");
  if (path === "/auth/exchange" && m === "POST") {
    if (u) {
      addProvider("spotify");
      return send(res, 200, state.user);
    }
    return send(res, 200, signIn("spotify"));
  }
  if (path === "/auth/logout") {
    state.user = null;
    return send(res, 200, { ok: true });
  }
  const link = path.match(/^\/auth\/link\/(google|apple|spotify)$/);
  if (link) {
    if (!u) return authRequired(res);
    if (link[1] === "spotify") return redirect(res, "/callback?code=mockcode&state=mocklink");
    addProvider(link[1]);
    return redirect(res, url.searchParams.get("next") || "/account");
  }
  const ident = path.match(/^\/auth\/identities\/(\w+)$/);
  if (ident && m === "DELETE") {
    if (!u) return authRequired(res);
    if (u.providers.length <= 1) return send(res, 409, { detail: "last_sign_in_method" });
    u.providers = u.providers.filter((p) => p !== ident[1]);
    if (ident[1] === "spotify") {
      u.has_spotify = false;
      u.spotify_id = null;
    }
    return send(res, 204);
  }
  if (path === "/auth/sessions") return u ? send(res, 200, state.sessions) : authRequired(res);
  if (path === "/auth/sessions/revoke-others" && m === "POST") {
    if (!u) return authRequired(res);
    state.sessions = state.sessions.filter((s) => s.current);
    return send(res, 204);
  }
  const sess = path.match(/^\/auth\/sessions\/([\w-]+)$/);
  if (sess && m === "DELETE") {
    if (!u) return authRequired(res);
    state.sessions = state.sessions.filter((s) => s.id !== sess[1]);
    return send(res, 204);
  }
  if (path === "/auth/account" && m === "DELETE") {
    if (!u) return authRequired(res);
    state.user = null;
    return send(res, 204);
  }

  // ── catalog (public)
  if (path === "/catalog/tabs") return send(res, 200, page(TAB_JOBS, url));
  if (path === "/catalog/chiptunes") return send(res, 200, page(CHIP_JOBS, url));

  // ── tabs
  if (path === "/tabs/statuses") {
    const ids = (url.searchParams.get("ids") || "").split(",");
    const out = {};
    for (const j of TAB_JOBS) if (ids.includes(j.track.spotify_id)) out[j.track.spotify_id] = { status: j.status, job_id: j.job_id };
    return send(res, 200, out);
  }
  if (path === "/tabs/history") return u ? send(res, 200, TAB_JOBS.slice(0, 4)) : authRequired(res);
  if (path === "/tabs/generate" && m === "POST") return u ? send(res, 200, TAB_JOBS[0]) : authRequired(res);
  const audio = path.match(/^\/tabs\/([\w-]+)\/audio$/);
  if (audio) {
    const body = wav();
    res.writeHead(200, {
      "Content-Type": "audio/wav",
      "Content-Length": body.length,
      "Content-Disposition": `attachment; filename="${audio[1]}.wav"`,
    });
    return res.end(body);
  }
  const tab = path.match(/^\/tabs\/([\w-]+)$/);
  if (tab) {
    const job = TAB_JOBS.find((j) => j.job_id === tab[1]);
    return job ? send(res, 200, job) : send(res, 404, { detail: "not_found" });
  }

  // ── chiptune
  if (path === "/chiptune/history") return u ? send(res, 200, CHIP_JOBS.slice(0, 2)) : authRequired(res);
  if (path === "/chiptune/generate" && m === "POST") return u ? send(res, 200, CHIP_JOBS[0]) : authRequired(res);
  const chip = path.match(/^\/chiptune\/([\w-]+)$/);
  if (chip) {
    const job = CHIP_JOBS.find((j) => j.job_id === chip[1]);
    return job ? send(res, 200, job) : send(res, 404, { detail: "not_found" });
  }

  // ── spotify
  if (path === "/spotify/search") {
    if (!u) return authRequired(res);
    const q = (url.searchParams.get("q") || "").toLowerCase();
    const items = Array.from({ length: 12 }, (_, i) => track(i + 50)).map((t, i) => ({ ...t, title: `${q} ${t.title}`, spotify_id: i === 0 ? TAB_JOBS[0].track.spotify_id : t.spotify_id }));
    return send(res, 200, { items, total: items.length, limit: 20, offset: 0 });
  }
  if (path.startsWith("/spotify/playlists")) {
    if (!u) return authRequired(res);
    if (!u.has_spotify) return send(res, 403, { detail: "spotify_not_linked" });
    const pl = path.match(/^\/spotify\/playlists\/([\w-]+)\/tracks$/);
    if (pl) {
      if (PLAYLISTS.find((p) => p.id === pl[1])?.shared === false) {
        return send(res, 200, { items: [], total: 0, limit: 50, offset: 0, unavailable: true });
      }
      const items = Array.from({ length: 5 }, (_, i) => track(i + 10));
      return send(res, 200, { items, total: items.length, limit: 50, offset: 0 });
    }
    return send(res, 200, { items: PLAYLISTS, total: PLAYLISTS.length, limit: 50, offset: 0 });
  }

  // ── folders (just enough for the UI)
  if (path.startsWith("/folders")) {
    if (!u) return authRequired(res);
    if (path === "/folders" && m === "GET") return send(res, 200, state.folders);
    if (path === "/folders" && m === "POST") {
      const body = await readJson(req);
      const f = { id: `f${state.folders.length + 1}`, name: body.name, created_at: iso(0), tab_count: 0, chiptune_count: 0 };
      state.folders.push(f);
      return send(res, 201, f);
    }
    if (path === "/folders/memberships") return send(res, 200, {});
    const f = path.match(/^\/folders\/([\w-]+)$/);
    if (f) return send(res, 200, { id: f[1], name: "Folder", created_at: iso(0), items: [] });
    return send(res, 200, {});
  }

  return send(res, 404, { detail: "Not Found" });
}

/** Vite plugin: serve the mock under /api in `vite` dev. */
export function mockApiPlugin() {
  return {
    name: "maketabs-mock-api",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (!req.url || !(req.url.startsWith("/api/") || req.url.startsWith("/health"))) return next();
        handle(req, res).catch((err) => {
          console.error("[mock]", err);
          send(res, 500, { detail: "mock_error" });
        });
      });
    },
  };
}

// Standalone: `node dev/mock-api.mjs [port]` — a fake backend for the nginx image.
if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.argv[2] || 8000);
  http
    .createServer((req, res) =>
      handle(req, res).catch((err) => {
        console.error("[mock]", err);
        send(res, 500, { detail: "mock_error" });
      })
    )
    .listen(port, "0.0.0.0", () => console.log(`[mock] MakeTabs API on :${port}`));
}
