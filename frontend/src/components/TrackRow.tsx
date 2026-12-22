import { Button, Led, ListRow } from "pixelkit";
import { trackLength } from "../lib/format";
import type { CachedTabInfo, Track } from "../types";
import Cover from "./Cover";

interface TrackRowProps {
  track: Track;
  /** Opens the tab, making it first if nobody has. */
  onTab: (spotifyId: string) => void;
  busy: boolean;
  tab?: CachedTabInfo;
}

/** A song on Spotify, with its tab or a way to ask for one. */
export default function TrackRow({ track, onTab, busy, tab }: TrackRowProps) {
  const ready = tab?.status === "done";
  return (
    <ListRow
      art={<Cover title={track.title} image={track.image_url} />}
      title={track.title}
      meta={track.album ? `${track.artist} · ${track.album}` : track.artist}
      end={
        <span className="track-end">
          {ready && <Led state="ok" label="The tab is ready" />}
          <span className="track-length">{trackLength(track.duration_ms)}</span>
        </span>
      }
      actions={
        <Button
          size="sm"
          icon={ready ? "play" : "guitar"}
          busy={busy}
          aria-label={ready ? `Open the tab of ${track.title}` : `Make a tab of ${track.title}`}
          onClick={() => onTab(track.spotify_id)}
        >
          {ready ? "Open" : "Make tab"}
        </Button>
      }
    />
  );
}
