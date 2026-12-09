import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { exchangeSpotifyCode } from "../api/auth";
import { errorDetail } from "../api/client";
import { ME_KEY } from "../hooks/useAuth";
import { takeSpotifyReturn } from "../lib/safeNext";
import PixelSprite from "../components/PixelSprite";
import { SPRITES } from "../lib/sprites";

/** Login error codes the backend may send back from the exchange. */
const KNOWN_ERRORS = new Set(["oauth_failed", "state_invalid", "already_linked", "provider_disabled"]);

/**
 * Spotify's redirect target. POSTs `{code, state}` to `/auth/exchange`
 * (unchanged contract), then goes back to wherever the sign-in or the
 * "Connect Spotify" link started from.
 */
export default function Callback() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const called = useRef(false);

  useEffect(() => {
    if (called.current) return;
    called.current = true;

    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");
    const state = params.get("state");
    const error = params.get("error");
    const { next, linking } = takeSpotifyReturn();
    // A failed link goes back to the account page, where you started.
    const fail = (codeName: string) =>
      navigate(linking ? `/account?error=${codeName}` : `/login?error=${codeName}`, { replace: true });

    if (error || !code || !state) {
      fail("spotify");
      return;
    }

    exchangeSpotifyCode(code, state)
      .then((me) => {
        queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
        queryClient.setQueryData(ME_KEY, me);
        navigate(linking && next === "/" ? "/account" : next, { replace: true });
      })
      .catch((err: unknown) => {
        const detail = errorDetail(err);
        fail(detail && KNOWN_ERRORS.has(detail) ? detail : "exchange");
      });
  }, [navigate, queryClient]);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-base" role="status">
      <PixelSprite sprite={SPRITES.pick} className="h-10 w-10 text-accent pix-bob" />
      <span className="font-pixel text-[9px] text-secondary">Connecting…</span>
    </div>
  );
}
