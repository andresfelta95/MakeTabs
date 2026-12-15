import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Layout from "./Layout";
import FolderBar from "./FolderBar";
import SaveToFolderButton from "./SaveToFolderButton";
import TabCard from "./TabCard";
import ChiptuneCard from "./ChiptuneCard";
import PixelSprite from "./PixelSprite";
import { PixelHeading, type Accent } from "./pixel";
import { useSignInPrompt } from "./SignInPrompt";
import { SPRITES, type Sprite } from "../lib/sprites";
import { loginHref } from "../lib/safeNext";
import { useDebounced } from "../lib/useDebounced";
import { useAuth } from "../hooks/useAuth";
import { useFolder } from "../hooks/useFolders";
import { useCatalogPages } from "../hooks/useCatalog";
import type { FolderItemType, LibraryCardJob } from "../types";

type SortKey = "recent" | "title" | "artist";
type View = "mine" | "all";

interface LibraryViewProps {
  kind: FolderItemType;
  emptySprite: Sprite;
  accent: Accent;
  /** The signed-in user's history (undefined for guests). */
  jobs: LibraryCardJob[] | undefined;
  isLoading: boolean;
}

const LABELS: Record<FolderItemType, { mine: string; all: string; mineHint: string; allHint: string }> = {
  tab: {
    mine: "My Tabs",
    all: "Tab Library",
    mineHint: "Guitar transcriptions you've requested, ready to play along",
    allHint: "Every tab the rig has made — open any one and play along",
  },
  chiptune: {
    mine: "My 16-bit",
    all: "16-bit Library",
    mineHint: "Chiptune remakes you've requested — arcade-cab energy",
    allHint: "Every chiptune the rig has made — press play on any of them",
  },
};

/**
 * Shared library page for /tabs and /16bit.
 *
 * Two sources: "Mine" (your request history, with folders and local
 * filters) and "Everything" (the public catalog, searched server-side and
 * paged). Guests only ever see "Everything"; signed-in users switch with the
 * selector under the heading, and the choice lives in `?view=` so it survives
 * Back and can be linked.
 */
export default function LibraryView({ kind, emptySprite, accent, jobs, isLoading }: LibraryViewProps) {
  const { user, isLoading: authLoading } = useAuth();
  const [params, setParams] = useSearchParams();
  const view: View = !user ? "all" : params.get("view") === "all" ? "all" : "mine";
  const labels = LABELS[kind];

  const setView = (v: View) =>
    setParams(
      (p) => {
        const n = new URLSearchParams(p);
        if (v === "mine") n.delete("view");
        else n.set("view", v);
        return n;
      },
      { replace: true }
    );

  return (
    <Layout>
      <div className="mb-5">
        <PixelHeading
          as="h1"
          title={view === "mine" ? labels.mine : labels.all}
          hint={view === "mine" ? labels.mineHint : labels.allHint}
          sprite={kind === "tab" ? SPRITES.pick : SPRITES.cart}
          accent={accent}
        />
        {user && <ViewSwitch view={view} onChange={setView} accent={accent} />}
      </div>

      {authLoading ? (
        <SkeletonGrid />
      ) : view === "mine" ? (
        <MineView kind={kind} emptySprite={emptySprite} accent={accent} jobs={jobs} isLoading={isLoading} onBrowseAll={() => setView("all")} />
      ) : (
        <CatalogView kind={kind} accent={accent} isGuest={!user} />
      )}
    </Layout>
  );
}

/** "Mine | Everything" — a two-position selector switch on the rig. */
function ViewSwitch({ view, onChange, accent }: { view: View; onChange: (v: View) => void; accent: Accent }) {
  const on = accent === "chip" ? "border-chip bg-chip text-white" : "border-accent bg-accent text-on-accent";
  const off = "border-theme bg-card text-secondary hover:bg-card-hover hover:text-primary";
  return (
    <div role="group" aria-label="Which songs to show" className="inline-flex">
      {(
        [
          ["mine", "Mine"],
          ["all", "Everything"],
        ] as const
      ).map(([v, label], i) => (
        <button
          key={v}
          type="button"
          aria-pressed={view === v}
          onClick={() => onChange(v)}
          className={`border px-3 py-1.5 font-pixel text-[8px] transition-colors ${i > 0 ? "-ml-px" : ""} ${
            view === v ? on : off
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

// ── Mine: your history, folders and local filters (unchanged behaviour) ─────

function MineView({
  kind,
  emptySprite,
  accent,
  jobs,
  isLoading,
  onBrowseAll,
}: LibraryViewProps & { onBrowseAll: () => void }) {
  const [folderId, setFolderId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [artist, setArtist] = useState("");
  const [sort, setSort] = useState<SortKey>("recent");

  const { data: folder, isLoading: folderLoading } = useFolder(folderId, kind);

  // Source list: the whole library, or the selected folder's songs
  const entries: LibraryCardJob[] = useMemo(() => {
    if (folderId) {
      return (folder?.items ?? []).map((item) => ({
        job_id: item.job_id ?? "",
        status: item.job_status ?? "failed",
        current_step: null,
        track: item.track,
      }));
    }
    return jobs ?? [];
  }, [folderId, folder, jobs]);

  const artists = useMemo(() => {
    const names = new Set<string>();
    for (const e of entries) if (e.track?.artist) names.add(e.track.artist);
    return [...names].sort((a, b) => a.localeCompare(b));
  }, [entries]);

  const filtered = useMemo(() => {
    let list = entries;
    if (artist) {
      list = list.filter((e) => e.track?.artist === artist);
    }
    const q = search.trim().toLowerCase();
    if (q) {
      list = list.filter(
        (e) => e.track?.title.toLowerCase().includes(q) || e.track?.artist.toLowerCase().includes(q)
      );
    }
    if (sort === "title") {
      list = [...list].sort((a, b) => (a.track?.title ?? "").localeCompare(b.track?.title ?? ""));
    } else if (sort === "artist") {
      list = [...list].sort(
        (a, b) =>
          (a.track?.artist ?? "").localeCompare(b.track?.artist ?? "") ||
          (a.track?.title ?? "").localeCompare(b.track?.title ?? "")
      );
    }
    // "recent" keeps the source order: history and folder items both arrive newest-first
    return list;
  }, [entries, search, artist, sort]);

  const loading = folderId ? folderLoading : isLoading;
  const libraryEmpty = !isLoading && (!jobs || jobs.length === 0);
  const color = accent === "chip" ? "text-chip" : "text-accent";
  const focusBorder = accent === "chip" ? "focus:border-chip/60" : "focus:border-accent/60";

  // Empty library: point back to the generator, and to everything else
  if (libraryEmpty) {
    return (
      <div className="py-16 text-center">
        <PixelSprite sprite={emptySprite} className={`mx-auto mb-4 h-12 w-12 pix-bob ${color}`} />
        <p className="mb-1.5 font-pixel text-[10px] text-primary">Nothing here yet</p>
        <p className="text-sm text-secondary">
          <Link to="/" className={`font-semibold ${color} hover:underline`}>
            Search a song
          </Link>{" "}
          and generate your first one — or{" "}
          <button type="button" onClick={onBrowseAll} className={`font-semibold ${color} hover:underline`}>
            browse everything
          </button>{" "}
          already made.
        </p>
      </div>
    );
  }

  return (
    <>
      <div className="mb-4">
        <FolderBar
          kind={kind}
          totalCount={jobs?.length ?? 0}
          selectedId={folderId}
          onSelect={(id) => setFolderId(id)}
          accent={accent}
        />
      </div>

      {/* Filter bar */}
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter by title or band…"
          aria-label="Filter songs"
          className={`w-52 border border-theme bg-card px-3 py-1.5 text-sm text-primary placeholder:text-secondary focus:outline-none ${focusBorder}`}
        />
        <select
          value={artist}
          onChange={(e) => setArtist(e.target.value)}
          aria-label="Filter by band"
          className={`border border-theme bg-card px-3 py-1.5 text-sm text-primary focus:outline-none ${focusBorder}`}
        >
          <option value="">All bands</option>
          {artists.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as SortKey)}
          aria-label="Sort songs"
          className={`border border-theme bg-card px-3 py-1.5 text-sm text-primary focus:outline-none ${focusBorder}`}
        >
          <option value="recent">Newest first</option>
          <option value="title">Title A–Z</option>
          <option value="artist">Band A–Z</option>
        </select>
        <span className="ml-auto font-mono text-xs text-secondary">
          {filtered.length} {filtered.length === 1 ? "song" : "songs"}
        </span>
      </div>

      {loading && <SkeletonGrid />}

      {!loading && filtered.length === 0 && (
        <div className="py-14 text-center">
          <p className="mb-1.5 font-pixel text-[10px] text-primary">
            {folderId && entries.length === 0 ? "Folder is empty" : "No songs match"}
          </p>
          <p className="text-sm text-secondary">
            {folderId && entries.length === 0
              ? "Use the bookmark on any song card to save it here."
              : "Try a different filter or clear the search."}
          </p>
        </div>
      )}

      {!loading && filtered.length > 0 && <CardGrid kind={kind} jobs={filtered} />}
    </>
  );
}

// ── Everything: the public catalog ───────────────────────────────────────────

function CatalogView({ kind, accent, isGuest }: { kind: FolderItemType; accent: Accent; isGuest: boolean }) {
  const [input, setInput] = useState("");
  const q = useDebounced(input.trim(), 300);
  const prompt = useSignInPrompt();
  const { data, isLoading, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage, isFetching } =
    useCatalogPages(kind, q);

  const items = useMemo(() => data?.pages.flatMap((p) => p.items) ?? [], [data]);
  const total = data?.pages[0]?.total ?? 0;
  const color = accent === "chip" ? "text-chip" : "text-accent";
  const focusBorder = accent === "chip" ? "focus:border-chip/60" : "focus:border-accent/60";
  const what = kind === "tab" ? "tab" : "16-bit remake";

  return (
    <>
      {isGuest && (
        <div className="relative mb-5 flex flex-wrap items-center gap-3 border border-theme bg-card px-4 py-3">
          <span aria-hidden className={`absolute left-0 top-0 h-2 w-2 border-l border-t ${accent === "chip" ? "border-chip" : "border-accent"} opacity-70`} />
          <PixelSprite sprite={SPRITES.amp} className={`h-6 w-6 shrink-0 ${color}`} />
          <p className="min-w-0 flex-1 text-sm text-secondary">
            <span className="font-semibold text-primary">Browsing as a guest.</span> Play anything here.
            Sign in to request new songs and keep folders.
          </p>
          <Link
            to={loginHref()}
            className="border border-accent bg-accent px-3 py-2 font-pixel text-[8px] text-on-accent transition hover:brightness-110"
          >
            Sign in
          </Link>
        </div>
      )}

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="relative">
          <input
            type="search"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Search title or band…"
            aria-label={`Search the ${kind === "tab" ? "tab" : "16-bit"} library`}
            className={`w-64 max-w-full border border-theme bg-card px-3 py-1.5 text-sm text-primary placeholder:text-secondary focus:outline-none ${focusBorder}`}
          />
        </div>
        {isFetching && !isFetchingNextPage && (
          <span className="font-mono text-xs text-secondary" aria-hidden>
            …
          </span>
        )}
        <span className="ml-auto font-mono text-xs text-secondary" aria-live="polite">
          {data ? `${total} ${total === 1 ? "song" : "songs"}` : ""}
        </span>
      </div>

      {isLoading && <SkeletonGrid />}

      {isError && !data && (
        <div className="py-14 text-center" role="alert">
          <p className="mb-1.5 font-pixel text-[10px] text-primary">Couldn't load the library</p>
          <button type="button" onClick={() => void refetch()} className={`text-sm font-semibold ${color} hover:underline`}>
            Try again
          </button>
        </div>
      )}

      {data && items.length === 0 && (
        <div className="py-14 text-center">
          <PixelSprite sprite={SPRITES.magnifier} className={`mx-auto mb-4 h-10 w-10 ${color}`} />
          <p className="mb-1.5 font-pixel text-[10px] text-primary">{q ? "Not in the library yet" : "The library is empty"}</p>
          <p className="text-sm text-secondary">
            {isGuest ? (
              <>
                Nobody has made {q ? `a ${what} of “${q}”` : `a ${what}`} yet.{" "}
                <button type="button" onClick={() => prompt.open("generate")} className={`font-semibold ${color} hover:underline`}>
                  Sign in to request it
                </button>
                .
              </>
            ) : (
              <>
                <Link to="/" className={`font-semibold ${color} hover:underline`}>
                  Search Spotify on Home
                </Link>{" "}
                and make {q ? "it" : "the first one"}.
              </>
            )}
          </p>
        </div>
      )}

      {items.length > 0 && (
        <>
          <CardGrid kind={kind} jobs={items} />
          {hasNextPage && (
            <div className="mt-8 flex justify-center">
              <button
                type="button"
                onClick={() => void fetchNextPage()}
                disabled={isFetchingNextPage}
                className={`border px-4 py-2.5 font-pixel text-[8px] transition-colors disabled:opacity-50 ${
                  accent === "chip"
                    ? "border-chip/60 text-chip hover:bg-chip hover:text-white"
                    : "border-accent/60 text-accent hover:bg-accent hover:text-on-accent"
                }`}
              >
                {isFetchingNextPage ? "Loading…" : `Load more · ${total - items.length} left`}
              </button>
            </div>
          )}
        </>
      )}
    </>
  );
}

function CardGrid({ kind, jobs }: { kind: FolderItemType; jobs: LibraryCardJob[] }) {
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
      {jobs.map((job) => {
        const save = job.track ? <SaveToFolderButton spotifyId={job.track.spotify_id} itemType={kind} /> : undefined;
        const key = job.job_id || job.track?.spotify_id;
        return kind === "tab" ? (
          <TabCard key={key} job={job} topLeftAction={save} />
        ) : (
          <ChiptuneCard key={key} job={job} topLeftAction={save} />
        );
      })}
    </div>
  );
}

function SkeletonGrid() {
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
      {[...Array(5)].map((_, i) => (
        <div key={i} className="aspect-[3/4] animate-pulse border border-theme bg-card" />
      ))}
    </div>
  );
}
