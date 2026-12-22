import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import Layout from "../components/Layout";
import SearchBar from "../components/SearchBar";
import TrackCard from "../components/TrackCard";
import PixelSprite from "../components/PixelSprite";
import PianoRollBackdrop from "../components/PianoRollBackdrop";
import PlaylistList from "../components/PlaylistList";
import { SpotifyIcon } from "../components/BrandIcons";
import { PixelHeading, PixelPanel } from "../components/pixel";
import { useSignInPrompt } from "../components/SignInPrompt";
import { SPRITES, type Sprite } from "../lib/sprites";
import { loginHref, rememberSpotifyReturn } from "../lib/safeNext";
import { providerLinkUrl } from "../api/auth";
import { useAuth } from "../hooks/useAuth";
import { useCatalog } from "../hooks/useCatalog";
import { useSignedInHome } from "../hooks/useSignedInHome";
import type { LibraryCardJob, Track } from "../types";

export default function Landing() {
  const { user, isLoading } = useAuth();
  const [searchQuery, setSearchQuery] = useState("");
  const handleSearch = useCallback((q: string) => setSearchQuery(q), []);
  const isSearching = searchQuery.length > 1;

  return (
    <Layout>
      <Hero isSearching={isSearching} isGuest={!isLoading && !user}>
        <SearchBar
          onSearch={handleSearch}
          placeholder={user || isLoading ? "Search a song or artist…" : "Search the tab library…"}
          label={user || isLoading ? "Search songs or artists" : "Search the tab library"}
        />
      </Hero>

      {isLoading ? null : user ? (
        <SignedInHome query={searchQuery} isSearching={isSearching} hasSpotify={user.has_spotify} />
      ) : (
        <GuestHome query={searchQuery} isSearching={isSearching} />
      )}
    </Layout>
  );
}

// ── Hero — search is THE action ────────────────────────────────────────────

function Hero({ isSearching, isGuest, children }: { isSearching: boolean; isGuest: boolean; children: React.ReactNode }) {
  return (
    <div className={`relative ${isSearching ? "mb-6" : "mb-12 pt-4 sm:pt-8"}`}>
      {!isSearching && (
        <>
          <PianoRollBackdrop
            seed={11}
            intensity={0.9}
            className="pointer-events-none absolute -inset-x-4 -top-8 sm:-inset-x-6 bottom-0 -z-10"
          />
          <div
            aria-hidden
            className="pointer-events-none absolute -inset-x-4 -top-8 sm:-inset-x-6 bottom-0 -z-10"
            style={{
              background: "radial-gradient(34rem 18rem at 50% 45%, var(--bg-base) 30%, transparent 100%)",
            }}
          />
        </>
      )}

      <div className="mx-auto max-w-2xl text-center">
        {!isSearching && (
          <>
            <h1 className="pix-rise font-pixel text-base leading-[1.9] text-primary sm:text-xl">
              <span className="text-accent">Guitar tabs</span>
              <br />
              for any song
            </h1>

            <div
              className="pix-rise mt-5 flex items-center justify-center gap-5 text-secondary"
              style={{ ["--rise-delay" as string]: "0.08s" }}
            >
              {/* Staggered so the three do not bob in lockstep. */}
              {[
                { s: SPRITES.notes, c: "text-secondary", d: "0s" },
                { s: SPRITES.pick, c: "text-accent", d: "0.25s" },
                { s: SPRITES.amp, c: "text-secondary", d: "0.5s" },
              ].map(({ s, c, d }, i) => (
                <span key={i} className="pix-bob inline-flex" style={{ ["--bob-delay" as string]: d }}>
                  <PixelSprite sprite={s} className={`h-7 w-7 ${c}`} />
                </span>
              ))}
            </div>

            <p
              className="pix-rise mx-auto mt-4 max-w-md text-sm text-secondary sm:text-base"
              style={{ ["--rise-delay" as string]: "0.14s" }}
            >
              {isGuest
                ? "Play every tab in the library. No account needed."
                : "Pick a song and MakeTabs writes its guitar tab from the recording."}
            </p>
          </>
        )}
        <div className={isSearching ? "" : "pix-rise mt-7"} style={{ ["--rise-delay" as string]: "0.2s" }}>
          {children}
        </div>
      </div>
    </div>
  );
}

// ── Guests: the library, and a way to ask for more ─────────────────────────

function GuestHome({ query, isSearching }: { query: string; isSearching: boolean }) {
  const tabs = useCatalog(isSearching ? query : "", isSearching ? 8 : 1);
  const prompt = useSignInPrompt();

  if (isSearching) {
    const nothing = tabs.data?.items.length === 0;
    return (
      <section className="mx-auto mb-10 max-w-3xl space-y-8" aria-label={`Library results for ${query}`}>
        {nothing ? (
          <div className="py-8 text-center">
            <PixelSprite sprite={SPRITES.magnifier} className="mx-auto mb-4 h-10 w-10 text-accent" />
            <p className="mb-1.5 font-pixel text-[10px] text-primary">Not in the library yet</p>
            <p className="text-sm text-secondary">Nobody has made a tab for “{query}” yet.</p>
          </div>
        ) : (
          <CatalogResults result={tabs} />
        )}
        <RequestCta
          title={nothing ? `Want “${query}”?` : "Not the one you wanted?"}
          body="Sign in and ask for any song on Spotify. Use your email, Google or Spotify. There is no password."
          onRequest={() => prompt.open("generate")}
        />
      </section>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-10">
      <LibraryDoor
        title="Tab library"
        count={tabs.data?.total}
        body="Every tab made so far, with sound, ready to play along."
        cta="Browse all tabs"
      />
      <HowItWorks />
      <RequestCta
        title="Song not in the library?"
        body="Sign in and ask for any song on Spotify. Use your email, Google or Spotify. There is no password."
        href={loginHref("/")}
      />
    </div>
  );
}

function CatalogResults({ result }: { result: ReturnType<typeof useCatalog> }) {
  const items = result.data?.items ?? [];
  const total = result.data?.total ?? 0;
  return (
    <div>
      <PixelHeading title="Tabs" sprite={SPRITES.pick} count={total} />
      {result.isLoading ? (
        <p className="py-6 text-center font-pixel text-[8px] text-secondary">Searching…</p>
      ) : result.isError ? (
        <p className="py-6 text-center text-sm text-secondary">Couldn't search the library. Try again in a moment.</p>
      ) : (
        <ul className="space-y-1">
          {items.map((job) => (
            <li key={job.job_id}>
              <CatalogRow job={job} />
            </li>
          ))}
        </ul>
      )}
      {total > items.length && (
        <p className="mt-2 text-right text-xs text-secondary">
          {total - items.length} more in the{" "}
          <Link to="/tabs" className="font-semibold text-accent hover:underline">
            tab library
          </Link>
        </p>
      )}
    </div>
  );
}

/** A finished tab as a track row — opening it is always allowed. */
function CatalogRow({ job }: { job: LibraryCardJob }) {
  const track = job.track;
  return (
    <Link
      to={`/tab/${job.job_id}`}
      className="group flex items-center gap-3 border border-transparent px-3 py-2.5 transition-colors hover:border-theme hover:bg-card"
    >
      {track?.image_url ? (
        <img src={track.image_url} alt="" className="h-11 w-11 shrink-0 object-cover" />
      ) : (
        <span className="flex h-11 w-11 shrink-0 items-center justify-center bg-card-hover">
          <PixelSprite sprite={SPRITES.pick} className="h-5 w-5 text-accent" />
        </span>
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold text-primary">{track?.title ?? "Unknown"}</span>
        <span className="block truncate text-xs text-secondary">{track?.artist ?? ""}</span>
      </span>
      <span className="flex shrink-0 items-center gap-1.5 border border-accent/60 px-3 py-1.5 font-pixel text-[8px] text-accent transition-colors group-hover:bg-accent group-hover:text-on-accent">
        <PixelSprite sprite={SPRITES.pick} className="h-3.5 w-3.5" />
        Play
      </span>
    </Link>
  );
}

function RequestCta({
  title,
  body,
  href,
  onRequest,
}: {
  title: string;
  body: string;
  /** A link to /login… */
  href?: string;
  /** …or open the shared SignInPrompt. */
  onRequest?: () => void;
}) {
  // Outlined, not filled: search is the page's one main action.
  const cls =
    "flex shrink-0 items-center justify-center gap-2 border border-accent/70 px-4 py-3 font-pixel text-[9px] text-accent transition-colors hover:bg-accent hover:text-on-accent";
  return (
    <PixelPanel className="p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <div className="flex items-center gap-3 sm:flex-1">
          <PixelSprite sprite={SPRITES.amp} className="h-9 w-9 shrink-0 text-accent pix-glow" />
          <div className="min-w-0">
            <h2 className="text-lg font-bold text-primary">{title}</h2>
            <p className="mt-1 text-sm leading-relaxed text-secondary">{body}</p>
          </div>
        </div>
        {href ? (
          <Link to={href} className={cls}>
            Sign in to ask
          </Link>
        ) : (
          <button type="button" onClick={onRequest} className={cls}>
            Sign in to ask
          </button>
        )}
      </div>
    </PixelPanel>
  );
}

// ── Signed in: Spotify search, playlists, your tabs ────────────────────────

function SignedInHome({ query, isSearching, hasSpotify }: { query: string; isSearching: boolean; hasSpotify: boolean }) {
  const home = useSignedInHome({ query, isSearching, hasSpotify });

  const trackList = (list: Track[]) => (
    <div className="mt-3 space-y-1">
      {list.map((track) => (
        <TrackCard
          key={track.spotify_id}
          track={track}
          onGenerateTabs={home.makeTab}
          isLoading={home.loadingTrackId === track.spotify_id}
          tabInfo={home.tabStatuses?.[track.spotify_id]}
        />
      ))}
    </div>
  );

  return (
    <>
      {home.error && (
        <div role="alert" className="mb-4 border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-600 dark:text-red-400">
          {home.error}
        </div>
      )}

      {isSearching ? (
        <section className="mb-10">
          <PixelHeading title={`Results — ${query}`} sprite={SPRITES.magnifier} count={home.results.length} />
          {home.searchLoading ? (
            <p className="py-8 text-center font-pixel text-[8px] text-secondary">Searching…</p>
          ) : home.results.length === 0 ? (
            <p className="py-8 text-center text-sm text-secondary">No songs found</p>
          ) : (
            trackList(home.results)
          )}
        </section>
      ) : (
        <div className="mx-auto max-w-3xl space-y-10">
          <section>
            {hasSpotify ? (
              <>
                <PixelHeading title="Your playlists" sprite={SPRITES.cassette} count={home.playlists.length} />
                {home.playlistsLoading ? (
                  <p className="py-4 font-pixel text-[8px] text-secondary">Loading…</p>
                ) : home.playlists.length === 0 ? (
                  <p className="text-sm text-secondary">No playlists on your Spotify account yet.</p>
                ) : (
                  <PlaylistList playlists={home.playlists} selectedId={home.playlistId} onSelect={home.setPlaylistId} />
                )}
                {home.playlistId && (
                  <div className="mt-6">
                    <PixelHeading
                      title={home.playlistName ?? "Playlist"}
                      sprite={SPRITES.notes}
                      count={home.playlistSongs.length}
                    />
                    {home.playlistTracksLoading ? (
                      <p className="py-4 font-pixel text-[8px] text-secondary">Loading…</p>
                    ) : home.playlistUnavailable ? (
                      <p className="text-sm text-secondary">
                        Spotify only shares the songs of playlists you created or collaborate on, so this one
                        can&apos;t be opened here. Search for its songs above, or copy them into a playlist of
                        your own in Spotify.
                      </p>
                    ) : home.playlistSongs.length === 0 ? (
                      <p className="text-sm text-secondary">This playlist is empty.</p>
                    ) : (
                      trackList(home.playlistSongs)
                    )}
                  </div>
                )}
              </>
            ) : (
              <ConnectSpotifyCard />
            )}
          </section>

          <LibraryDoor
            title="My tabs"
            count={home.myTabCount}
            body="Every tab you ask for is saved here. Sort your favorites into folders."
            cta="Open my tabs"
          />

          <HowItWorks />
        </div>
      )}
    </>
  );
}

/** For accounts without Spotify: search still works (app token); playlists need the link. */
function ConnectSpotifyCard() {
  return (
    <PixelPanel className="p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <div className="flex items-center gap-3 sm:flex-1">
          <PixelSprite sprite={SPRITES.cassette} className="h-9 w-9 shrink-0 text-accent pix-glow" />
          <div className="min-w-0">
            <h2 className="text-lg font-bold text-primary">Bring your playlists</h2>
            <p className="mt-1 text-sm leading-relaxed text-secondary">
              You can already search for any song. Connect Spotify to pick songs from your own playlists too.
            </p>
          </div>
        </div>
        <a
          href={providerLinkUrl("spotify", "/")}
          onClick={() => rememberSpotifyReturn("/", true)}
          className="flex shrink-0 items-center justify-center gap-2 border border-accent/70 px-4 py-3 font-pixel text-[9px] text-accent transition-colors hover:bg-accent hover:text-on-accent"
        >
          <SpotifyIcon className="h-4 w-4" />
          Connect Spotify
        </a>
      </div>
    </PixelPanel>
  );
}

// ── Shared ─────────────────────────────────────────────────────────────────

function HowItWorks() {
  const steps: [string, string, string, Sprite][] = [
    ["01", "Search", "Look up a song by title or artist.", SPRITES.magnifier],
    ["02", "Get the tab", "MakeTabs listens to the recording and writes down the guitar.", SPRITES.pick],
    ["03", "Play along", "Press play and follow the tab on your guitar.", SPRITES.notes],
  ];
  return (
    <section>
      <h2 className="mb-4 text-center font-pixel text-[11px] text-secondary">How it works</h2>
      <div className="grid gap-3 sm:grid-cols-3">
        {steps.map(([n, title, body, sprite]) => (
          <div key={n} className="relative border border-theme bg-card p-4 text-left">
            <span aria-hidden className="absolute left-0 top-0 h-2 w-2 border-l border-t border-accent opacity-60" />
            <div className="mb-2 flex items-center justify-between">
              <PixelSprite sprite={sprite} className="h-6 w-6 text-accent" />
              <span className="font-pixel text-[11px] text-accent opacity-50">{n}</span>
            </div>
            <p className="font-pixel text-[10px] text-primary">{title}</p>
            <p className="mt-2 text-xs leading-relaxed text-secondary">{body}</p>
          </div>
        ))}
      </div>
    </section>
  );
}

/** The way into /tabs: one full-width panel, the same shape as the other panels here. */
function LibraryDoor({ title, body, cta, count }: { title: string; body: string; cta: string; count?: number }) {
  return (
    <Link
      to="/tabs"
      className="group relative block border border-theme bg-card p-5 transition-colors hover:border-accent/50"
    >
      <span aria-hidden className="absolute left-0 top-0 h-2.5 w-2.5 border-l border-t border-accent opacity-70" />
      <span aria-hidden className="absolute bottom-0 right-0 h-2.5 w-2.5 border-b border-r border-accent opacity-70" />
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <div className="flex items-center gap-3 sm:flex-1">
          <PixelSprite sprite={SPRITES.pick} className="h-9 w-9 shrink-0 text-accent pix-glow" />
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <h2 className="text-lg font-bold text-primary">{title}</h2>
              {typeof count === "number" && count > 0 && (
                <span className="border border-theme px-1.5 py-0.5 font-mono text-[10px] text-accent">{count}</span>
              )}
            </div>
            <p className="mt-1 text-sm leading-relaxed text-secondary">{body}</p>
          </div>
        </div>
        <span className="shrink-0 font-pixel text-[9px] text-accent">
          {cta} <span className="inline-block transition-transform group-hover:translate-x-0.5">→</span>
        </span>
      </div>
    </Link>
  );
}
