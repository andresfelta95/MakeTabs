interface Step {
  id: string;
  label: string;
  note?: string;
}

/** Written down from the recording. */
const FROM_RECORDING: Step[] = [
  { id: "downloading", label: "Getting the recording" },
  { id: "separating", label: "Separating the guitar", note: "This can take a few minutes" },
  { id: "detecting", label: "Listening for a guitar" },
  { id: "transcribing", label: "Writing down the notes" },
  { id: "building", label: "Building the tab" },
];

/** Chords from a chord sheet, timed against the recording. */
const FROM_CHORD_SHEET: Step[] = [
  { id: "downloading", label: "Getting the recording" },
  { id: "analyzing", label: "Matching the chords to the song" },
  { id: "building", label: "Building the tab" },
  { id: "synthesizing_audio", label: "Recording the parts" },
];

const LOOKING = ["searching_lacuerda", "fetching_lacuerda"];

/** True for the steps that only a tab from a chord sheet has. */
export const isChordStep = (step: string | null) => step === "analyzing" || step === "synthesizing_audio";

/**
 * The steps of a job, in order, and the one it is at. The server only says the
 * current step, so the caller remembers whether it has seen a chord-sheet one.
 */
export function jobSteps(step: string | null, chords = isChordStep(step)): { steps: Step[]; current: string } {
  const looking = !!step && LOOKING.includes(step);
  const first: Step = { id: "start", label: looking ? "Looking for a chord sheet" : "Waiting in line" };
  const rest = chords ? FROM_CHORD_SHEET : FROM_RECORDING;
  return { steps: [first, ...rest], current: rest.some((s) => s.id === step) ? step! : "start" };
}

/** What a job is doing, in a few words. */
export function stepLabel(step: string | null): string {
  const { steps, current } = jobSteps(step);
  return steps.find((s) => s.id === current)!.label;
}
