import { useMemo, useState } from "react";
import { useFolder } from "./useFolders";
import { useTabHistory } from "./useSpotify";
import type { LibraryCardJob } from "../types";

export type SortKey = "recent" | "title" | "artist";

/**
 * The "Mine" side of the library: your tabs or one folder of them, filtered
 * and sorted in the browser. Account-only, so mount it for signed-in users.
 */
export function useMyTabs() {
  const { data: jobs, isLoading } = useTabHistory();
  const [folderId, setFolderId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [artist, setArtist] = useState("");
  const [sort, setSort] = useState<SortKey>("recent");

  const { data: folder, isLoading: folderLoading } = useFolder(folderId);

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

  const songs = useMemo(() => {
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

  return {
    folderId, setFolderId,
    search, setSearch,
    artist, setArtist,
    sort, setSort,
    artists,
    songs,
    /** Songs in the whole library, whatever is filtered or selected. */
    total: jobs?.length ?? 0,
    loading: folderId ? folderLoading : isLoading,
    libraryEmpty: !isLoading && (!jobs || jobs.length === 0),
    folderEmpty: !!folderId && entries.length === 0,
  };
}
