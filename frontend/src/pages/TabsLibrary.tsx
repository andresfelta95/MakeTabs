import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import Layout from "../components/Layout";
import FolderBar from "../components/FolderBar";
import SaveToFolderButton from "../components/SaveToFolderButton";
import TabCard from "../components/TabCard";
import PixelSprite from "../components/PixelSprite";
import { PixelHeading } from "../components/pixel";
import { useSignInPrompt } from "../components/SignInPrompt";
import { SPRITES } from "../lib/sprites";
import { loginHref } from "../lib/safeNext";
import { useDebounced } from "../lib/useDebounced";
import { useAuth } from "../hooks/useAuth";
import { useCatalogPages } from "../hooks/useCatalog";
import { useMyTabs, type SortKey } from "../hooks/useMyTabs";
import type { LibraryCardJob } from "../types";

type View = "mine" | "all";

const INPUT =
  "border border-theme bg-card px-3 py-1.5 text-sm text-primary placeholder:text-secondary focus:border-accent/60 focus:outline-none";

/**
 * `/tabs` — the library.
 *
 * Two sources: "Mine" (your request history, with folders and local
 * filters) and "Everything" (the public catalog, searched server-side and
 * paged). Guests only ever see "Everything"; signed-in users switch with the
 * selector under the heading, and the choice lives in `?view=` so it survives
 * Back and can be linked.
 */
export default function TabsLibrary() {
  const { user, isLoading: authLoading } = useAuth();
  const [params, setParams] = useSearchParams();
  const view: View = !user ? "all" : params.get("view") === "all" ? "all" : "mine";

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
          title={view === "mine" ? "My tabs" : "Tab library"}
          hint={
            view === "mine"
              ? "The tabs you asked for, ready to play along"
              : "Every tab made so far. Open one and play along"
          }
          sprite={SPRITES.pick}
        />
        {user && <ViewSwitch view={view} onChange={setView} />}
      </div>

      {authLoading ? (
        <SkeletonGrid />
      ) : view === "mine" ? (
        <MineView onBrowseAll={() => setView("all")} />
      ) : (
        <CatalogView isGuest={!user} />
      )}
    </Layout>
  );
}

/** "Mine | Everything" — a two-position selector switch on the rig. */
function ViewSwitch({ view, onChange }: { view: View; onChange: (v: View) => void }) {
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
            view === v
              ? "border-accent bg-accent text-on-accent"
              : "border-theme bg-card text-secondary hover:bg-card-hover hover:text-primary"
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

// ── Mine: your history, folders and local filters ───────────────────────────

function MineView({ onBrowseAll }: { onBrowseAll: () => void }) {
  const mine = useMyTabs();

  // Empty library: point back to search, and to everything else
  if (mine.libraryEmpty) {
    return (
      <div className="py-16 text-center">
        <PixelSprite sprite={SPRITES.pick} className="mx-auto mb-4 h-12 w-12 text-accent pix-bob" />
        <p className="mb-1.5 font-pixel text-[10px] text-primary">Nothing here yet</p>
        <p className="text-sm text-secondary">
          <Link to="/" className="font-semibold text-accent hover:underline">
            Search a song
          </Link>{" "}
          to get your first tab, or{" "}
          <button type="button" onClick={onBrowseAll} className="font-semibold text-accent hover:underline">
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
        <FolderBar totalCount={mine.total} selectedId={mine.folderId} onSelect={mine.setFolderId} />
      </div>

      {/* Filter bar */}
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <input
          value={mine.search}
          onChange={(e) => mine.setSearch(e.target.value)}
          placeholder="Filter by title or band…"
          aria-label="Filter songs"
          className={`w-52 ${INPUT}`}
        />
        <select
          value={mine.artist}
          onChange={(e) => mine.setArtist(e.target.value)}
          aria-label="Filter by band"
          className={INPUT}
        >
          <option value="">All bands</option>
          {mine.artists.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <select
          value={mine.sort}
          onChange={(e) => mine.setSort(e.target.value as SortKey)}
          aria-label="Sort songs"
          className={INPUT}
        >
          <option value="recent">Newest first</option>
          <option value="title">Title A–Z</option>
          <option value="artist">Band A–Z</option>
        </select>
        <span className="ml-auto font-mono text-xs text-secondary">
          {mine.songs.length} {mine.songs.length === 1 ? "song" : "songs"}
        </span>
      </div>

      {mine.loading && <SkeletonGrid />}

      {!mine.loading && mine.songs.length === 0 && (
        <div className="py-14 text-center">
          <p className="mb-1.5 font-pixel text-[10px] text-primary">
            {mine.folderEmpty ? "Folder is empty" : "No songs match"}
          </p>
          <p className="text-sm text-secondary">
            {mine.folderEmpty
              ? "Use the folder button on any song to save it here."
              : "Try a different filter or clear the search."}
          </p>
        </div>
      )}

      {!mine.loading && mine.songs.length > 0 && <CardGrid jobs={mine.songs} />}
    </>
  );
}

// ── Everything: the public catalog ───────────────────────────────────────────

function CatalogView({ isGuest }: { isGuest: boolean }) {
  const [input, setInput] = useState("");
  const q = useDebounced(input.trim(), 300);
  const prompt = useSignInPrompt();
  const { data, isLoading, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage, isFetching } =
    useCatalogPages(q);

  const items = useMemo(() => data?.pages.flatMap((p) => p.items) ?? [], [data]);
  const total = data?.pages[0]?.total ?? 0;

  return (
    <>
      {isGuest && (
        <div className="relative mb-5 flex flex-wrap items-center gap-3 border border-theme bg-card px-4 py-3">
          <span aria-hidden className="absolute left-0 top-0 h-2 w-2 border-l border-t border-accent opacity-70" />
          <PixelSprite sprite={SPRITES.amp} className="h-6 w-6 shrink-0 text-accent" />
          <p className="min-w-0 flex-1 text-sm text-secondary">
            <span className="font-semibold text-primary">You're browsing as a guest.</span> Play anything here.
            Sign in to ask for new songs and keep folders.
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
        <input
          type="search"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Search title or band…"
          aria-label="Search the tab library"
          className={`w-64 max-w-full ${INPUT}`}
        />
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
          <button type="button" onClick={() => void refetch()} className="text-sm font-semibold text-accent hover:underline">
            Try again
          </button>
        </div>
      )}

      {data && items.length === 0 && (
        <div className="py-14 text-center">
          <PixelSprite sprite={SPRITES.magnifier} className="mx-auto mb-4 h-10 w-10 text-accent" />
          <p className="mb-1.5 font-pixel text-[10px] text-primary">{q ? "Not in the library yet" : "The library is empty"}</p>
          <p className="text-sm text-secondary">
            {isGuest ? (
              <>
                Nobody has made {q ? `a tab for “${q}”` : "a tab"} yet.{" "}
                <button type="button" onClick={() => prompt.open("generate")} className="font-semibold text-accent hover:underline">
                  Sign in to ask for it
                </button>
                .
              </>
            ) : (
              <>
                <Link to="/" className="font-semibold text-accent hover:underline">
                  Search for a song on Home
                </Link>{" "}
                to make {q ? "its tab" : "the first one"}.
              </>
            )}
          </p>
        </div>
      )}

      {items.length > 0 && (
        <>
          <CardGrid jobs={items} />
          {hasNextPage && (
            <div className="mt-8 flex justify-center">
              <button
                type="button"
                onClick={() => void fetchNextPage()}
                disabled={isFetchingNextPage}
                className="border border-accent/60 px-4 py-2.5 font-pixel text-[8px] text-accent transition-colors hover:bg-accent hover:text-on-accent disabled:opacity-50"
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

function CardGrid({ jobs }: { jobs: LibraryCardJob[] }) {
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
      {jobs.map((job) => (
        <TabCard
          key={job.job_id || job.track?.spotify_id}
          job={job}
          topLeftAction={job.track ? <SaveToFolderButton spotifyId={job.track.spotify_id} /> : undefined}
        />
      ))}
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
