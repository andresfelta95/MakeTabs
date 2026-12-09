import type { ChordSheetSection } from "../types";

/** The chord sheet as the transcriber wrote it: chords over lyrics, riffs as ASCII tab. */
export default function ChordSheet({ sections, sourceUrl }: { sections: ChordSheetSection[]; sourceUrl?: string }) {
  if (!sections.length) return null;
  return (
    <section aria-labelledby="chord-sheet-heading" className="border border-theme bg-card p-4">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h3 id="chord-sheet-heading" className="font-pixel text-[9px] text-primary">
          Chord sheet
        </h3>
        {sourceUrl && (
          <a href={sourceUrl} target="_blank" rel="noopener noreferrer" className="text-xs text-secondary hover:text-chip">
            from La Cuerda ↗
          </a>
        )}
      </div>
      <div className="space-y-5 overflow-x-auto">
        {sections.map((s, si) => (
          <div key={si}>
            <p className="mb-1 font-pixel text-[8px] uppercase tracking-wider text-accent">{s.name}</p>
            <pre className="font-mono text-[13px] leading-snug text-primary">
              {s.items.map((it, ii) =>
                it.kind === "tab" ? (
                  <span key={ii} className="block py-1 text-secondary">
                    {it.rows.join("\n")}
                  </span>
                ) : (
                  <span key={ii} className="block">
                    {it.chords && <span className="block font-semibold text-chip">{it.chords}</span>}
                    {it.lyric && <span className="block">{it.lyric}</span>}
                  </span>
                ),
              )}
            </pre>
          </div>
        ))}
      </div>
    </section>
  );
}
