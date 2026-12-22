import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { errorStatus } from "../api/client";
import {
  useGenerateTabs,
  usePlaylists,
  usePlaylistTracks,
  useSearchTracks,
  useTabHistory,
  useTrackTabStatuses,
} from "./useSpotify";

/** What the signed-in home page knows and does: song search, playlists, making a tab. */
export function useSignedInHome({
  query,
  isSearching,
  hasSpotify,
}: {
  query: string;
  isSearching: boolean;
  hasSpotify: boolean;
}) {
  const navigate = useNavigate();
  const [loadingTrackId, setLoadingTrackId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [playlistId, setPlaylistId] = useState<string | null>(null);

  const { data: searchResults, isLoading: searchLoading } = useSearchTracks(query);
  const { data: history } = useTabHistory();
  const { data: playlistPage, isLoading: playlistsLoading } = usePlaylists(50, 0, hasSpotify);
  const { data: playlistTracks, isLoading: playlistTracksLoading } = usePlaylistTracks(
    hasSpotify ? playlistId : null,
    50
  );
  const generateTabs = useGenerateTabs();

  const results = searchResults?.items ?? [];
  const playlistSongs = playlistTracks?.items ?? [];
  const { data: tabStatuses } = useTrackTabStatuses(
    (isSearching ? results : playlistSongs).map((t) => t.spotify_id)
  );

  /** Open the song's tab, making it first if nobody has. */
  const makeTab = async (spotifyId: string) => {
    setLoadingTrackId(spotifyId);
    setError(null);
    try {
      const job = await generateTabs.mutateAsync(spotifyId);
      navigate(`/tab/${job.job_id}`);
    } catch (err) {
      // 401 / 403 open the SignInPrompt from the axios interceptor; anything
      // else is worth a line on the page.
      const status = errorStatus(err);
      if (status === 429) setError("Too many songs at once. Wait a while and try again.");
      else if (status !== 401 && status !== 403) setError("Couldn't start that tab. Try again in a moment.");
    } finally {
      setLoadingTrackId(null);
    }
  };

  return {
    results,
    searchLoading,
    myTabCount: history?.length,
    /** The newest of your tabs, as a way back in. */
    latest: (history ?? []).slice(0, 4),
    playlists: playlistPage?.items ?? [],
    playlistsLoading,
    playlistId,
    setPlaylistId,
    playlistName: playlistPage?.items.find((p) => p.id === playlistId)?.name,
    playlistSongs,
    playlistTracksLoading,
    playlistUnavailable: !!playlistTracks?.unavailable,
    tabStatuses,
    makeTab,
    loadingTrackId,
    error,
  };
}
