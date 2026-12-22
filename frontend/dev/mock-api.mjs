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
// Tabs: tab-0 … tab-45 are finished; tab-chords comes from a chord sheet;
// tab-failed, tab-noguitar and tab-old (one guitar, first data format) are what
// they say. Asking for a new song starts tab-new, which takes 4 s per step.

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
  // Strummed: chord shapes, low string first.
  const chord = (frets) => ({
    notes: [0, 4, 6, 10, 12].flatMap((beat) =>
      frets.flatMap((fret, i) => (fret < 0 ? [] : [{ string: i + 1, fret, beat, duration: 3 }]))
    ),
  });
  const Am = [-1, 0, 2, 2, 1, 0];
  const F = [1, 3, 3, 2, 1, 1];
  const C = [-1, 3, 2, 0, 1, 0];
  const G = [3, 2, 0, 0, 0, 3];
  const verse = [riff(5), riff(7), riff(5), riff(3)];
  const chorus = [chord(Am), chord(F), chord(C), chord(G)];
  return {
    tuning: ["E", "A", "D", "G", "B", "E"],
    bpm: 112,
    guitars: [
      {
        name: "Guitar 1",
        sections: [
          { name: "Intro", lyrics_section: 0, measures: [riff(0), riff(2), riff(3), riff(0)] },
          { name: "Verse", lyrics_section: 1, measures: [...verse, ...verse] },
          { name: "Chorus", lyrics_section: 2, measures: [...chorus, ...chorus] },
          { name: "Solo", measures: [riff(9), riff(12), riff(10), { notes: [] }, riff(9)] },
        ],
      },
      { name: "Guitar 2", sections: [{ name: "Intro", measures: [chord(Am), chord(G), riff(7), riff(9)] }] },
    ],
    lyrics_sections: [
      { name: "Intro", text: "(instrumental)" },
      { name: "Verse 1", text: "Lights on the water\nhum like a radio" },
      { name: "Chorus", text: "Carry the signal home" },
    ],
  };
}

/** Made from a chord sheet: bass and drums under it, and the sheet itself. */
function chordTab() {
  const beat = 60 / 112;
  const beats = Array.from({ length: 64 }, (_, i) => i);
  return {
    ...tabData(),
    accompaniment: [
      { kind: "bass", name: "Bass", notes: beats.map((i) => ({ t: i * beat, p: [33, 29, 36, 31][(i >> 2) % 4], d: beat * 0.9 })) },
      { kind: "drums", name: "Drums", notes: beats.map((i) => ({ t: i * beat, p: i % 2 ? 38 : 36, d: 0.1 })) },
    ],
    source_info: { name: "La Cuerda", url: "https://example.com/chords", version: 2, transpose: -2, confidence: 0.9 },
    chord_sheet: [
      { name: "Intro", items: [{ kind: "tab", rows: ["e|-----0-----|", "B|---1---1---|", "G|-2-------2-|"] }] },
      {
        name: "Verse",
        items: [
          { kind: "line", chords: "Am        F", lyric: "Lights on the water" },
          { kind: "line", chords: "C         G", lyric: "hum like a radio" },
        ],
      },
    ],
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

const job = (id, i, more) => ({ ...TAB_JOBS[i], job_id: id, track: track(i), ...more });
const SPECIAL_JOBS = {
  "tab-chords": job("tab-chords", 7, { source: "lacuerda", tab_data: chordTab() }),
  "tab-failed": job("tab-failed", 8, { status: "failed", current_step: "separating", has_guitar: null, tab_data: null, error: "Out of memory while separating" }),
  "tab-noguitar": job("tab-noguitar", 9, { has_guitar: false, tab_data: null }),
  "tab-old": job("tab-old", 12, { tab_data: { tuning: ["D", "A", "D", "G", "B", "E"], bpm: 96, sections: tabData().guitars[0].sections } }),
};
const NEW_STEPS = [null, "downloading", "separating", "detecting", "transcribing", "building"];
function newJob() {
  if (!state.newTab) return null;
  const at = Math.floor((Date.now() - state.newTab) / 4000);
  const base = { job_id: "tab-new", track: track(47) };
  if (at >= NEW_STEPS.length) return { ...TAB_JOBS[1], ...base };
  return { ...TAB_JOBS[1], ...base, status: at ? "processing" : "pending", current_step: NEW_STEPS[at], has_guitar: null, tab_data: null };
}
const findJob = (id) => (id === "tab-new" ? newJob() : (SPECIAL_JOBS[id] ?? TAB_JOBS.find((j) => j.job_id === id)));

const state = {
  /** When tab-new was asked for. */
  newTab: 0,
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

const folderOut = (f) => ({ id: f.id, name: f.name, created_at: f.created_at, tab_count: f.songs.length });
const folderItem = (spotifyId) => {
  const job = TAB_JOBS.find((j) => j.track.spotify_id === spotifyId);
  return { id: `item-${spotifyId}`, item_type: "tab", added_at: iso(0), track: job.track, job_id: job.job_id, job_status: job.status };
};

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

  // ── tabs
  if (path === "/tabs/statuses") {
    const ids = (url.searchParams.get("ids") || "").split(",");
    const out = {};
    for (const j of TAB_JOBS) if (ids.includes(j.track.spotify_id)) out[j.track.spotify_id] = { status: j.status, job_id: j.job_id };
    return send(res, 200, out);
  }
  if (path === "/tabs/history") return u ? send(res, 200, [newJob(), ...TAB_JOBS.slice(0, 4), SPECIAL_JOBS["tab-chords"], SPECIAL_JOBS["tab-failed"]].filter(Boolean)) : authRequired(res);
  if (path === "/tabs/generate" && m === "POST") {
    if (!u) return authRequired(res);
    const body = await readJson(req);
    const made = !body.force && TAB_JOBS.find((j) => j.track.spotify_id === body.spotify_track_id);
    if (made) return send(res, 200, made);
    state.newTab = Date.now();
    return send(res, 200, newJob());
  }
  const audio = path.match(/^\/tabs\/([\w-]+)\/audio$/);
  if (audio) {
    if (audio[1] === "tab-old") return send(res, 404, { detail: "Audio not found" });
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
    const job = findJob(tab[1]);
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

  // ── folders
  if (path.startsWith("/folders")) {
    if (!u) return authRequired(res);
    if (path === "/folders" && m === "GET") return send(res, 200, state.folders.map(folderOut));
    if (path === "/folders" && m === "POST") {
      const body = await readJson(req);
      if (state.folders.some((x) => x.name === body.name)) return send(res, 409, { detail: "Folder already exists" });
      const f = { id: `f${Date.now()}`, name: body.name, created_at: iso(0), songs: [] };
      state.folders.push(f);
      return send(res, 200, folderOut(f));
    }
    if (path === "/folders/memberships") {
      const out = {};
      for (const f of state.folders) for (const id of f.songs) (out[id] ??= []).push(f.id);
      return send(res, 200, out);
    }
    const one = path.match(/^\/folders\/([\w-]+)(\/items)?$/);
    const f = one && state.folders.find((x) => x.id === one[1]);
    if (!f) return send(res, 404, { detail: "Folder not found" });
    if (one[2] && m === "POST") {
      const { spotify_track_id: id } = await readJson(req);
      if (!f.songs.includes(id)) f.songs.unshift(id);
      return send(res, 200, folderItem(id));
    }
    if (one[2] && m === "DELETE") {
      f.songs = f.songs.filter((id) => id !== url.searchParams.get("spotify_track_id"));
      return send(res, 204);
    }
    if (m === "PATCH") {
      f.name = (await readJson(req)).name;
      return send(res, 200, folderOut(f));
    }
    if (m === "DELETE") {
      state.folders = state.folders.filter((x) => x !== f);
      return send(res, 204);
    }
    return send(res, 200, { id: f.id, name: f.name, created_at: f.created_at, items: f.songs.map(folderItem) });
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
