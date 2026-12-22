import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Button, LinkButton, Modal } from "pixelkit";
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

const COPY: Record<Reason, { title: string; body: string }> = {
  generate: {
    title: "Sign in to ask for songs",
    body: "You can play every tab in the library without an account. To get the tab of a new song, sign in with your email, Google or Spotify. There is no password.",
  },
  folders: {
    title: "Sign in to save songs",
    body: "Folders live on your account. Sign in to start your own collection of tabs.",
  },
  auth_required: {
    title: "Sign in to do that",
    body: "You need an account for that. Sign in with your email, Google or Spotify. There is no password.",
  },
  expired: {
    title: "Your session ended",
    body: "You were signed out, maybe from another device, or it timed out. Sign in again to go on where you were.",
  },
  spotify: {
    title: "Connect Spotify",
    body: "Playlists come from your Spotify account. Link it once and your playlists show up on Home, ready to turn into tabs.",
  },
};

/**
 * One shared "please sign in" dialog. Opened by every control that needs an
 * account when a guest presses it (`useSignInPrompt().open()`), and by the
 * axios interceptor on 401 `auth_required` / 403 `spotify_not_linked`.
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
        title={copy?.title ?? ""}
        actions={
          <>
            <Button onClick={close}>{reason === "spotify" ? "Not now" : "Keep browsing"}</Button>
            {reason === "spotify" ? (
              <LinkButton
                kind="primary"
                href={providerLinkUrl("spotify", next)}
                onClick={() => rememberSpotifyReturn(next, true)}
              >
                Connect Spotify
              </LinkButton>
            ) : (
              <LinkButton kind="primary" icon="user" href={loginHref(next)}>
                Sign in
              </LinkButton>
            )}
          </>
        }
      >
        <p>{copy?.body}</p>
      </Modal>
    </PromptContext.Provider>
  );
}
