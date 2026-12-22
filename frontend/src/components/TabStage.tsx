import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { GuitaristScene, Tabs, Toggle, type SceneHandle } from "pixelkit";
import { useSongPlayer } from "../hooks/useSongPlayer";
import { readChoice, saveChoice } from "../lib/storage";
import type { Timeline } from "../lib/timeline";
import type { SongPlayer } from "../lib/songPlayer";
import type { TabData } from "../types";
import Recording, { type RecordingHandle } from "./Recording";
import TabSheet, { type SheetHandle } from "./TabSheet";
import Transport from "./Transport";

/** On taller windows the guitarist stays in view above the tab; on others only the player does. */
const ROOM_FOR_SCENE = 900;

interface TabStageProps {
  tab: TabData;
  song: Timeline;
  jobId: string;
  source?: string | null;
  /** What to know about this tab, right under it. */
  children?: ReactNode;
}

/** The guitarist, the player and the tab, all following the same song. */
export default function TabStage({ tab, song, jobId, source, children }: TabStageProps) {
  const scene = useRef<SceneHandle>(null);
  const stage = useRef<HTMLDivElement>(null);
  const rig = useRef<HTMLDivElement>(null);
  const sheet = useRef<SheetHandle>(null);
  const recording = useRef<RecordingHandle>(null);
  const [part, setPart] = useState(0);
  const [guitarist, setGuitarist] = useState(() => readChoice("guitarist") !== "off");
  const told = useRef<SongPlayer["state"]>("stopped");

  const player = useSongPlayer(song, {
    onFrame: (p) => {
      sheet.current?.show(p);
      if (p.state === told.current) return;
      told.current = p.state;
      scene.current?.send({ type: "state", state: p.state });
      if (p.state === "playing") recording.current?.pause();
    },
    onSound: (s) => {
      if (s.part !== part) return;
      scene.current?.send({
        type: "note",
        actor: "guitar",
        len: s.dur / player.rate,
        vel: 0.8,
        pitch: s.midi,
        // The kit counts strings from the thin one.
        string: 7 - s.string!,
        fret: s.fret,
      });
    },
  });

  // Another part or a new scene: tell them where the song is.
  useEffect(() => {
    sheet.current?.show(player);
    scene.current?.send({ type: "state", state: player.state });
  }, [part, guitarist, player]);

  // The player sticks to the top of the window; the guitarist slides out unless there is room.
  useLayoutEffect(() => {
    const place = () => {
      const out = window.innerHeight < ROOM_FOR_SCENE && stage.current ? stage.current.offsetHeight + 6 : 0;
      if (rig.current) rig.current.style.top = `${-out}px`;
    };
    place();
    window.addEventListener("resize", place);
    const observer = new ResizeObserver(place);
    if (stage.current) observer.observe(stage.current);
    return () => {
      window.removeEventListener("resize", place);
      observer.disconnect();
    };
  }, [guitarist]);
  const covered = useCallback(
    () => (rig.current ? rig.current.offsetHeight + parseFloat(rig.current.style.top || "0") : 0),
    []
  );

  // Space plays and pauses, unless a control has the keyboard.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const at = e.target as HTMLElement;
      if (e.code !== "Space" || e.repeat || (at !== document.body && at.id !== "content")) return;
      e.preventDefault();
      if (player.state === "playing") player.pause();
      else void player.play();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [player]);

  const seek = useCallback((time: number) => player.seek(time), [player]);
  const heard = useMemo(() => whatPlays(tab, song), [tab, song]);

  return (
    <>
      <div className="rig" ref={rig}>
        {guitarist && (
          <div className="stage-box" ref={stage}>
            <GuitaristScene ref={scene} size="strip" />
          </div>
        )}
        <Transport player={player} />
      </div>
      {player.error && (
        <p role="alert" className="error-text">
          {player.error}
        </p>
      )}

      <div className="sheet-bar">
        {song.parts.length > 1 && (
          <Tabs
            label="Guitar"
            value={String(part)}
            onChange={(id) => setPart(Number(id))}
            items={song.parts.map((p, i) => ({ id: String(i), label: p.name }))}
          />
        )}
        <p className="pk-dim small">
          Press a bar to start from there.
          <span className="keys-only"> Space plays and pauses.</span>
          <span className="touch-only"> No sound? Turn off silent mode.</span>
        </p>
        <Toggle
          label="Guitarist"
          checked={guitarist}
          onChange={(e) => {
            setGuitarist(e.target.checked);
            saveChoice("guitarist", e.target.checked ? "on" : "off");
          }}
        />
      </div>

      <TabSheet ref={sheet} part={song.parts[part]} tuning={tab.tuning} onSeek={seek} covered={covered} />
      <p className="pk-dim small what-plays">You hear {heard}.</p>
      {children}

      <Recording
        ref={recording}
        jobId={jobId}
        title={source === "ml" ? "The guitar of the recording" : "Full mix"}
        text={
          source === "ml"
            ? "The guitar alone, taken out of the song. Compare it with the tab."
            : "Every part, played with sampled instruments."
        }
        onPlay={() => player.pause()}
      />
    </>
  );
}

/** "2 guitars, bass and drums" */
function whatPlays(tab: TabData, song: Timeline): string {
  const guitars = song.parts.length === 1 ? "1 guitar" : `${song.parts.length} guitars`;
  const all = [guitars, ...(tab.accompaniment ?? []).map((a) => (a.kind === "other" ? a.name : a.kind))];
  return all.length === 1 ? all[0] : `${all.slice(0, -1).join(", ")} and ${all[all.length - 1]}`;
}
