import type { Sound, SoundKind, Timeline } from "./timeline";

/** The sound of a tab: simple oscillators and noise, live or into a WAV file. */

const VOICE_GAIN: Record<SoundKind, number> = {
  guitar: 0.2,
  bass: 0.28,
  piano: 0.18,
  drums: 0.45,
  other: 0.15,
};

/** One second of noise, reused for every drum hit. */
export function makeNoise(ac: BaseAudioContext): AudioBuffer {
  const buf = ac.createBuffer(1, ac.sampleRate, ac.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
  return buf;
}

/** General MIDI drum numbers as filtered noise. */
function drumShape(pitch: number): { type: BiquadFilterType; cutoff: number; q: number; dur: number } {
  if (pitch === 35 || pitch === 36) return { type: "lowpass", cutoff: 120, q: 1.5, dur: 0.18 }; // kick
  if (pitch === 38 || pitch === 40) return { type: "bandpass", cutoff: 1800, q: 1.2, dur: 0.14 }; // snare
  if (pitch === 42 || pitch === 44 || pitch === 46) return { type: "highpass", cutoff: 9000, q: 0.8, dur: 0.06 }; // hi-hat
  if (pitch >= 41 && pitch <= 50) return { type: "bandpass", cutoff: 400, q: 1.3, dur: 0.16 }; // toms
  if (pitch >= 49 && pitch <= 57) return { type: "highpass", cutoff: 7000, q: 0.6, dur: 0.25 }; // cymbals
  return { type: "bandpass", cutoff: 4000, q: 1, dur: 0.12 };
}

function drum(ac: BaseAudioContext, out: AudioNode, noise: AudioBuffer, pitch: number, at: number, level: number) {
  const { type, cutoff, q, dur } = drumShape(pitch);
  const src = ac.createBufferSource();
  src.buffer = noise;
  const filter = ac.createBiquadFilter();
  filter.type = type;
  filter.frequency.value = cutoff;
  filter.Q.value = q;
  const gain = ac.createGain();
  src.connect(filter).connect(gain).connect(out);
  gain.gain.setValueAtTime(0, at);
  gain.gain.linearRampToValueAtTime(level, at + 0.002);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + dur);
  src.start(at);
  src.stop(at + dur + 0.02);
}

function pitched(ac: BaseAudioContext, out: AudioNode, sound: Sound, at: number, dur: number, level: number) {
  const osc = ac.createOscillator();
  const gain = ac.createGain();
  osc.connect(gain).connect(out);
  osc.type = sound.kind === "bass" || sound.kind === "piano" ? "triangle" : "sawtooth";
  osc.frequency.value = 440 * Math.pow(2, (sound.midi - 69) / 12);
  const release = sound.kind === "piano" ? Math.min(0.4, dur * 0.5) : 0.02;
  gain.gain.setValueAtTime(0, at);
  gain.gain.linearRampToValueAtTime(level, at + 0.005);
  gain.gain.setValueAtTime(level, at + dur - release);
  gain.gain.linearRampToValueAtTime(0, at + dur);
  osc.start(at);
  osc.stop(at + dur + 0.01);
}

/** Plays one sound at a time of the audio clock. */
export function playSound(
  ac: BaseAudioContext,
  out: AudioNode,
  noise: AudioBuffer,
  sound: Sound,
  at: number,
  rate: number,
  voices: number
): void {
  const level = (VOICE_GAIN[sound.kind] ?? 0.2) / Math.sqrt(voices);
  if (sound.kind === "drums") drum(ac, out, noise, sound.midi, at, level);
  else pitched(ac, out, sound, at, sound.dur / rate, level);
}

/** 16-bit WAV. */
function toWav(buf: AudioBuffer): Blob {
  const channels = Array.from({ length: buf.numberOfChannels }, (_, c) => buf.getChannelData(c));
  const size = buf.length * channels.length * 2;
  const bytes = new ArrayBuffer(44 + size);
  const view = new DataView(bytes);
  const text = (at: number, s: string) => [...s].forEach((ch, i) => view.setUint8(at + i, ch.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + size, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, channels.length, true);
  view.setUint32(24, buf.sampleRate, true);
  view.setUint32(28, buf.sampleRate * channels.length * 2, true);
  view.setUint16(32, channels.length * 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, size, true);
  let at = 44;
  for (let i = 0; i < buf.length; i++) {
    for (const channel of channels) {
      const s = Math.max(-1, Math.min(1, channel[i]));
      view.setInt16(at, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      at += 2;
    }
  }
  return new Blob([bytes], { type: "audio/wav" });
}

/** The whole song as a WAV file, made in the browser. */
export async function renderWav(song: Timeline): Promise<Blob> {
  const rate = 44100;
  const ac = new OfflineAudioContext(2, Math.ceil((song.total + 0.5) * rate), rate);
  const noise = makeNoise(ac);
  for (const s of song.sounds) playSound(ac, ac.destination, noise, s, s.time, 1, song.voices);
  return toWav(await ac.startRendering());
}
