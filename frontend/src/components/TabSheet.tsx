import { forwardRef, memo, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import { useMotion } from "pixelkit";
import { SLOTS, type Bar, type Part, type Section } from "../lib/timeline";
import type { SongPlayer } from "../lib/songPlayer";

export interface SheetHandle {
  /** Marks what is playing. Called on every frame, so it writes to the page directly. */
  show: (player: SongPlayer) => void;
}

interface TabSheetProps {
  part: Part;
  /** Names of the strings, low E first. */
  tuning: string[];
  onSeek: (time: number) => void;
  /** How far down the window the player reaches when it sticks to the top. */
  covered: () => number;
}

/** A bar needs about this much room for sixteen places. */
const BAR_WIDTH = 270;
const NAMES_WIDTH = 24;
/** After you scroll by hand, the page follows the music again a little later. */
const HANDS_OFF_MS = 5000;

const left = (part: number) => `${2 + part * 96}%`;

const TabSheet = forwardRef<SheetHandle, TabSheetProps>(function TabSheet({ part, tuning, onSeek, covered }, ref) {
  const sheet = useRef<HTMLDivElement>(null);
  const [columns, setColumns] = useState(1);
  const motion = useMotion();
  const live = useRef({ bar: null as HTMLElement | null, row: null as Element | null, scrolled: -HANDS_OFF_MS }).current;

  useLayoutEffect(() => {
    const el = sheet.current!;
    const measure = () => setColumns(Math.max(1, Math.floor((el.clientWidth - NAMES_WIDTH - 24) / BAR_WIDTH)));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const byHand = () => {
      live.scrolled = performance.now();
    };
    window.addEventListener("wheel", byHand, { passive: true });
    window.addEventListener("touchmove", byHand, { passive: true });
    return () => {
      window.removeEventListener("wheel", byHand);
      window.removeEventListener("touchmove", byHand);
    };
  }, [live]);

  useImperativeHandle(
    ref,
    () => ({
      show(player) {
        const { time, state, song } = player;
        const n = Math.floor(time / song.barLength + 1e-6) + 1;
        const bar = state === "stopped" ? null : (sheet.current?.querySelector<HTMLElement>(`[data-bar="${n}"]`) ?? null);
        if (live.bar && live.bar !== bar) {
          live.bar.removeAttribute("data-now");
          live.bar.querySelectorAll("[data-on]").forEach((el) => el.removeAttribute("data-on"));
        }
        live.bar = bar;
        if (!bar) {
          live.row = null;
          return;
        }
        bar.setAttribute("data-now", "");
        const at = (time - (n - 1) * song.barLength) / song.barLength;
        bar.querySelector<HTMLElement>(".bar-head")!.style.left = left(at);
        bar.querySelectorAll<HTMLElement>("[data-from]").forEach((el) => {
          el.toggleAttribute("data-on", time >= Number(el.dataset.from) - 0.02 && time < Number(el.dataset.to));
        });
        // Keep the row that plays in view, with the next one below it.
        const row = bar.parentElement!;
        if (state !== "playing" || row === live.row) return;
        if (performance.now() - live.scrolled < HANDS_OFF_MS) return;
        live.row = row;
        const box = row.getBoundingClientRect();
        const top = covered();
        if (box.top >= top && box.bottom + box.height * 0.8 <= window.innerHeight) return;
        window.scrollBy({ top: box.top - top - 20, behavior: motion ? "smooth" : "auto" });
      },
    }),
    [live, covered, motion]
  );

  return (
    <div
      ref={sheet}
      className="sheet"
      role="region"
      aria-label={`${part.name} tab`}
      // For the mouse and touch; the position slider does the same with the keyboard.
      onClick={(e) => {
        const bar = (e.target as Element).closest<HTMLElement>("[data-bar]");
        if (bar) onSeek(Number(bar.dataset.time));
      }}
    >
      {part.sections.map((section, i) => (
        <section key={i} className="tab-section">
          <h2 className="tab-section-name">{sameName(section) ? section.lyrics!.name : section.name}</h2>
          {section.lyrics && (
            <div className="lyrics">
              {!sameName(section) && <p className="lyrics-name">{section.lyrics.name}</p>}
              <p>{section.lyrics.text}</p>
            </div>
          )}
          {rows(section.bars, columns).map((bars) => (
            <Row key={bars[0].n} bars={bars} columns={columns} tuning={tuning} />
          ))}
        </section>
      ))}
    </div>
  );
});

export default TabSheet;

/** "Verse" of the tab and "Verse 1" of the words: one heading is enough. */
const sameName = ({ name, lyrics }: Section) => !!lyrics?.name.toLowerCase().startsWith(name.toLowerCase());

function rows(bars: Bar[], columns: number): Bar[][] {
  const out: Bar[][] = [];
  for (let i = 0; i < bars.length; i += columns) out.push(bars.slice(i, i + columns));
  return out;
}

interface RowProps {
  bars: Bar[];
  columns: number;
  tuning: string[];
}

const Row = memo(
  function Row({ bars, columns, tuning }: RowProps) {
    return (
      <div className="tab-row" style={{ gridTemplateColumns: `${NAMES_WIDTH}px repeat(${columns}, minmax(0, 1fr))` }}>
        <div className="strings pk-mono" aria-hidden>
          {[...tuning].reverse().map((name, i) => (
            <span key={i} style={{ top: `${i * 20}%` }}>
              {name}
            </span>
          ))}
        </div>
        {bars.map((bar) => (
          <div key={bar.n} className="bar" data-bar={bar.n} data-time={bar.from} role="img" aria-label={describe(bar)}>
            <span className="bar-n pk-mono">{bar.n}</span>
            <div className="bar-lines">
              {bar.notes.map((n, i) => (
                <span
                  key={i}
                  data-from={n.from}
                  data-to={n.to}
                  style={{ left: left(n.slot / SLOTS), top: `${(6 - n.string) * 20}%` }}
                >
                  {n.fret}
                </span>
              ))}
              <i className="bar-head" />
            </div>
          </div>
        ))}
      </div>
    );
  },
  // The bars are cut anew on every render, but they are the same bars.
  (a, b) =>
    a.columns === b.columns && a.tuning === b.tuning && a.bars.length === b.bars.length && a.bars[0] === b.bars[0]
);

/** For screen readers; strings count from the thin one, as guitarists do. */
function describe(bar: Bar): string {
  if (!bar.notes.length) return `Bar ${bar.n}: rest`;
  const notes = [...bar.notes].sort((a, b) => a.slot - b.slot || a.string - b.string);
  return `Bar ${bar.n}: ${notes.map((n) => `string ${7 - n.string} fret ${n.fret}`).join(", ")}`;
}
