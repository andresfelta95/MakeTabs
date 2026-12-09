import { forwardRef, useImperativeHandle, useRef } from "react";

export const CODE_LENGTH = 6;

interface CodeInputProps {
  /** Exactly CODE_LENGTH entries, "" for an empty box. */
  digits: string[];
  onChange: (digits: string[]) => void;
  disabled?: boolean;
  invalid?: boolean;
  /** id of the element describing the field (instructions / error). */
  describedBy?: string;
}

export interface CodeInputHandle {
  focus: (index?: number) => void;
}

/**
 * Six single-digit boxes for the email code.
 *
 * Paste-friendly: pasting (or an OS autofill dropping) a whole code into any
 * box spreads it across all six. Typing advances, Backspace on an empty box
 * steps back, arrows move. The first box carries `autocomplete="one-time-code"`
 * so phones can offer the code from the email.
 */
const CodeInput = forwardRef<CodeInputHandle, CodeInputProps>(function CodeInput(
  { digits, onChange, disabled, invalid, describedBy },
  ref
) {
  const boxes = useRef<(HTMLInputElement | null)[]>([]);

  const focusBox = (i: number) => {
    const el = boxes.current[Math.max(0, Math.min(CODE_LENGTH - 1, i))];
    el?.focus();
    el?.select();
  };

  useImperativeHandle(ref, () => ({ focus: (i = 0) => focusBox(i) }));

  /** Write `text`'s digits starting at box `start`; returns the next box index. */
  const fill = (start: number, text: string): number => {
    const incoming = text.replace(/\D/g, "").split("");
    if (incoming.length === 0) return start;
    // A full code always fills from the first box, wherever it was pasted.
    const from = incoming.length >= CODE_LENGTH ? 0 : start;
    const next = [...digits];
    let i = from;
    for (const d of incoming) {
      if (i >= CODE_LENGTH) break;
      next[i++] = d;
    }
    onChange(next);
    return i;
  };

  return (
    <div
      role="group"
      aria-label="6-digit sign-in code"
      aria-describedby={describedBy}
      className="flex justify-center gap-1.5 sm:gap-2"
    >
      {digits.map((d, i) => (
        <input
          key={i}
          ref={(el) => {
            boxes.current[i] = el;
          }}
          value={d}
          disabled={disabled}
          inputMode="numeric"
          pattern="[0-9]*"
          autoComplete={i === 0 ? "one-time-code" : "off"}
          aria-label={`Digit ${i + 1} of ${CODE_LENGTH}`}
          aria-invalid={invalid || undefined}
          // maxLength stays above 1 so autofill / IME can drop a whole code in.
          maxLength={CODE_LENGTH}
          onFocus={(e) => e.target.select()}
          onChange={(e) => {
            const raw = e.target.value;
            if (raw === "") {
              const next = [...digits];
              next[i] = "";
              onChange(next);
              return;
            }
            // Typing over a selected digit gives one char; autofill gives many.
            const typed =
              raw.replace(/\D/g, "").length >= CODE_LENGTH || !d || raw.length === 1
                ? raw
                : raw.replace(d, "") || raw;
            const after = fill(i, typed);
            focusBox(after);
          }}
          onPaste={(e) => {
            e.preventDefault();
            focusBox(fill(i, e.clipboardData.getData("text")));
          }}
          onKeyDown={(e) => {
            if (e.key === "Backspace" && !d && i > 0) {
              e.preventDefault();
              const next = [...digits];
              next[i - 1] = "";
              onChange(next);
              focusBox(i - 1);
            } else if (e.key === "ArrowLeft") {
              e.preventDefault();
              focusBox(i - 1);
            } else if (e.key === "ArrowRight") {
              e.preventDefault();
              focusBox(i + 1);
            }
          }}
          className={`h-12 w-10 min-w-0 border bg-card text-center font-pixel text-base text-primary caret-accent
                      transition-colors focus:outline-none focus:ring-2 focus:ring-accent/40 disabled:opacity-50
                      sm:h-14 sm:w-12 sm:text-lg ${invalid ? "border-red-500/70" : d ? "border-accent/70" : "border-theme focus:border-accent/60"}`}
        />
      ))}
    </div>
  );
});

export default CodeInput;
