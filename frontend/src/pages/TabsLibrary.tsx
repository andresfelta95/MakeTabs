import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, EmptyState, Heading, Icon, LinkButton, SearchField, Select, Spinner, Tabs } from "pixelkit";
import FolderBar from "../components/FolderBar";
import Layout, { Loading } from "../components/Layout";
import TabRow from "../components/TabRow";
import { useSignInPrompt } from "../components/SignInPrompt";
import { useAuth } from "../hooks/useAuth";
import { useCatalogPages } from "../hooks/useCatalog";
import { useMyTabs, type SortKey } from "../hooks/useMyTabs";
import { loginHref } from "../lib/safeNext";
import { useDebounced } from "../lib/useDebounced";
import type { LibraryCardJob } from "../types";

type View = "mine" | "all";

/**
 * `/tabs`, the library.
 *
 * Two sources: "Mine" (the tabs you asked for, with folders and filters in the
 * browser) and "Everything" (the public catalog, searched on the server and
 * loaded in pages). Guests only see "Everything". The choice lives in `?view=`,
 * so it survives Back and can be linked.
 */
export default function TabsLibrary() {
  const { user, isLoading } = useAuth();
  const [params, setParams] = useSearchParams();
  const view: View = !user || params.get("view") === "all" ? "all" : "mine";

  const setView = (v: string) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p);
        if (v === "mine") next.delete("view");
        else next.set("view", v);
        return next;
      },
      { replace: true }
    );

  if (isLoading) {
    return (
      <Layout title="Tab library">
        <Loading label="Loading the library" />
      </Layout>
    );
  }
  const title = view === "mine" ? "My tabs" : "Tab library";
  return (
    <Layout title={title}>
      <Heading
        level={1}
        hint={view === "mine" ? "The tabs you asked for, ready to play along." : "Every tab made so far. Open one and play along."}
        actions={
          user && (
            <Tabs
              label="Which tabs to show"
              value={view}
              onChange={setView}
              items={[
                { id: "mine", label: "Mine" },
                { id: "all", label: "Everything" },
              ]}
            />
          )
        }
      >
        {title}
      </Heading>
      {view === "mine" ? <MineView onBrowseAll={() => setView("all")} /> : <CatalogView isGuest={!user} />}
    </Layout>
  );
}

const songCount = (n: number) => `${n} ${n === 1 ? "song" : "songs"}`;

// ── Mine: your tabs, folders and filters ────────────────────────────────────

function MineView({ onBrowseAll }: { onBrowseAll: () => void }) {
  const mine = useMyTabs();

  if (mine.libraryEmpty) {
    return (
      <EmptyState
        art={<Icon name="guitar" scale={2} />}
        title="Nothing here yet"
        action={
          <div className="row">
            <LinkButton kind="primary" icon="search" href="/">
              Search a song
            </LinkButton>
            <Button icon="library" onClick={onBrowseAll}>
              Browse everything
            </Button>
          </div>
        }
      >
        Search a song to get your first tab, or play one that is already made.
      </EmptyState>
    );
  }

  return (
    <>
      <FolderBar totalCount={mine.total} selectedId={mine.folderId} onSelect={mine.setFolderId} />
      <div className="filters">
        <SearchField
          size="sm"
          label="Filter by title or band"
          placeholder="Title or band"
          value={mine.search}
          onChange={(e) => mine.setSearch(e.target.value)}
          onClear={() => mine.setSearch("")}
        />
        <Select size="sm" label="Band" hideLabel value={mine.artist} onChange={(e) => mine.setArtist(e.target.value)}>
          <option value="">All bands</option>
          {mine.artists.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </Select>
        <Select
          size="sm"
          label="Order"
          hideLabel
          value={mine.sort}
          onChange={(e) => mine.setSort(e.target.value as SortKey)}
        >
          <option value="recent">Newest first</option>
          <option value="title">Title A to Z</option>
          <option value="artist">Band A to Z</option>
        </Select>
        <span className="pk-mono pk-dim small" aria-live="polite">
          {mine.loading ? "" : songCount(mine.songs.length)}
        </span>
      </div>

      {mine.loading ? (
        <Loading label="Loading your tabs" />
      ) : mine.songs.length > 0 ? (
        <TabList jobs={mine.songs} />
      ) : mine.folderEmpty ? (
        <EmptyState art={<Icon name="folder" scale={2} />} title="This folder is empty">
          Use the folder button next to any song to save it here.
        </EmptyState>
      ) : (
        <EmptyState art={<Icon name="search" scale={2} />} title="No songs match">
          Try other words, or clear the filter.
        </EmptyState>
      )}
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
      <div className="filters">
        <SearchField
          size="sm"
          label="Search the tab library"
          placeholder="Title or band"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onClear={() => setInput("")}
        />
        {isFetching && !isLoading && !isFetchingNextPage && <Spinner />}
        <span className="pk-mono pk-dim small" aria-live="polite">
          {data ? songCount(total) : ""}
        </span>
      </div>

      {isLoading && <Loading label="Loading the library" />}

      {isError && !data && (
        <div role="alert">
          <EmptyState
            art={<Icon name="warning" scale={2} />}
            title="Couldn't load the library"
            action={
              <Button icon="restore" onClick={() => void refetch()}>
                Try again
              </Button>
            }
          >
            Check your connection.
          </EmptyState>
        </div>
      )}

      {data && items.length === 0 && (
        <EmptyState
          art={<Icon name="search" scale={2} />}
          title={q ? "Not in the library yet" : "The library is empty"}
          action={
            isGuest ? (
              <Button kind="primary" icon="user" onClick={() => prompt.open("generate")}>
                Sign in to ask for it
              </Button>
            ) : (
              <LinkButton kind="primary" icon="search" href="/">
                Find the song on Home
              </LinkButton>
            )
          }
        >
          Nobody has made {q ? `a tab for “${q}”` : "a tab"} yet.
        </EmptyState>
      )}

      {items.length > 0 && <TabList jobs={items} />}
      {items.length > 0 && hasNextPage && (
        <div className="more">
          <Button busy={isFetchingNextPage} onClick={() => void fetchNextPage()}>
            {`Show more (${total - items.length} left)`}
          </Button>
        </div>
      )}

      {isGuest && items.length > 0 && (
        <p className="guest-note pk-dim">
          You are browsing as a guest: play anything here.{" "}
          <a href={loginHref()} className="text-link">
            Sign in
          </a>{" "}
          to ask for new songs and keep folders.
        </p>
      )}
    </>
  );
}

function TabList({ jobs }: { jobs: LibraryCardJob[] }) {
  return (
    <div className="two-lists">
      {jobs.map((job) => (
        <TabRow key={job.job_id || job.track?.spotify_id} job={job} save />
      ))}
    </div>
  );
}
