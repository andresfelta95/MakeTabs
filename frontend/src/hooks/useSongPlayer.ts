import { useEffect, useMemo, useReducer, useRef } from "react";
import { SongPlayer } from "../lib/songPlayer";
import type { Sound, Timeline } from "../lib/timeline";

interface Listeners {
  /** Every drawn frame while it plays, and once after each change. */
  onFrame: (player: SongPlayer) => void;
  onSound: (sound: Sound) => void;
}

/** One player for a tab. The page redraws ten times a second; the listeners get every frame. */
export function useSongPlayer(song: Timeline, listeners: Listeners): SongPlayer {
  const player = useMemo(() => new SongPlayer(song), [song]);
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const latest = useRef(listeners);
  latest.current = listeners;

  useEffect(() => {
    let raf = 0;
    let shown = 0;
    const frame = (now: number) => {
      player.pump();
      latest.current.onFrame(player);
      if (now - shown > 100) {
        shown = now;
        redraw();
      }
      raf = player.state === "playing" ? requestAnimationFrame(frame) : 0;
    };
    player.onSound = (sound) => latest.current.onSound(sound);
    player.onChange = () => {
      redraw();
      if (!raf) raf = requestAnimationFrame(frame);
    };
    return () => {
      player.onChange = player.onSound = undefined;
      cancelAnimationFrame(raf);
      player.stop();
    };
  }, [player]);

  return player;
}
