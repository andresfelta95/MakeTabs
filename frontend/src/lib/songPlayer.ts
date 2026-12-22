import { makeNoise, playSound } from "./synth";
import type { Sound, Timeline } from "./timeline";

/** Sounds are handed to the browser this many seconds early, so a busy page never gaps. */
const AHEAD = 0.5;
/** Timers of a page in the background run once a second at most. */
const AHEAD_HIDDEN = 2.5;
const TICK_MS = 100;

/**
 * Plays a tab. Times are seconds in the song, whatever the speed. It draws
 * nothing: the page calls `pump()` once per frame while it plays.
 */
export class SongPlayer {
  state: "stopped" | "playing" | "paused" = "stopped";
  rate = 1;
  loop = false;
  error: string | null = null;
  /** State, speed or place changed. */
  onChange?: () => void;
  /** A sound is heard now (not when it is scheduled). */
  onSound?: (sound: Sound) => void;

  private ac: AudioContext | null = null;
  private bus: GainNode | null = null;
  private noise: AudioBuffer | null = null;
  /** Place in the song where the running stretch began, and when on the audio clock. */
  private from = 0;
  private startedAt = 0;
  private next = 0;
  private heard = 0;
  private timer = 0;

  constructor(readonly song: Timeline) {}

  /** The place that is heard now. */
  get time(): number {
    if (this.state !== "playing" || !this.ac) return this.from;
    const late = this.ac.outputLatency || 0;
    const since = Math.max(0, this.ac.currentTime - late - this.startedAt);
    return Math.min(this.from + since * this.rate, this.song.total);
  }

  async play(): Promise<void> {
    if (this.ac || !this.song.sounds.length) return;
    this.error = null;
    let ac: AudioContext | null = null;
    try {
      ac = this.ac = new AudioContext();
      await ac.resume();
    } catch {
      if (this.ac === ac) this.ac = null;
      this.error = "This browser blocked the sound. Press Play again.";
      this.onChange?.();
      return;
    }
    if (this.ac !== ac) return; // stopped meanwhile
    this.noise = makeNoise(ac);
    this.state = "playing";
    this.run(this.from >= this.song.total ? 0 : this.from);
    this.onChange?.();
  }

  pause(): void {
    if (!this.ac) return;
    this.from = this.time;
    this.close("paused");
  }

  stop(): void {
    this.from = 0;
    this.close("stopped");
  }

  seek(time: number): void {
    const to = Math.max(0, Math.min(time, this.song.total));
    if (this.state === "playing") this.run(to);
    else {
      this.from = to;
      this.state = to > 0 ? "paused" : "stopped";
    }
    this.onChange?.();
  }

  setRate(rate: number): void {
    const at = this.time;
    this.rate = rate;
    if (this.state === "playing") this.run(at);
    this.onChange?.();
  }

  setLoop(on: boolean): void {
    this.loop = on;
    this.onChange?.();
  }

  /** Reports the sounds that have become audible since the last call. */
  pump(): void {
    const { sounds } = this.song;
    const now = this.time;
    while (this.state === "playing" && this.heard < sounds.length && sounds[this.heard].time <= now) {
      this.onSound?.(sounds[this.heard++]);
    }
  }

  private run(at: number): void {
    const ac = this.ac!;
    this.cut();
    this.bus = ac.createGain();
    this.bus.connect(ac.destination);
    this.from = at;
    this.startedAt = ac.currentTime + 0.08;
    const first = this.song.sounds.findIndex((s) => s.time >= at - 0.001);
    this.next = this.heard = first < 0 ? this.song.sounds.length : first;
    this.tick();
  }

  private tick = (): void => {
    const { ac, bus, noise, song } = this;
    if (!ac || !bus || !noise) return;
    const now = ac.currentTime;
    const until = this.from + (now + (document.hidden ? AHEAD_HIDDEN : AHEAD) - this.startedAt) * this.rate;
    for (; this.next < song.sounds.length && song.sounds[this.next].time <= until; this.next++) {
      const sound = song.sounds[this.next];
      const at = this.startedAt + (sound.time - this.from) / this.rate;
      playSound(ac, bus, noise, sound, Math.max(at, now + 0.005), this.rate, song.voices);
    }
    if (this.time >= song.total) {
      if (!this.loop) return this.stop();
      this.run(0);
      this.onChange?.();
      return;
    }
    this.timer = window.setTimeout(this.tick, TICK_MS);
  };

  /** Silences what is scheduled, without a click. */
  private cut(): void {
    clearTimeout(this.timer);
    const { ac, bus } = this;
    this.bus = null;
    if (!ac || !bus) return;
    bus.gain.setTargetAtTime(0, ac.currentTime, 0.01);
    setTimeout(() => bus.disconnect(), 80);
  }

  private close(state: "stopped" | "paused"): void {
    clearTimeout(this.timer);
    void this.ac?.close();
    this.ac = this.bus = this.noise = null;
    this.state = state;
    this.onChange?.();
  }
}
