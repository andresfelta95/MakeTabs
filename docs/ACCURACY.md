# Accuracy — 16-bit transcription, measured

MakeTabs transcribes every 16-bit song itself, from the recording, with no
Songsterr. Since chiptune algorithm `3.1.0` (2026-12) it does this **part by
part from separated stems**; since `3.2.0` the sung melody comes from RMVPE;
since `3.3.0` every note starts at the attack heard in its own stem; since
`3.4.0` a sung note caught between two semitones takes the one the band and
the singer agree on; since `3.5.0` the rhythm guitar keeps sounding through
strums basic-pitch heard only faintly. This page says how that works and how well it
does. Every number here is measured, and the command that produced it is
given, so it can be re-run after any change.

Read [DOS_AND_DONTS.md](DOS_AND_DONTS.md) first. One change at a time,
measured, deployed and listened to on its own.

---

## 1. The goal: feels like the song, nothing invented

A chiptune feels like the song when its parts play what the song's parts
play: the sung line held as long as it is sung, the bass groove, the chords
on every strum, and the drums. Every note must come from the recording.

Algorithm `3.0.0` transcribed the full mix in one pass and kept only very
safe notes. It was accurate where it played, but it was not musical. On
Green Day's "Basket Case" the melody covered 43% of the singing, in 0.13 s
blips. Harmony played 11% of the time, and there were no drums at all.
That is why 3.1.0 separates first.

## 2. How it works

```
recording ─► Demucs htdemucs_6s ─► vocals · bass · drums · guitar · piano · other
  vocals  ─► RMVPE pitch track ─► notes held while sung, split at held pitch changes
             and at clear re-attacks; short slides extend the note they leave   → melody (square)
  bass    ─► pYIN ─► notes split on every pluck                                → bass (triangle)
  guitar+piano+other ─► basic-pitch ─► notes it is confident about, ≥ E2;
             where none sounds, fainter strums of a pitch the chord just played;
             strum fragments rejoined; a re-struck pitch ends the last one   → harmony (sawtooth)
  drums   ─► onsets, each called kick / snare / hi-hat by the band that jumped → drums (noise)
then: each melody, bass and chord note starts at the closest attack in its own stem
      (pitch trackers and basic-pitch commit to a note 25–45 ms after it is heard);
      quiet chord notes exactly on the bass's 5th harmonic are dropped (Demucs leak);
      a sung note ≥ 30 cents off-centre takes the other neighbouring semitone when the
      band plays it 2× louder and the singer's in-tune notes use it more
```

Every note and hit keeps its measured time in seconds (`t`, `len`) and
loudness (`vel`). The web player uses those, so playback follows the
recording's own timing.

Code: `backend/app/services/stem_transcriber.py`, `chiptune_builder.py`,
`chiptune_pipeline.py`, `rmvpe.py`. Demucs, basic-pitch and librosa were
already in the image. RMVPE (Wei et al. 2023, a vocal pitch tracker made for
singing inside full songs) is the published network, vendored from the RVC
project (MIT) in `rmvpe.py`. Its weights (181 MB) are downloaded once into
torch's hub cache, the same persistent volume as the Demucs weights, and
checked against a pinned SHA-256. No new Python package.

## 3. Measured on songs with an exact answer key

`bench/make_songs.py` writes seeded songs as MIDI and renders them with
FluidSynth (GM soundfont). Each song has a melody, a bass line, drums on 70%
of songs and pads on 35%. The comping is one of: piano, keys or clean-guitar
chords, arpeggios, or **distorted power chords** (40% of songs, the rhythm
guitar of rock and punk). The MIDI is the answer key.

`bench/stem_bench.py` separates each song with Demucs exactly as in
production and scores every part against its own instrument:

- **Frame scores (10 ms):** the right pitch at each moment. This rewards
  notes held as long as they sound and punishes gaps, blips and wrong
  pitches alike. It is the closest number to "sounds like the part".
- **Wrong pitch:** share of notes whose pitch is not in that part near that
  moment (invented notes).
- **Attack F1:** note starts within 50 ms with the right pitch.
- **Drums:** F1 per drum type, hits within 50 ms.

Settings are chosen on seeds 0–39. The numbers below are from seeds 40–59,
which no decision looked at.

```bash
cd backend
bench/dock.sh bench/make_songs.py 0 60        # render the songs
bench/dock.sh bench/stem_bench.py prepare     # Demucs + analysis per song (cached)
bench/dock.sh bench/stem_bench.py eval        # score the current settings on held-out songs
bench/dock.sh bench/stem_bench.py tune        # coordinate search on 0-39, report 40-59
```

| held-out (20 songs) | frame precision | frame recall | frame F1 | wrong pitch | attack F1 |
|---|---|---|---|---|---|
| bass | 0.764 | 0.764 | **0.756** | 12.7% | **0.640** |
| harmony | 0.635 | 0.737 | **0.660** | 13.4% | **0.535** |

3.4.0 scored harmony 0.629 / 0.688 / 0.636 / 13.2% / 0.475. 3.2.0 scored bass
0.740 / attack 0.496 and harmony 0.621 / 13.5% / 0.421. Since 3.5.0 the
bench's harmony runs the full production chord path (`chord_notes`).

| held-out drums | kick | snare | hi-hat | mean |
|---|---|---|---|---|
| F1 | 0.939 | 0.902 | 0.921 | **0.921** |

**What was tried and decided, so nobody re-derives it:**

- **Harmony: basic-pitch on the accompaniment stem replaced a spectral chord
  reader.** The reader took the peaks between strums, minus overtones. On
  held-out songs it scored frame F1 0.41 with 24% wrong pitches;
  basic-pitch scores 0.62 with 13.5%. The confidence floor (0.3) was chosen
  on the tuning songs: best F1 with ≤ 10% wrong pitches there.
- **Onset strength is read just after each onset.** Onsets are backtracked
  to the start of the attack, the weakest point. Reading the strength there
  rejected every real attack: drums scored 0 and bass attacks 0.15. Fixing
  it took drums to 0.92 and bass attacks to 0.50.
- **Melody and bass have separate settings.** Tuning them together on the
  bench's lead line (a poor stand-in for singing) made bass worse.
- **Tuning on 10 songs overfit** (better there, worse held out). The tuning
  set is 40 songs.
- **A bench without distortion is misleading.** Settings tuned on clean
  comping played distortion overtones as chord notes on real rock songs.
  The bench now has distorted power chords.
- **Harmony's remaining errors are mostly octaves** (3.2.0 analysis,
  `bench/_fp.py`-style breakdown on the tuning songs): of the note-time not
  in the answer key, 13.4 points are the right note an octave off, 6.2 are
  ring after the chord ended, 5 are truly wrong notes. Of the missed
  note-time, 57% has the same note playing in another octave. These sound
  far less wrong than a wrong pitch class.
- **Notes start at the attack heard in their stem (3.3.0).** Against the
  answer key, bass and lead notes started 38–41 ms late (median; 62% more
  than 30 ms late) while drums landed 13 ms early, so bass and drums were
  ~50 ms apart. On real songs, chord notes started 44 ms after the guitar
  stem's pick attacks and sung notes 35 ms after the vocal stem's attacks
  (`bench/_lag.py`). Moving each start to the closest attack in its own
  stem (up to 120 ms back for lines, 140 ms for chords) beat a constant
  shift (which only fits the bench's samples) and kept pitch accuracy:
  held-out bass attack F1 0.50 → 0.64, harmony 0.42 → 0.48, chord notes
  more than 30 ms late 42% → 21%.
- **The rhythm guitar keeps sounding (3.5.0).** On Basket Case at 0:09–0:11
  the guitar chugs B♭ power-chord eighths without a break, but whole strums
  came out at basic-pitch confidence 0.27–0.29, just under the 0.30 bar,
  so the chiptune went silent for 130 ms at a time; basic-pitch also split
  strums into fragments shorter than 60 ms, which were dropped. Over the 8
  real songs the chord voice was silent 12.7% of the time the guitar stem
  was loud and missed 8.5% of its strums (`bench/_hyst.py real`). Three
  rules, each measured: (1) fragments touching a note of the same pitch
  with no strum at the joint are part of it; (2) where no confident chord
  note sounds, a note at confidence ≥ 0.2 fills in if the same pitch was
  played confidently within 0.5 s; (3) a re-struck pitch ends the previous
  note of that pitch (no doubled voice; chugs stay separate strums). Now
  silent 3.7% of the loud guitar time, 3.4% of strums missed; 92.7% of
  chord note-time is in the guitar stem's 3 strongest pitch classes (93.7%
  before). Held-out: F1 0.636 → 0.660, attack F1 0.475 → 0.535, wrong
  pitch 13.2% → 13.4%. Real songs: coverage 0.891 → 0.907; the mix chroma
  hit dips 0.837 → 0.831 because more guitar note-time is played and a
  power chord's fifth is often not among a rock mix's 3 strongest pitch
  classes. Rejected: the lower bar everywhere, or only on
  strums (wrong pitch 12–15% on the tuning songs, over the 10% cap), and
  allowing the guitar down to E♭2/D2 for down-tuned bands (no strums
  regained, bench slightly worse).
- **Major thirds two octaves over the bass are a leak (3.3.0).** Over the
  real songs, chord notes a major third above the bass sit at exactly +28
  semitones 67% of the time (82% on Basket Case): the bass's 5th harmonic
  left in the guitar stem, not a played third (punk power chords have no
  third). Dropping such notes when quiet (confidence ≤ 0.5) took major
  thirds from 6.0% to 2.9% of chord note-time on real songs; on the bench,
  where real piano thirds sit there too, frame F1 moved 0.682 → 0.675.
- **Rejected: dropping notes the mix's chroma does not support.** Wrong
  pitches stayed at 9.5–10% while recall fell (0.71 → 0.59–0.65): the wrong
  notes are octave errors, which chroma cannot see.
- **Rejected: dropping octave "ghosts"** (a note under a stronger note an
  octave away). Every setting traded recall for precision with no F1 gain.
- **Rejected: YourMT3+** (YPTF.MoE+Multi, the strongest open multi-
  instrument transcriber, 2024–25). On Basket Case, judged against each
  stem's own spectrum, its guitar notes matched the guitar stem's pitch
  classes 69% of the time (basic-pitch 89%) and it left 52% of the guitar
  stem's pitched moments silent (basic-pitch 14%); its bass covered 36% of
  the bass stem (pYIN 86%). On the vocal stem it was no better than pYIN.
  It is trained on clean synthetic multitracks; distorted punk guitars are
  far from that.

**Melody.** The bench has no singing, so the sung melody is checked on real
songs (§4): vibrato-proof smoothing, about 46 ms to commit to a new pitch,
notes from 50 ms, and only clear attacks start a new syllable. The
instrumental fallback (pYIN on the accompaniment's
predominant line) is weak: frame F1 0.25 on the bench. See §5.

- **Semitone choice for off-centre sung notes (3.4.0).** About 1 in 5 sung
  notes sits more than 30 cents from the semitone it rounds to, and for
  those the recording had the rounded pitch only 55% of the time
  (`bench/_cents.py`). A singer between D and E♭ over an E♭ chord meant E♭;
  rounding to D gives a semitone clash, the most audible wrong note. Two
  independent sources decide: the band's chroma (guitar, piano, other and
  bass stems, no voice) over the note, and the singer's own use of each pitch
  class in their in-tune notes (the song's key, from the voice alone). When
  the band favours the other semitone 2×, the singer's key agrees on 71–100%
  of notes per song (`bench/_keysnap.py`); the note moves only when both
  agree. On the 8 real songs this changed 148 of 4,428 sung notes (2–5% per
  song, timing untouched); over those notes the recording's chroma has the
  new pitch 90% of the time vs 43% for the old one (`bench/_semi_cmp.py`;
  the band is part of that mix, so this check leans the rule's way, and the
  singer's-key agreement is the independent part). The bench has no singing,
  so it is unaffected.
- **Not done: folding sung slides into the note they lean on.** Short
  sung notes stuck to a neighbour with no syllable between are half absent
  from the mix, but folding them moved the mix check only 41% → 48%: too
  little evidence to change 500–1,000 notes (`bench/_glide.py`).

## 4. Measured on real recordings

There is no answer key for a real song. `bench/real_songs.py` runs the
production path on real recordings, reports these checks, and renders
listening files:

- **Chroma hit:** share of note-time whose pitch class is among the
  recording's 3 strongest at that moment. It is octave-free.
- **Coverage:** share of clearly tonal moments where the recording's main
  pitch class is played.
- **Per voice:** share of the song each voice is sounding, and median note
  length (continuity).

```bash
bench/dock.sh bench/real_songs.py   # → bench/listen/<song>_chip.mp3 and <song>_overlay.mp3
```

Measured 2026-12-10, algorithm 3.5.0. The "share sounding" columns are the
share of the song each voice is playing. Time excludes Demucs (15–25 s).

| recording | chroma hit | coverage | melody | harmony | bass | drum hits | time |
|---|---|---|---|---|---|---|---|
| Green Day — Basket Case | 0.900 | 0.946 | 43% | 97% | 71% | 886 | 92 s |
| Green Day — American Idiot | 0.754 | 0.724 | 42% | 80% | 62% | 1291 | 68 s |
| Green Day — Boulevard of Broken Dreams | 0.815 | 0.949 | 52% | 97% | 80% | 903 | 100 s |
| Sum 41 — Walking Disaster | 0.815 | 0.945 | 74% | 96% | 90% | 1573 | 109 s |
| Sum 41 — In Too Deep | 0.789 | 0.872 | 63% | 92% | 68% | 1213 | 67 s |
| blink-182 — All the Small Things | 0.866 | 0.964 | 51% | 98% | 92% | 938 | 51 s |
| The Offspring — Self Esteem | 0.857 | 0.897 | 67% | 71% | 86% | 1713 | 85 s |
| Weezer — Buddy Holly | 0.855 | 0.960 | 69% | 97% | 92% | 728 | 48 s |
| **mean, 3.5.0** | **0.831** | **0.907** | | | | | |
| mean, 3.4.0 (before the rhythm-guitar fill) | 0.837 | 0.891 | | | | | |
| mean, 3.3.0 (before the semitone choice) | 0.836 | 0.891 | | | | | |
| mean, 3.2.0 (RMVPE melody, no attack snapping) | 0.835 | 0.877 | | | | | |
| mean, 3.1.0 (pYIN melody) | 0.844 | 0.874 | | | | | 101–229 s |
| mean, 3.0.0 (full mix only) | 0.871 | 0.441 | | | | none | |

**Melody, 3.1.0 (pYIN) vs 3.2.0 (RMVPE)**, judged on the vocal stem's own
chroma, which neither pitch tracker produced. "Agrees" is the share of
melody note-time whose pitch class is among the vocal stem's 2 strongest;
"covers" is the share of clearly sung moments the melody is playing.

| mean of 8 songs | notes | agrees with the vocal stem | covers the singing | agrees with the mix |
|---|---|---|---|---|
| pYIN (3.1.0) | 409 | 0.870 | 0.741 | 0.713 |
| RMVPE (3.2.0) | 554 | **0.887** | **0.833** | 0.706 |

RMVPE is better on every one of the 8 songs on both vocal-stem checks: 35%
more of the sung notes, at slightly higher agreement. The small drop in the
mix chroma hit above is the extra melody notes: a voice is often not among
the 3 loudest pitch classes of a rock mix.

3.1.0 covers twice as much of each song as 3.0.0, at nearly the same pitch
accuracy. On Basket Case the melody now covers 91% of the clearly sung time
(3.0.0 played the singer's line 43% of the time, in 0.13 s blips).

**Timing on real songs** (`bench/_lag.py`): share of notes starting more
than 30 ms after the closest attack in their own stem.

| | melody | bass | harmony | drums |
|---|---|---|---|---|
| 3.2.0 | 53% | 28% | 60% | 1% |
| 3.3.0 | 30% | 13% | 3% | 1% |

The same `supported` / `coverage` self-check is stored in every chiptune as
`chiptune_data.accuracy`.

## 5. Known limits and next steps

- **Instrumental songs.** Without vocals the melody comes from the
  accompaniment's predominant line, which is weak (bench frame F1 0.25). A
  better source would be basic-pitch's top line on the guitar/piano stems,
  measured on the bench's lead line.
- **Harmony vs the vocals.** The mix's chroma includes the singer, so
  per-voice chroma hit understates harmony a little on real songs.
- **Speed.** About 1–2 minutes per song after Demucs. The bass's pYIN now
  dominates; running it at a lower sample rate is the obvious saving.
- **Harmony octaves.** Most of harmony's remaining errors are the right note
  in the wrong octave (§3). Two simple filters did not help; a fix needs a
  better guitar transcriber, not a filter.
- **Tabs** still use the ML path (Demucs guitar stem → basic-pitch)
  unchanged. They are next in line for the same measured approach.
