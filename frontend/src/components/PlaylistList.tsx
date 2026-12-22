import { ListRow } from "pixelkit";
import type { Playlist } from "../types";
import Cover from "./Cover";

interface PlaylistListProps {
  playlists: Playlist[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}

/** Your Spotify playlists. Picking the open one again closes it. */
export default function PlaylistList({ playlists, selectedId, onSelect }: PlaylistListProps) {
  // Your own playlists first: Spotify only shares the songs of those.
  const ordered = [...playlists].sort((a, b) => Number(b.shared !== false) - Number(a.shared !== false));
  return (
    <div className="two-lists">
      {ordered.map((playlist) => {
        const selected = selectedId === playlist.id;
        return (
          <ListRow
            key={playlist.id}
            art={<Cover title={playlist.name} image={playlist.image_url} />}
            title={playlist.name}
            meta={
              playlist.shared === false
                ? "Followed: its songs stay in Spotify"
                : `${playlist.track_count} ${playlist.track_count === 1 ? "song" : "songs"}`
            }
            selected={selected}
            onClick={() => onSelect(selected ? null : playlist.id)}
          />
        );
      })}
    </div>
  );
}
