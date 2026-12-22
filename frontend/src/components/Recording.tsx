import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { Button, IconButton, Panel, Slider } from "pixelkit";
import { clock } from "../lib/format";
import { saveFile } from "../lib/download";

export interface RecordingHandle {
  pause: () => void;
}

interface RecordingProps {
  jobId: string;
  title: string;
  text: string;
  /** So that two players never sound together. */
  onPlay: () => void;
}

/** The sound file the server keeps for this tab, next to the player of the tab itself. */
const Recording = forwardRef<RecordingHandle, RecordingProps>(function Recording({ jobId, title, text, onPlay }, ref) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [length, setLength] = useState(0);
  const [state, setState] = useState<"loading" | "ready" | "missing">("loading");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const a = new Audio();
    a.preload = "metadata";
    const on = {
      loadedmetadata: () => {
        setLength(Number.isFinite(a.duration) ? a.duration : 0);
        setState("ready");
      },
      timeupdate: () => setTime(a.currentTime),
      play: () => setPlaying(true),
      pause: () => setPlaying(false),
      ended: () => {
        a.currentTime = 0;
      },
      error: () => setState("missing"),
    };
    const names = Object.keys(on) as (keyof typeof on)[];
    names.forEach((n) => a.addEventListener(n, on[n]));
    a.src = `/api/tabs/${jobId}/audio`;
    audio.current = a;
    return () => {
      names.forEach((n) => a.removeEventListener(n, on[n]));
      a.pause();
      audio.current = null;
    };
  }, [jobId]);

  useImperativeHandle(ref, () => ({ pause: () => audio.current?.pause() }), []);

  const toggle = () => {
    const a = audio.current;
    if (!a) return;
    if (playing) return a.pause();
    setError(null);
    onPlay();
    a.play().catch(() => setError("This browser blocked the sound. Press Play again."));
  };

  const seek = (to: number) => {
    if (audio.current) audio.current.currentTime = to;
    setTime(to);
  };

  const download = async () => {
    setSaving(true);
    setError(null);
    try {
      const res = await fetch(`/api/tabs/${jobId}/audio`, { credentials: "include" });
      if (!res.ok) throw new Error(`Server error ${res.status}`);
      const name = /filename="?([^"]+)"?/.exec(res.headers.get("content-disposition") ?? "")?.[1];
      saveFile(await res.blob(), name ?? "audio.wav");
    } catch {
      setError("Couldn't download the sound. Try again.");
    } finally {
      setSaving(false);
    }
  };

  const ready = state === "ready";
  return (
    <Panel level={2} title={title} icon="volume" className="recording">
      <p className="pk-dim">{state === "missing" ? "There is no sound file for this tab." : text}</p>
      {state !== "missing" && (
        <div className="recording-keys">
          <IconButton
            kind="plain"
            icon={playing ? "pause" : "play"}
            label={playing ? "Pause the recording" : "Play the recording"}
            disabled={!ready}
            onClick={toggle}
          />
          <IconButton
            icon="stop"
            label="Stop the recording"
            disabled={!ready || (!playing && time === 0)}
            onClick={() => {
              audio.current?.pause();
              seek(0);
            }}
          />
          <Slider
            label="Position in the recording"
            hideLabel
            min={0}
            max={Math.max(1, length)}
            step={0.1}
            value={time}
            disabled={!ready}
            valueText={`${clock(time)} of ${clock(length)}`}
            onChange={(e) => seek(Number(e.target.value))}
          />
          <span className="pk-mono pk-dim small">
            {clock(time)} / {clock(length)}
          </span>
          <Button size="sm" icon="download" busy={saving} disabled={!ready} onClick={() => void download()}>
            WAV
          </Button>
        </div>
      )}
      {error && (
        <p role="alert" className="error-text">
          {error}
        </p>
      )}
    </Panel>
  );
});

export default Recording;
