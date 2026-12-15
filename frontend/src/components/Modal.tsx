import { useEffect, useRef, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import type { Accent } from "./pixel";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface ModalProps {
  open: boolean;
  onClose: () => void;
  /** id of the element that names the dialog. */
  labelledBy: string;
  /** id of the element that describes it. */
  describedBy?: string;
  /** Focused on open; defaults to the first focusable element. */
  initialFocusRef?: RefObject<HTMLElement | null>;
  accent?: Accent;
  children: ReactNode;
}

/**
 * The rig's one modal unit. Accessible by construction:
 * - `role="dialog"` + `aria-modal`, named and described by the caller's ids;
 * - the app behind it is made `inert` (so screen readers and Tab can't leave),
 *   and Tab / Shift+Tab also wrap inside the dialog explicitly;
 * - Esc and a click on the backdrop close it;
 * - focus returns to whatever opened it.
 */
export default function Modal({
  open,
  onClose,
  labelledBy,
  describedBy,
  initialFocusRef,
  accent = "accent",
  children,
}: ModalProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    const root = document.getElementById("root");
    root?.setAttribute("inert", "");
    root?.setAttribute("aria-hidden", "true");
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const focusFirst = () => {
      const panel = panelRef.current;
      if (!panel) return;
      const target =
        initialFocusRef?.current ?? panel.querySelector<HTMLElement>(FOCUSABLE) ?? panel;
      target.focus();
    };
    // Effects run after commit, so the portal is already in the DOM.
    focusFirst();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const panel = panelRef.current;
      if (!panel) return;
      const items = [...panel.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
        (el) => el.offsetParent !== null || el === document.activeElement
      );
      if (items.length === 0) {
        e.preventDefault();
        panel.focus();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || !panel.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !panel.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);

    return () => {
      document.removeEventListener("keydown", onKey);
      root?.removeAttribute("inert");
      root?.removeAttribute("aria-hidden");
      document.body.style.overflow = prevOverflow;
      // Give focus back to the control that opened us, if it still exists.
      if (opener && document.contains(opener)) opener.focus();
    };
  }, [open, initialFocusRef]);

  if (!open) return null;

  const bracket = accent === "chip" ? "border-chip" : "border-accent";

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center p-4 sm:items-center">
      <div
        aria-hidden
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={() => onCloseRef.current()}
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        aria-describedby={describedBy}
        tabIndex={-1}
        className="pix-rise relative w-full max-w-sm border border-theme bg-elevated p-6 text-primary shadow-2xl focus:outline-none"
      >
        <span aria-hidden className={`absolute left-0 top-0 h-2.5 w-2.5 border-l border-t ${bracket} opacity-80`} />
        <span aria-hidden className={`absolute bottom-0 right-0 h-2.5 w-2.5 border-b border-r ${bracket} opacity-80`} />
        {children}
      </div>
    </div>,
    document.body
  );
}
