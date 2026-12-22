import type { LyricsSection, TabData } from "../types";

/** A tab laid out in time: bars to read, and sounds to play. */

/** MIDI pitch of each open string, 1 (low E) to 6 (high e), as in the tab data. */
const OPEN_MIDI: Record<number, number> = { 1: 40, 2: 45, 3: 50, 4: 55, 5: 59, 6: 64 };
/** Sixteenth-note places in a bar of 4/4. */
export const SLOTS = 16;

export type SoundKind = "guitar" | "bass" | "piano" | "drums" | "other";

export interface BarNote {
  /** 1 (low E) to 6 (high e). */
  string: number;
  fret: number;
  /** Place in the bar, 0 to 15. */
  slot: number;
  /** Seconds into the song. */
  from: number;
  to: number;
}

export interface Bar {
  /** From 1, through the whole song. */
  n: number;
  from: number;
  to: number;
  notes: BarNote[];
}

export interface Section {
  name: string;
  /** Set on the first section that these words belong to. */
  lyrics: LyricsSection | null;
  bars: Bar[];
}

export interface Part {
  name: string;
  sections: Section[];
}

export interface Sound {
  time: number;
  midi: number;
  dur: number;
  kind: SoundKind;
  /** Only for guitars: which part it belongs to and where it is played. */
  part?: number;
  string?: number;
  fret?: number;
}

export interface Timeline {
  parts: Part[];
  /** Every guitar and every other instrument, by time. */
  sounds: Sound[];
  total: number;
  /** How many instruments play. */
  voices: number;
  bpm: number;
  barLength: number;
}

export function buildTimeline(tab: TabData): Timeline {
  // Older tabs have the sections of their one guitar at the top.
  const guitars = tab.guitars?.length ? tab.guitars : tab.sections ? [{ name: "Guitar", sections: tab.sections }] : [];
  const bpm = Math.max(tab.bpm || 0, 20);
  const barLength = (4 * 60) / bpm;
  const slot = barLength / SLOTS;
  const sounds: Sound[] = [];
  let total = 0;

  const parts = guitars.map((guitar, part): Part => {
    let count = 0;
    let lastLyrics = -1;
    const sections = guitar.sections.map((section): Section => {
      const at = section.lyrics_section ?? -1;
      const lyrics = at >= 0 && at !== lastLyrics ? (tab.lyrics_sections?.[at] ?? null) : null;
      if (lyrics) lastLyrics = at;
      const bars = section.measures.map((measure): Bar => {
        const from = count++ * barLength;
        const notes: BarNote[] = [];
        const taken = new Set<string>();
        for (const n of measure.notes) {
          const open = OPEN_MIDI[n.string];
          if (open === undefined) continue;
          const time = from + (n.beat ?? 0) * slot;
          const dur = Math.max(0.08, (n.duration ?? 1) * slot * 0.9);
          sounds.push({ time, midi: open + n.fret, dur, kind: "guitar", part, string: n.string, fret: n.fret });
          // One number per place on a string, as in the text version.
          const place = Math.min(n.beat ?? 0, SLOTS - 1);
          const key = `${n.string}:${Math.floor(place)}`;
          if (taken.has(key)) continue;
          taken.add(key);
          notes.push({ string: n.string, fret: n.fret, slot: place, from: time, to: time + dur });
        }
        return { n: count, from, to: from + barLength, notes };
      });
      return { name: section.name, lyrics, bars };
    });
    total = Math.max(total, count * barLength);
    return { name: guitar.name, sections };
  });

  // Bass, piano and drums come in absolute time.
  const others = tab.accompaniment ?? [];
  for (const track of others) {
    for (const n of track.notes) {
      sounds.push({ time: n.t, midi: n.p, dur: Math.max(0.05, n.d), kind: track.kind });
      total = Math.max(total, n.t + n.d);
    }
  }

  sounds.sort((a, b) => a.time - b.time);
  return { parts, sounds, total, voices: Math.max(1, parts.length + others.length), bpm, barLength };
}

/** "3.2": third bar, second beat. */
export function barAndBeat(time: number, barLength: number): string {
  const beats = Math.floor((time / barLength) * 4 + 1e-6);
  return `${Math.floor(beats / 4) + 1}.${(beats % 4) + 1}`;
}

const NAMED: Record<string, string> = {
  "E A D G B E": "Standard tuning",
  "D A D G B E": "Drop D",
};

export function tuningName(tuning: string[]): string {
  // The high string is "e" in our own tabs and "E" in older ones.
  const letters = tuning.join(" ");
  return NAMED[letters.toUpperCase()] ?? letters;
}
