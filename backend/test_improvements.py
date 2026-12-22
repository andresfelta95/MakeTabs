"""Quick functional checks for the beat grid and ML tab helpers.

Run inside the backend image:
  docker run --rm -v .:/app -w /app --entrypoint python compose-maketabs-backend test_improvements.py
"""

import numpy as np

failures = []


def check(name, cond, detail=""):
    status = "ok" if cond else "FAIL"
    print(f"[{status}] {name} {detail}")
    if not cond:
        failures.append(name)


# ── BeatGrid ─────────────────────────────────────────────────────────────────
from app.services.beat_grid import BeatGrid

# Drifting tempo: beats slow down from 0.50s to 0.55s intervals.
intervals = np.linspace(0.50, 0.55, 400)
beat_times = np.concatenate([[0.0], np.cumsum(intervals)])
grid = BeatGrid(beat_times, duration_s=float(beat_times[-1]))

# An onset exactly on beat 300 must land on slot (300*4) regardless of drift.
m, s = grid.slot(float(beat_times[300]))
check("BeatGrid drift-proof slot", (m, s) == (300 * 4 // 16, (300 * 4) % 16), f"got {(m, s)}")

# The old constant-BPM grid would misplace this onset badly.
const_measure = int(beat_times[300] / (4 * 60.0 / grid.bpm))
check("BeatGrid beats old grid", const_measure != 300 * 4 // 16,
      f"old-grid measure {const_measure} vs true {300 * 4 // 16}")

# Midpoint between two beats → odd slot.
mid = (beat_times[10] + beat_times[11]) / 2
m, s = grid.slot(float(mid))
check("BeatGrid subdivision", (m * 16 + s) == 10 * 4 + 2, f"got global slot {m * 16 + s}")

# Duration in slots is tempo-relative.
d = grid.duration_slots(float(beat_times[20]), float(beat_times[22]))
check("BeatGrid duration", abs(d - 8.0) < 0.01, f"got {d:.3f}")


# ── Viterbi fingering ────────────────────────────────────────────────────────
from app.services.audio_pipeline import _assign_positions, _candidates

# A run up the D major scale around 7th position. Greedy would bounce to fret 0
# wherever an open-string pitch appears; Viterbi should stay in position.
pitches = [62, 64, 66, 67, 69, 71, 73, 74, 73, 71, 69, 67, 66, 64, 62]
pos = _assign_positions(pitches)
check("Viterbi returns all", len(pos) == len(pitches))
check("Viterbi valid candidates", all(p in _candidates(pt) for p, pt in zip(pos, pitches)))
fretted = [f for (_, f) in pos if f > 0]
max_jump = max(abs(a - b) for a, b in zip(fretted, fretted[1:]))
check("Viterbi hand stays put", max_jump <= 3, f"max fret jump {max_jump}")

# Same pitch repeated → same position.
pos2 = _assign_positions([64, 64, 64])
check("Viterbi stable on repeats", len(set(pos2)) == 1, f"got {pos2}")


# ── ML tab sections: empty chunks kept, grid placement ───────────────────────
from app.services.audio_pipeline import _build_sections

const_grid = BeatGrid(np.arange(0.0, 120.0, 0.5), duration_s=120.0)  # 120 BPM, 60 measures
# notes: [start, end, pitch, velocity]; one note at t=0, one much later (measure 30)
events = np.array([
    [0.0, 0.5, 64, 0.8, 0],
    [60.0, 60.5, 67, 0.8, 0],
], dtype=object)
sections = _build_sections(events, const_grid)
total_m = sum(len(s["measures"]) for s in sections)
check("Tab sections cover full song", total_m == const_grid.total_measures, f"got {total_m}")
# note 2 at t=60s → beat 120 → measure 30
notes_m30 = sections[30 // 4]["measures"][30 % 4]["notes"]
check("Tab note lands in measure 30", len(notes_m30) == 1, f"got {notes_m30}")



print()
if failures:
    print(f"{len(failures)} FAILURES: {failures}")
    raise SystemExit(1)
print("ALL CHECKS PASSED")
