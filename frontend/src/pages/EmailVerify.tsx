import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import PixelSprite from "../components/PixelSprite";
import { SPRITES } from "../lib/sprites";
import { safeNext } from "../lib/safeNext";
import { verifyEmailToken } from "../api/auth";
import { errorDetail, errorStatus } from "../api/client";
import { ME_KEY } from "../hooks/useAuth";

function linkErrorMessage(err: unknown): { title: string; body: string } {
  const detail = errorDetail(err);
  if (errorStatus(err) === 429 || detail === "rate_limited")
    return { title: "Slow down", body: "Too many sign-in attempts from here. Wait a few minutes and try again." };
  if (detail === "expired")
    return { title: "Link expired", body: "Sign-in links last 15 minutes. Ask for a fresh one and it'll work." };
  if (detail === "too_many_attempts")
    return { title: "Link locked", body: "This sign-in was tried too many times. Ask for a fresh link." };
  if (errorStatus(err) === 400)
    return { title: "Link not valid", body: "This sign-in link is invalid or was already used. Ask for a fresh one." };
  return { title: "Couldn't sign you in", body: "We couldn't reach MakeTabs. Check your connection and try the link again." };
}

/**
 * `/auth/email?token=…` — the magic link from the sign-in email. POSTs the
 * token (never leaves it in a GET to the API), then goes to `next`.
 */
export default function EmailVerify() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const token = params.get("token");
  const next = safeNext(params.get("next"));
  const [error, setError] = useState<{ title: string; body: string } | null>(
    token ? null : { title: "Link not valid", body: "This sign-in link is missing its token. Ask for a fresh one." }
  );
  // Tokens are single-use: never POST twice (StrictMode runs effects twice).
  const sent = useRef(false);

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true;
    verifyEmailToken(token)
      .then((me) => {
        queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
        queryClient.setQueryData(ME_KEY, me);
        navigate(next, { replace: true });
      })
      .catch((err: unknown) => setError(linkErrorMessage(err)));
  }, [token, next, navigate, queryClient]);

  const loginAgain = next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`;

  return (
    <div className="flex min-h-screen items-center justify-center bg-base px-5">
      {error ? (
        <div role="alert" className="relative w-full max-w-sm border border-theme bg-elevated p-6 text-center">
          <span aria-hidden className="absolute left-0 top-0 h-2.5 w-2.5 border-l border-t border-accent opacity-80" />
          <span aria-hidden className="absolute bottom-0 right-0 h-2.5 w-2.5 border-b border-r border-accent opacity-80" />
          <PixelSprite sprite={SPRITES.cassette} className="mx-auto mb-4 h-10 w-10 text-accent" />
          <h1 className="font-pixel text-[11px] text-primary">{error.title}</h1>
          <p className="mt-3 text-sm leading-relaxed text-secondary">{error.body}</p>
          <Link
            to={loginAgain}
            className="mt-6 flex items-center justify-center border border-accent bg-accent px-4 py-3 font-pixel text-[9px] text-on-accent transition hover:brightness-110"
          >
            Back to sign in
          </Link>
          <Link to="/" className="mt-3 inline-block text-xs text-secondary hover:text-primary hover:underline">
            Keep browsing as a guest
          </Link>
        </div>
      ) : (
        <div className="flex flex-col items-center gap-4" role="status">
          <PixelSprite sprite={SPRITES.pick} className="h-10 w-10 text-accent pix-bob" />
          <span className="font-pixel text-[9px] text-secondary">Signing you in…</span>
        </div>
      )}
    </div>
  );
}
