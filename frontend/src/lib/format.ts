/** 83.4 → "1:23" */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** A track's length, or nothing when unknown. */
export function trackLength(ms: number | null | undefined): string | undefined {
  return ms ? clock(Math.round(ms / 1000)) : undefined;
}
