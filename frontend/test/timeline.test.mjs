import assert from "node:assert/strict";
import { test } from "node:test";
import { jobSteps, stepLabel } from "../src/lib/steps.ts";
import { barAndBeat, buildTimeline, tuningName } from "../src/lib/timeline.ts";

const note = (string, fret, beat, duration = 1) => ({ string, fret, beat, duration });
const tab = {
  tuning: ["E", "A", "D", "G", "B", "E"],
  bpm: 120, // a bar lasts two seconds
  guitars: [
    {
      name: "Lead",
      sections: [
        { name: "Intro", lyrics_section: 0, measures: [{ notes: [note(1, 3, 0, 4), note(6, 5, 8)] }] },
        { name: "Verse", lyrics_section: 0, measures: [{ notes: [note(1, 0, 0), note(1, 7, 0)] }, { notes: [] }] },
      ],
    },
    { name: "Rhythm", sections: [{ name: "Intro", measures: [{ notes: [note(2, 2, 4)] }] }] },
  ],
  lyrics_sections: [{ name: "Intro", text: "la la" }],
  accompaniment: [{ kind: "bass", name: "Bass", notes: [{ t: 7, p: 33, d: 0.5 }] }],
};

test("bars, notes and sounds sit at the same times", () => {
  const song = buildTimeline(tab);
  assert.equal(song.barLength, 2);
  assert.equal(song.total, 7.5);
  assert.equal(song.voices, 3);
  const [intro, verse] = song.parts[0].sections;
  assert.deepEqual(verse.bars.map((b) => [b.n, b.from, b.to]), [[2, 2, 4], [3, 4, 6]]);
  const [first, second] = intro.bars[0].notes;
  assert.deepEqual([first.slot, first.from, first.fret], [0, 0, 3]);
  assert.equal(second.from, 1);
  assert.ok(Math.abs(first.to - 0.45) < 1e-9);
  // Low E, third fret is G2; the guitar parts keep their own number.
  assert.deepEqual([song.sounds[0].midi, song.sounds[0].part], [43, 0]);
  assert.deepEqual(song.sounds.map((s) => s.time), [0, 0.5, 1, 2, 2, 7]);
});

test("one number per place, words once", () => {
  const [intro, verse] = buildTimeline(tab).parts[0].sections;
  assert.deepEqual(verse.bars[0].notes.map((n) => n.fret), [0]);
  assert.equal(intro.lyrics.text, "la la");
  assert.equal(verse.lyrics, null);
});

test("older tabs with one guitar", () => {
  const song = buildTimeline({ tuning: tab.tuning, bpm: 120, sections: tab.guitars[0].sections });
  assert.deepEqual(song.parts.map((p) => p.name), ["Guitar"]);
});

test("names", () => {
  assert.equal(barAndBeat(0, 2), "1.1");
  assert.equal(barAndBeat(3.6, 2), "2.4");
  assert.equal(tuningName(tab.tuning), "Standard tuning");
  assert.equal(tuningName(["E", "A", "D", "G", "B", "e"]), "Standard tuning");
  assert.equal(tuningName(["C", "G", "C", "F", "A", "D"]), "C G C F A D");
});

test("steps of a job", () => {
  assert.equal(jobSteps(null).current, "start");
  assert.equal(stepLabel("separating"), "Separating the guitar");
  assert.equal(stepLabel("searching_lacuerda"), "Looking for a chord sheet");
  assert.equal(jobSteps("analyzing").steps.some((s) => s.id === "separating"), false);
  // "building" is in both lists; the page remembers which kind of job it is.
  assert.equal(jobSteps("building", true).steps.length, 5);
});
