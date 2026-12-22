import type { SourceInfo } from "../types";

/**
 * Says where a tab or 16-bit remake came from:
 *  - transcribed: a 16-bit song transcribed by MakeTabs from the full recording,
 *                 keeping only notes the audio proves
 *  - lacuerda:    a La Cuerda chord sheet, timed against the recording (links to it)
 *  - ml:          a tab transcribed from the separated guitar, which can be noticeably off
 */
export default function SourceBadge({ source, info }: { source?: string | null; info?: SourceInfo | null }) {
  const base = "flex shrink-0 items-center gap-1.5 border px-2 py-1 font-pixel text-[8px]";
  if (source === "transcribed") {
    return (
      <span
        className={`${base} border-chip/40 text-chip`}
        title="Transcribed by MakeTabs from the recording. Only notes the audio clearly contains are kept, at the times they are played."
      >
        Transcribed from the recording
      </span>
    );
  }
  if (source === "lacuerda") {
    const moved = info?.transpose ? ` · moved ${info.transpose > 0 ? "+" : ""}${info.transpose} to match the recording` : "";
    const title = `Chords from La Cuerda${info?.version ? ` (version ${info.version})` : ""}, timed against the recording${moved}`;
    const label = "Chords · La Cuerda";
    return info?.url ? (
      <a
        href={info.url}
        target="_blank"
        rel="noopener noreferrer"
        className={`${base} border-chip/40 text-chip hover:bg-chip/10`}
        title={title}
      >
        {label} ↗
      </a>
    ) : (
      <span className={`${base} border-chip/40 text-chip`} title={title}>
        {label}
      </span>
    );
  }
  if (source === "ml") {
    return (
      <span
        className={`${base} border-amber-500/50 bg-amber-500/10 text-amber-500`}
        title="Transcribed from the separated guitar track. Expect wrong notes and timing."
      >
        Auto-transcribed · may not match
      </span>
    );
  }
  return null;
}
