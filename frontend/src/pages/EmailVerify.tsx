import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Heading, LinkButton, Panel } from "pixelkit";
import Layout, { Loading } from "../components/Layout";
import { verifyEmailToken } from "../api/auth";
import { errorDetail, errorStatus } from "../api/client";
import { ME_KEY } from "../hooks/useAuth";
import { safeNext } from "../lib/safeNext";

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
 * `/auth/email?token=…`: the link from the sign-in email. POSTs the token
 * (never leaves it in a GET to the API), then goes to `next`.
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
    <Layout title="Sign in" narrow>
      {error ? (
        <div role="alert">
          <Heading level={1}>{error.title}</Heading>
          <Panel className="sign-in">
            <p>{error.body}</p>
            <LinkButton kind="primary" wide href={loginAgain}>
              Back to sign in
            </LinkButton>
          </Panel>
          <p className="after-panel">
            <a href="/" className="text-link">
              Keep browsing as a guest
            </a>
          </p>
        </div>
      ) : (
        <Loading label="Signing you in" />
      )}
    </Layout>
  );
}
