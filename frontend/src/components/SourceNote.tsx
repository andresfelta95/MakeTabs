import { Icon, Tag } from "pixelkit";
import type { SourceInfo } from "../types";

/** Where a tab came from, and so how far to trust it. */
export default function SourceNote({ source, info }: { source?: string | null; info?: SourceInfo | null }) {
  if (source === "lacuerda") {
    const moved = info?.transpose
      ? ` Moved ${info.transpose > 0 ? "+" : ""}${info.transpose} to match the recording.`
      : "";
    return (
      <p className="source-note">
        <Tag>Chords</Tag>
        <span>
          {info?.url ? (
            <a href={info.url} target="_blank" rel="noopener noreferrer" className="text-link">
              La Cuerda{info.version ? `, version ${info.version}` : ""} <Icon name="external" />
            </a>
          ) : (
            "From La Cuerda"
          )}
          , timed against the recording.{moved}
        </span>
      </p>
    );
  }
  if (source === "ml") {
    return (
      <p className="source-note">
        <Icon name="info" />
        <span>MakeTabs wrote this down from the recording. It may not match: expect some wrong notes and timing.</span>
      </p>
    );
  }
  return null;
}
