import { useCallback, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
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
import { errorStatus } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useCatalog } from "../hooks/useCatalog";
import {
  useChiptuneHistory,
  useGenerateChiptune,
  useGenerateTabs,
  usePlaylists,
  usePlaylistTracks,
  useSearchTracks,
  useTabHistory,
  useTrackTabStatuses,
} from "../hooks/useSpotify";
import type { FolderItemType, LibraryCardJob, Track } from "../types";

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
          placeholder={user || isLoading ? "Search songs, artists…" : "Search the library — songs, artists…"}
          label={user || isLoading ? "Search songs or artists" : "Search the library"}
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
              Any song →<br />
              <span className="text-accent">guitar tabs</span>
              <span className="text-secondary"> & </span>
              <span className="text-chip">16-bit</span>
            </h1>

            <div
              className="pix-rise mt-5 flex items-center justify-center gap-5 text-secondary"
              style={{ ["--rise-delay" as string]: "0.08s" }}
            >
              {/* Staggered so the three do not bob in lockstep. */}
              {[
                { s: SPRITES.pick, c: "text-accent", d: "0s" },
                { s: SPRITES.soundchip, c: "text-secondary", d: "0.25s" },
                { s: SPRITES.cart, c: "text-chip", d: "0.5s" },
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
                ? "Play every tab and chiptune the rig has already made — no account needed."
                : "Search a track, pick a format, and the rig does the rest."}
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

// ── Guests: the catalog, and a way to ask for more ─────────────────────────

function GuestHome({ query, isSearching }: { query: string; isSearching: boolean }) {
  const tabs = useCatalog("tab", isSearching ? query : "", isSearching ? 8 : 1);
  const chips = useCatalog("chiptune", isSearching ? query : "", isSearching ? 8 : 1);
  const prompt = useSignInPrompt();

  if (isSearching) {
    const nothing =
      tabs.data && chips.data && tabs.data.items.length === 0 && chips.data.items.length === 0;
    return (
      <section className="mb-10 space-y-8" aria-label={`Library results for ${query}`}>
        {nothing ? (
          <div className="py-8 text-center">
            <PixelSprite sprite={SPRITES.magnifier} className="mx-auto mb-4 h-10 w-10 text-accent" />
            <p className="mb-1.5 font-pixel text-[10px] text-primary">Not in the library yet</p>
            <p className="text-sm text-secondary">Nobody has made “{query}” yet — an account can request it.</p>
          </div>
        ) : (
          <div className="grid gap-8 md:grid-cols-2">
            <CatalogResults kind="tab" query={query} result={tabs} />
            <CatalogResults kind="chiptune" query={query} result={chips} />
          </div>
        )}
        <RequestCta
          title={nothing ? `Want “${query}”?` : "Not the one you wanted?"}
          body="Sign in to request any song on Spotify as tabs or a 16-bit remake. Email, Google or Spotify — no password."
          onRequest={() => prompt.open("generate")}
        />
      </section>
    );
  }

  return (
    <>
      <section className="mx-auto mb-10 max-w-3xl">
        <RequestCta
          title="Request any song"
          body="Guests can play everything below. Sign in — email, Google or Spotify, no password — to turn any song on Spotify into tabs or a 16-bit remake."
          href={loginHref("/")}
        />
      </section>
      <HowItWorks />
      <section className="mx-auto grid max-w-3xl gap-4 sm:grid-cols-2">
        <FormatCard
          to="/tabs"
          sprite={SPRITES.pick}
          title="Guitar Tabs"
          accent="accent"
          count={tabs.data?.total}
          body="Songs transcribed into playable guitar tabs with synced audio."
          cta="Browse Tabs"
        />
        <FormatCard
          to="/16bit"
          sprite={SPRITES.cart}
          title="16-bit"
          accent="chip"
          count={chips.data?.total}
          body="Songs transcribed from the recording into chiptunes — square melody, sawtooth harmony, triangle bass, in the song's own timing."
          cta="Browse 16-bit"
        />
      </section>
    </>
  );
}

function CatalogResults({
  kind,
  query,
  result,
}: {
  kind: FolderItemType;
  query: string;
  result: ReturnType<typeof useCatalog>;
}) {
  const accent = kind === "tab" ? "accent" : "chip";
  const items = result.data?.items ?? [];
  const total = result.data?.total ?? 0;
  const libraryPath = kind === "tab" ? "/tabs" : "/16bit";
  return (
    <div>
      <PixelHeading
        title={kind === "tab" ? "Tabs" : "16-bit"}
        sprite={kind === "tab" ? SPRITES.pick : SPRITES.cart}
        accent={accent}
        count={total}
      />
      {result.isLoading ? (
        <p className="py-6 text-center font-pixel text-[8px] text-secondary">Searching…</p>
      ) : items.length === 0 ? (
        <p className="py-6 text-center text-sm text-secondary">
          No {kind === "tab" ? "tabs" : "16-bit remakes"} match “{query}”.
        </p>
      ) : (
        <ul className="space-y-1">
          {items.map((job) => (
            <li key={job.job_id}>
              <CatalogRow job={job} kind={kind} />
            </li>
          ))}
        </ul>
      )}
      {total > items.length && (
        <p className="mt-2 text-right text-xs text-secondary">
          {total - items.length} more in the{" "}
          <Link to={libraryPath} className={`font-semibold ${kind === "tab" ? "text-accent" : "text-chip"} hover:underline`}>
            {kind === "tab" ? "Tab" : "16-bit"} library
          </Link>
        </p>
      )}
    </div>
  );
}

/** A finished catalog item as a track row — opening it is always allowed. */
function CatalogRow({ job, kind }: { job: LibraryCardJob; kind: FolderItemType }) {
  const track = job.track;
  const href = kind === "tab" ? `/tab/${job.job_id}` : `/chiptune/${job.job_id}`;
  const btn =
    kind === "tab"
      ? "border-accent/60 text-accent group-hover:bg-accent group-hover:text-on-accent"
      : "border-chip/60 text-chip group-hover:bg-chip group-hover:text-white";
  return (
    <Link
      to={href}
      className="group flex items-center gap-3 border border-transparent px-3 py-2.5 transition-colors hover:border-theme hover:bg-card"
    >
      {track?.image_url ? (
        <img
          src={track.image_url}
          alt=""
          className={`h-11 w-11 shrink-0 object-cover ${kind === "chiptune" ? "pixelated saturate-[0.6]" : ""}`}
        />
      ) : (
        <span className="flex h-11 w-11 shrink-0 items-center justify-center bg-card-hover">
          <PixelSprite sprite={kind === "tab" ? SPRITES.pick : SPRITES.cart} className={`h-5 w-5 ${kind === "tab" ? "text-accent" : "text-chip"}`} />
        </span>
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold text-primary">{track?.title ?? "Unknown"}</span>
        <span className="block truncate text-xs text-secondary">{track?.artist ?? ""}</span>
      </span>
      <span className={`flex shrink-0 items-center gap-1.5 border px-3 py-1.5 font-pixel text-[8px] transition-colors ${btn}`}>
        <PixelSprite sprite={kind === "tab" ? SPRITES.pick : SPRITES.cart} className="h-3.5 w-3.5" />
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
  const cls =
    "flex shrink-0 items-center justify-center gap-2 border border-accent bg-accent px-4 py-3 font-pixel text-[9px] text-on-accent transition hover:brightness-110";
  return (
    <PixelPanel className="p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
        <div className="flex items-center gap-3 sm:flex-1">
          <PixelSprite sprite={SPRITES.soundchip} className="h-9 w-9 shrink-0 text-accent pix-glow" />
          <div className="min-w-0">
            <h2 className="text-lg font-bold text-primary">{title}</h2>
            <p className="mt-1 text-sm leading-relaxed text-secondary">{body}</p>
          </div>
        </div>
        {href ? (
          <Link to={href} className={cls}>
            Sign in to request
          </Link>
        ) : (
          <button type="button" onClick={onRequest} className={cls}>
            Sign in to request
          </button>
        )}
      </div>
    </PixelPanel>
  );
}

// ── Signed in: Spotify search, playlists, your libraries ───────────────────

function SignedInHome({ query, isSearching, hasSpotify }: { query: string; isSearching: boolean; hasSpotify: boolean }) {
  const navigate = useNavigate();
  const [loadingTrackId, setLoadingTrackId] = useState<string | null>(null);
  const [chiptuneLoadingId, setChiptuneLoadingId] = useState<string | null>(null);
  const [genError, setGenError] = useState<string | null>(null);
  const [playlistId, setPlaylistId] = useState<string | null>(null);

  const { data: searchResults } = useSearchTracks(query);
  const { data: history } = useTabHistory();
  const { data: chiptuneHistory } = useChiptuneHistory();
  const { data: playlists, isLoading: playlistsLoading } = usePlaylists(50, 0, hasSpotify);
  const { data: playlistTracks, isLoading: playlistTracksLoading } = usePlaylistTracks(
    hasSpotify ? playlistId : null,
    50
  );
  const generateTabs = useGenerateTabs();
  const generateChiptune = useGenerateChiptune();

  const tracks = searchResults?.items ?? [];
  const listTracks = playlistTracks?.items ?? [];
  const visible: Track[] = isSearching ? tracks : listTracks;
  const { data: tabStatuses } = useTrackTabStatuses(visible.map((t) => t.spotify_id));

  // 401 / 403 open the SignInPrompt from the axios interceptor; anything else
  // is worth a line on the page.
  const report = (what: string, err: unknown) => {
    const status = errorStatus(err);
    if (status === 401 || status === 403) return;
    setGenError(`${what} error: ${err instanceof Error ? err.message : "Unknown error"}`);
  };

  const handleGenerateTabs = async (spotifyId: string) => {
    setLoadingTrackId(spotifyId);
    setGenError(null);
    try {
      const job = await generateTabs.mutateAsync(spotifyId);
      navigate(`/tab/${job.job_id}`);
    } catch (err) {
      report("Tab", err);
    } finally {
      setLoadingTrackId(null);
    }
  };

  const handleGenerateChiptune = async (spotifyId: string) => {
    setChiptuneLoadingId(spotifyId);
    setGenError(null);
    try {
      const job = await generateChiptune.mutateAsync(spotifyId);
      navigate(`/chiptune/${job.job_id}`);
    } catch (err) {
      report("Chiptune", err);
    } finally {
      setChiptuneLoadingId(null);
    }
  };

  const trackList = (list: Track[]) => (
    <div className="mt-3 space-y-1">
      {list.map((track) => (
        <TrackCard
          key={track.spotify_id}
          track={track}
          onGenerateTabs={handleGenerateTabs}
          onGenerateChiptune={handleGenerateChiptune}
          isLoading={loadingTrackId === track.spotify_id}
          chiptuneLoading={chiptuneLoadingId === track.spotify_id}
          tabInfo={tabStatuses?.[track.spotify_id]}
        />
      ))}
    </div>
  );

  const selectedPlaylist = playlists?.items.find((p) => p.id === playlistId);

  return (
    <>
      {genError && (
        <div role="alert" className="mb-4 border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-600 dark:text-red-400">
          {genError}
        </div>
      )}

      {isSearching ? (
        <section className="mb-10">
          <PixelHeading title={`Results — ${query}`} sprite={SPRITES.magnifier} count={tracks.length} />
          {tracks.length === 0 ? (
            <p className="py-8 text-center text-sm text-secondary">No songs found</p>
          ) : (
            trackList(tracks)
          )}
        </section>
      ) : (
        <>
          <section className="mx-auto mb-10 max-w-3xl">
            {hasSpotify ? (
              <>
                <PixelHeading title="Your playlists" sprite={SPRITES.cassette} count={playlists?.items.length} />
                {playlistsLoading ? (
                  <p className="py-4 font-pixel text-[8px] text-secondary">Loading…</p>
                ) : !playlists || playlists.items.length === 0 ? (
                  <p className="text-sm text-secondary">No playlists on your Spotify account yet.</p>
                ) : (
                  <PlaylistList playlists={playlists.items} selectedId={playlistId} onSelect={setPlaylistId} />
                )}
                {playlistId && (
                  <div className="mt-6">
                    <PixelHeading
                      title={selectedPlaylist?.name ?? "Playlist"}
                      sprite={SPRITES.notes}
                      count={listTracks.length}
                    />
                    {playlistTracksLoading ? (
                      <p className="py-4 font-pixel text-[8px] text-secondary">Loading…</p>
                    ) : playlistTracks?.unavailable ? (
                      <p className="text-sm text-secondary">
                        Spotify only shares the songs of playlists you created or collaborate on, so this one
                        can&apos;t be opened here. Search for its songs above, or copy them into a playlist of
                        your own in Spotify.
                      </p>
                    ) : listTracks.length === 0 ? (
                      <p className="text-sm text-secondary">This playlist is empty.</p>
                    ) : (
                      trackList(listTracks)
                    )}
                  </div>
                )}
              </>
            ) : (
              <ConnectSpotifyCard />
            )}
          </section>

          <HowItWorks />

          {/* The two formats — doors into the libraries */}
          <section className="mx-auto grid max-w-3xl gap-4 sm:grid-cols-2">
            <FormatCard
              to="/tabs"
              sprite={SPRITES.pick}
              title="Guitar Tabs"
              accent="accent"
              count={history?.length}
              body="Songs transcribed into playable guitar tabs with synced audio. Your whole collection, with filters and personal folders."
              cta="Open my Tabs"
            />
            <FormatCard
              to="/16bit"
              sprite={SPRITES.cart}
              title="16-bit"
              accent="chip"
              count={chiptuneHistory?.length}
              body="Every song transcribed from the recording into a chiptune — square melody, sawtooth harmony, triangle bass, in the song's own timing. Arcade-cab energy, on demand."
              cta="Open my 16-bit"
            />
          </section>

          <p className="mt-10 text-center text-xs text-secondary">
            Everything you generate is saved to your libraries automatically — organize favorites into folders
            from the <span className="font-semibold text-accent">Tabs</span> and{" "}
            <span className="font-semibold text-chip">16-bit</span> pages.
          </p>
        </>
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
              Search works for any song already. Connect Spotify to pick straight from your own playlists.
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
    ["01", "Search", "Find any song on Spotify — title or artist.", SPRITES.magnifier],
    ["02", "Pick a format", "Tabs transcribes the guitar. 16-bit remakes it as a chiptune.", SPRITES.soundchip],
    ["03", "Play along", "Follow the tab with synced playback, or vibe to the 16-bit mix.", SPRITES.notes],
  ];
  return (
    <section className="mx-auto mb-10 max-w-3xl">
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

function FormatCard({
  to,
  sprite,
  title,
  body,
  cta,
  count,
  accent,
}: {
  to: string;
  sprite: Sprite;
  title: string;
  body: string;
  cta: string;
  count?: number;
  accent: "accent" | "chip";
}) {
  const color = accent === "chip" ? "text-chip" : "text-accent";
  const border = accent === "chip" ? "hover:border-chip/50" : "hover:border-accent/50";
  const bracket = accent === "chip" ? "border-chip" : "border-accent";
  const glow = accent === "chip" ? "pix-glow-chip" : "pix-glow";

  return (
    <Link to={to} className={`group relative border border-theme bg-card p-5 transition-colors ${border}`}>
      <span aria-hidden className={`absolute left-0 top-0 h-2.5 w-2.5 border-l border-t ${bracket} opacity-70`} />
      <span aria-hidden className={`absolute bottom-0 right-0 h-2.5 w-2.5 border-b border-r ${bracket} opacity-70`} />
      <div className="flex items-center gap-3">
        <PixelSprite sprite={sprite} className={`h-8 w-8 shrink-0 ${color} ${glow}`} />
        <h3 className={`font-pixel text-[12px] ${color}`}>{title}</h3>
        {typeof count === "number" && count > 0 && (
          <span className={`ml-auto border border-theme px-1.5 py-0.5 font-mono text-[10px] ${color}`}>{count}</span>
        )}
      </div>
      <p className="mt-3 text-sm leading-relaxed text-secondary">{body}</p>
      <p className={`mt-3 font-pixel text-[9px] ${color}`}>
        {cta} <span className="inline-block transition-transform group-hover:translate-x-0.5">→</span>
      </p>
    </Link>
  );
}
