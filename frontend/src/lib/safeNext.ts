/**
 * Where to send someone after they sign in.
 *
 * `next` arrives in the URL, so it is attacker-controlled: only same-origin,
 * relative paths are accepted. Anything else — absolute URLs, protocol-relative
 * `//evil.com`, backslash tricks (`/\evil.com`, which some browsers normalise to
 * `//`), control characters, `javascript:` — falls back to `/`. Auth plumbing
 * pages are refused too, so a sign-in can't loop back into itself.
 */
const AUTH_PATHS = ["/login", "/callback", "/auth/"];

export function safeNext(raw: string | null | undefined, fallback = "/"): string {
  if (!raw) return fallback;
  if (raw.length > 2048) return fallback;
  if (!raw.startsWith("/") || raw.startsWith("//")) return fallback;
  // Backslashes and control/whitespace characters have no business in a path
  // we generated, and are the usual ingredients of a parser-confusion bypass.
  // eslint-disable-next-line no-control-regex
  if (/[\\\u0000-\u001f\u007f\s]/.test(raw)) return fallback;

  let url: URL;
  try {
    url = new URL(raw, window.location.origin);
  } catch {
    return fallback;
  }
  if (url.origin !== window.location.origin) return fallback;
  // Dot segments can normalise into a protocol-relative path: "/..//evil.com"
  // → "//evil.com". Judge the normalised result, not just the input.
  if (url.pathname.startsWith("//")) return fallback;
  if (AUTH_PATHS.some((p) => url.pathname === p || url.pathname.startsWith(p.endsWith("/") ? p : `${p}/`))) {
    return fallback;
  }
  return `${url.pathname}${url.search}${url.hash}`;
}

/** `/login?next=…` for the page the visitor is on now. */
export function loginHref(next?: string): string {
  const target = safeNext(next ?? currentPath(), "/");
  return target === "/" ? "/login" : `/login?next=${encodeURIComponent(target)}`;
}

export function currentPath(): string {
  const { pathname, search, hash } = window.location;
  return `${pathname}${search}${hash}`;
}

/**
 * The Spotify flow lands on `/callback`, which POSTs to `/auth/exchange` and
 * only gets a `MeOut` back — the server-side `next` never reaches the SPA. So
 * remember where to go in sessionStorage before leaving for Spotify.
 */
const SPOTIFY_NEXT_KEY = "mt_spotify_next";
const SPOTIFY_LINK_KEY = "mt_spotify_link";

export function rememberSpotifyReturn(next: string, linking: boolean): void {
  try {
    sessionStorage.setItem(SPOTIFY_NEXT_KEY, safeNext(next));
    if (linking) sessionStorage.setItem(SPOTIFY_LINK_KEY, "1");
    else sessionStorage.removeItem(SPOTIFY_LINK_KEY);
  } catch {
    // storage disabled — we'll just land on "/"
  }
}

export function takeSpotifyReturn(): { next: string; linking: boolean } {
  try {
    const next = safeNext(sessionStorage.getItem(SPOTIFY_NEXT_KEY));
    const linking = sessionStorage.getItem(SPOTIFY_LINK_KEY) === "1";
    sessionStorage.removeItem(SPOTIFY_NEXT_KEY);
    sessionStorage.removeItem(SPOTIFY_LINK_KEY);
    return { next, linking };
  } catch {
    return { next: "/", linking: false };
  }
}
