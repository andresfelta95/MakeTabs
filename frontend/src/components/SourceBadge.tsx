/**
 * Says where a tab or 16-bit remake came from. Songsterr output is the official
 * human-made tab; "ml" is the audio-transcription fallback used only when
 * Songsterr doesn't have the song, and it can be noticeably off.
 */
export default function SourceBadge({ source }: { source?: string | null }) {
  if (source === "songsterr") {
    return (
      <span
        className="flex shrink-0 items-center gap-1.5 border border-theme px-2 py-1 font-pixel text-[8px] text-secondary"
        title="Built from the official Songsterr tab"
      >
        Official tab
      </span>
    );
  }
  if (source === "ml") {
    return (
      <span
        className="flex shrink-0 items-center gap-1.5 border border-amber-500/50 bg-amber-500/10 px-2 py-1 font-pixel text-[8px] text-amber-500"
        title="Songsterr doesn't have this song, so it was transcribed from the recording. Expect wrong notes and timing."
      >
        Auto-transcribed · may not match
      </span>
    );
  }
  return null;
}
