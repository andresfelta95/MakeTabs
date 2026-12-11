import type { Playlist } from "../types";
import PixelSprite from "./PixelSprite";
import { SPRITES } from "../lib/sprites";

interface PlaylistListProps {
  playlists: Playlist[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}

/**
 * Your Spotify playlists as a shelf of cassettes. Picking one again closes it.
 * (Restyled for the pixel layer when it came back into use for accounts.)
 */
export default function PlaylistList({ playlists, selectedId, onSelect }: PlaylistListProps) {
  // Your own playlists first: Spotify only shares the songs of those.
  const ordered = [...playlists].sort((a, b) => Number(b.shared !== false) - Number(a.shared !== false));
  return (
    <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4">
      {ordered.map((playlist) => {
        const active = selectedId === playlist.id;
        const shared = playlist.shared !== false;
        return (
          <li key={playlist.id}>
            <button
              type="button"
              onClick={() => onSelect(active ? null : playlist.id)}
              aria-pressed={active}
              className={`flex w-full items-center gap-2.5 border p-2 text-left transition-colors ${
                active ? "border-accent/70 bg-accent-soft" : "border-theme bg-card hover:bg-card-hover"
              } ${shared ? "" : "opacity-60"}`}
            >
              {playlist.image_url ? (
                <img src={playlist.image_url} alt="" className="h-10 w-10 shrink-0 object-cover" />
              ) : (
                <span className="flex h-10 w-10 shrink-0 items-center justify-center bg-card-hover">
                  <PixelSprite sprite={SPRITES.cassette} className="h-6 w-6 text-accent" />
                </span>
              )}
              <span className="min-w-0">
                <span className={`block truncate text-sm font-semibold ${active ? "text-accent" : "text-primary"}`}>
                  {playlist.name}
                </span>
                <span className="block font-mono text-[10px] text-secondary">
                  {shared
                    ? `${playlist.track_count} ${playlist.track_count === 1 ? "track" : "tracks"}`
                    : "followed"}
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
