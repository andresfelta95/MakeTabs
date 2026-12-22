import { Icon, Panel } from "pixelkit";
import type { ChordSheetSection } from "../types";

/** The chord sheet as its author wrote it: chords over lyrics, riffs as text tab. */
export default function ChordSheet({ sections, sourceUrl }: { sections: ChordSheetSection[]; sourceUrl?: string }) {
  if (!sections.length) return null;
  return (
    <Panel
      level={2}
      title="Chords and lyrics"
      className="chord-sheet"
      actions={
        sourceUrl && (
          <a href={sourceUrl} target="_blank" rel="noopener noreferrer" className="text-link">
            From La Cuerda <Icon name="external" />
          </a>
        )
      }
    >
      <div className="chord-paper" tabIndex={0} role="region" aria-label="Chords and lyrics">
        {sections.map((s, i) => (
          <section key={i}>
            <h3 className="tab-section-name">{s.name}</h3>
            <pre className="pk-mono">
              {s.items.map((item, j) =>
                item.kind === "tab" ? (
                  <span key={j} className="riff">
                    {item.rows.join("\n")}
                  </span>
                ) : (
                  <span key={j}>
                    {item.chords && <b>{item.chords}</b>}
                    {item.lyric && <span>{item.lyric}</span>}
                  </span>
                )
              )}
            </pre>
          </section>
        ))}
      </div>
    </Panel>
  );
}
