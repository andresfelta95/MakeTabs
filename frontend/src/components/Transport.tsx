import { Button, IconButton, Readout, Select, Slider } from "pixelkit";
import { barAndBeat } from "../lib/timeline";
import { clock } from "../lib/format";
import type { SongPlayer } from "../lib/songPlayer";

/** Play, stop, repeat, place and speed of the tab. */
export default function Transport({ player }: { player: SongPlayer }) {
  const { song, time, rate, loop, state } = player;
  const playing = state === "playing";
  const name = playing ? "Pause" : "Play";
  return (
    <div className="transport pk-panel" role="group" aria-label="Player">
      <Button
        kind="primary"
        icon={playing ? "pause" : "play"}
        className="play"
        aria-label={name}
        disabled={!song.sounds.length}
        onClick={() => (playing ? player.pause() : void player.play())}
      >
        {name}
      </Button>
      <div className="keys">
        <IconButton icon="stop" label="Stop" disabled={state === "stopped"} onClick={() => player.stop()} />
        <IconButton icon="loop" label="Repeat" pressed={loop} onClick={() => player.setLoop(!loop)} />
      </div>
      <Readout
        label="Position"
        items={[
          { label: "Time", value: `${clock(time)}.${Math.floor((time % 1) * 10)}`, main: true },
          { label: "Bar", value: barAndBeat(time, song.barLength).padStart(5, " ") },
          { label: "Tempo", value: String(Math.round(song.bpm * rate)).padStart(3, " ") },
        ]}
      />
      <Slider
        label="Position"
        hideLabel
        min={0}
        max={Math.max(1, song.total)}
        step={0.5}
        value={time}
        valueText={`${clock(time)} of ${clock(song.total)}`}
        onChange={(e) => player.seek(Number(e.target.value))}
      />
      <span className="pk-mono pk-dim length">{clock(song.total)}</span>
      <Select
        label="Speed"
        hideLabel
        size="sm"
        title="Speed"
        value={rate}
        onChange={(e) => player.setRate(Number(e.target.value))}
      >
        <option value={1}>1×</option>
        <option value={0.75}>0.75×</option>
        <option value={0.5}>0.5×</option>
      </Select>
    </div>
  );
}
