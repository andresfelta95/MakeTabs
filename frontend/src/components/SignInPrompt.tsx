import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import Modal from "./Modal";
import PixelSprite from "./PixelSprite";
import { SpotifyIcon } from "./BrandIcons";
import { SPRITES, type Sprite } from "../lib/sprites";
import { onAuthPrompt, type PromptReason } from "../lib/authEvents";
import { loginHref, rememberSpotifyReturn, safeNext } from "../lib/safeNext";
import { providerLinkUrl } from "../api/auth";
import { ME_KEY } from "../hooks/useAuth";

/** "expired" is ours: an auth_required 401 for someone we thought was signed in. */
type Reason = PromptReason | "expired";

interface PromptApi {
  /** Open the shared sign-in dialog. */
  open: (reason?: PromptReason) => void;
}

const PromptContext = createContext<PromptApi | null>(null);

export function useSignInPrompt(): PromptApi {
  const ctx = useContext(PromptContext);
  if (!ctx) throw new Error("useSignInPrompt must be used inside <SignInPromptProvider>");
  return ctx;
}

const COPY: Record<Reason, { tag: string; title: string; body: string; sprites: Sprite[] }> = {
  generate: {
    tag: "Guest mode",
    title: "Sign in to request songs",
    body: "Guests can play everything already in the library. To turn a new song into tabs or a 16-bit remake, sign in — email, Google or Spotify, no password.",
    sprites: [SPRITES.pick, SPRITES.cart],
  },
  folders: {
    tag: "Guest mode",
    title: "Sign in to save songs",
    body: "Folders live on your account. Sign in to start your own collection of tabs and 16-bit tracks.",
    sprites: [SPRITES.folder],
  },
  auth_required: {
    tag: "Guest mode",
    title: "Sign in to do that",
    body: "That part of the rig needs an account. Sign in — email, Google or Spotify, no password.",
    sprites: [SPRITES.amp],
  },
  expired: {
    tag: "Signed out",
    title: "Your session ended",
    body: "You were signed out — maybe from another device, or it timed out. Sign in again to pick up where you left off.",
    sprites: [SPRITES.amp],
  },
  spotify: {
    tag: "Spotify",
    title: "Connect Spotify",
    body: "Playlists come from your Spotify account. Link it once and your playlists show up on Home, ready to turn into tabs.",
    sprites: [SPRITES.cassette],
  },
};

/**
 * One shared, accessible "please sign in" dialog. Opened by every generate /
 * save-to-folder control a guest presses (via `useSignInPrompt().open()`), and
 * by the axios interceptor on 401 `auth_required` / 403 `spotify_not_linked`.
 */
export function SignInPromptProvider({ children }: { children: ReactNode }) {
  const [reason, setReason] = useState<Reason | null>(null);
  const location = useLocation();
  const queryClient = useQueryClient();

  const open = useCallback((r: PromptReason = "auth_required") => setReason(r), []);
  const close = useCallback(() => setReason(null), []);

  // Calls that came back 401 / 403 from anywhere in the app.
  useEffect(
    () =>
      onAuthPrompt((r) => {
        if (r === "auth_required" && queryClient.getQueryData(ME_KEY)) {
          // We thought you were signed in: the session is gone. Flip to guest.
          queryClient.setQueryData(ME_KEY, null);
          setReason("expired");
          return;
        }
        setReason(r);
      }),
    [queryClient]
  );

  // Navigating away is an answer too.
  useEffect(() => {
    setReason(null);
  }, [location.pathname]);

  const api = useMemo(() => ({ open }), [open]);
  const next = safeNext(`${location.pathname}${location.search}`);
  const copy = reason ? COPY[reason] : null;

  return (
    <PromptContext.Provider value={api}>
      {children}
      <Modal
        open={!!copy}
        onClose={close}
        labelledBy="signin-prompt-title"
        describedBy="signin-prompt-body"
      >
        {copy && (
          <div className="text-center">
            <div className="mb-4 flex items-center justify-center gap-3">
              {copy.sprites.map((s, i) => (
                <PixelSprite
                  key={i}
                  sprite={s}
                  className={`h-9 w-9 pix-bob ${s === SPRITES.cart ? "text-chip pix-glow-chip" : "text-accent pix-glow"}`}
                />
              ))}
            </div>
            <span className="inline-block border border-accent/40 bg-accent-soft px-2 py-1 font-pixel text-[8px] text-accent">
              {copy.tag}
            </span>
            <h2 id="signin-prompt-title" className="mt-3 text-xl font-bold text-primary">
              {copy.title}
            </h2>
            <p id="signin-prompt-body" className="mt-2 text-sm leading-relaxed text-secondary">
              {copy.body}
            </p>

            <div className="mt-6 flex flex-col gap-2">
              {reason === "spotify" ? (
                <a
                  href={providerLinkUrl("spotify", next)}
                  onClick={() => rememberSpotifyReturn(next, true)}
                  className="flex items-center justify-center gap-2 border border-accent bg-accent px-4 py-3 font-pixel text-[9px] text-on-accent transition hover:brightness-110"
                >
                  <SpotifyIcon className="h-4 w-4" />
                  Connect Spotify
                </a>
              ) : (
                <Link
                  to={loginHref(next)}
                  className="flex items-center justify-center gap-2 border border-accent bg-accent px-4 py-3 font-pixel text-[9px] text-on-accent transition hover:brightness-110"
                >
                  Sign in
                </Link>
              )}
              <button
                type="button"
                onClick={close}
                className="border border-theme px-4 py-2.5 font-pixel text-[8px] text-secondary transition-colors hover:border-accent/40 hover:text-primary"
              >
                {reason === "spotify" ? "Not now" : "Keep browsing"}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </PromptContext.Provider>
  );
}
