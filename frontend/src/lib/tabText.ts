import type { TabData, TabSection } from "../types";

/** Tabs as plain text: used on the tab page and in the .txt download. */

const BEATS_PER_MEASURE = 16; // sixteenth-note slots

function renderSlot(fret: number | null): string {
  if (fret === null) return "---";
  return String(fret).padEnd(3, "-");
}

/** One section as ASCII tab. `strings` is high e first. */
export function renderSection(section: TabSection, strings: string[]): string {
  return strings
    .map((stringName, i) => {
      const stringNum = strings.length - i;
      return (
        `${stringName}|` +
        section.measures
          .map((measure) => {
            const slots: (number | null)[] = Array(BEATS_PER_MEASURE).fill(null);
            measure.notes
              .filter((n) => n.string === stringNum)
              .forEach((n) => {
                const beat = n.beat ?? 0;
                const idx = Math.min(beat, BEATS_PER_MEASURE - 1);
                if (slots[idx] === null) slots[idx] = n.fret;
              });
            return slots.map(renderSlot).join("");
          })
          .join("|") +
        "|\n"
      );
    })
    .join("");
}

export function buildTabText(tab: TabData, title?: string, artist?: string): string {
  const header = [
    title && artist ? `${title} — ${artist}` : title ?? artist ?? "Guitar Tab",
    `Tuning: ${(tab.tuning ?? []).join(" ")}   BPM: ${tab.bpm}`,
    "",
  ].join("\n");

  const guitars = tab.guitars ?? (tab.sections ? [{ name: "Guitar", sections: tab.sections }] : []);
  const strings = (tab.tuning ?? []).slice().reverse();

  return (
    header +
    guitars
      .map((g) =>
        (guitars.length > 1 ? `\n── ${g.name} ──\n` : "") +
        g.sections
          .map((s) => `\n${s.name}\n${renderSection(s, strings)}`)
          .join("")
      )
      .join("\n")
  );
}
