import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { CODE_LENGTH, type CodeInputHandle } from "../components/CodeInput";
import { startEmailLogin, verifyEmailCode } from "../api/auth";
import { errorDetail, errorStatus } from "../api/client";
import { ME_KEY } from "./useAuth";
import type { User } from "../types";

/** 400 / 429 bodies from `POST /auth/email/verify`. */
function verifyErrorMessage(err: unknown): string {
  const detail = errorDetail(err);
  if (errorStatus(err) === 429 || detail === "rate_limited")
    return "Too many tries from here. Wait a few minutes, then request a new code.";
  switch (detail) {
    case "invalid_code":
      return "That code isn't right. Check the email and try again.";
    case "expired":
      return "That code has expired. Send yourself a new one.";
    case "too_many_attempts":
      return "Too many wrong codes. Send yourself a new one.";
    default:
      return "Couldn't check that code. Try again in a moment.";
  }
}

function startErrorMessage(err: unknown): string {
  const status = errorStatus(err);
  if (status === 429) return "Too many codes requested. Wait a few minutes before asking for another.";
  if (status === 400 || status === 422) return "That doesn't look like an email address.";
  return "Couldn't send the code. Try again in a moment.";
}

const RESEND_COOLDOWN = 30; // seconds
const EMPTY: string[] = Array<string>(CODE_LENGTH).fill("");

/** Email sign-in, both steps: ask for a code, then type it in. Goes to `next` when done. */
export function useEmailLogin(next: string) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [step, setStep] = useState<"choose" | "code">("choose");
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  const [digits, setDigits] = useState<string[]>(EMPTY);
  const [verifying, setVerifying] = useState(false);
  const [codeError, setCodeError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [cooldown, setCooldown] = useState(0);
  const lastTried = useRef<string | null>(null);
  const codeRef = useRef<CodeInputHandle>(null);
  const emailRef = useRef<HTMLInputElement>(null);

  // Resend cooldown ticker.
  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  useEffect(() => {
    if (step === "code") codeRef.current?.focus(0);
  }, [step]);

  const sendCode = async (isResend: boolean) => {
    setSending(true);
    setStartError(null);
    setNotice(null);
    try {
      await startEmailLogin(email.trim(), next);
      setStep("code");
      setCooldown(RESEND_COOLDOWN);
      if (isResend) {
        setDigits(EMPTY);
        setCodeError(null);
        lastTried.current = null;
        setNotice("New code sent. Older codes no longer work.");
        codeRef.current?.focus(0);
      }
    } catch (err) {
      const msg = startErrorMessage(err);
      if (isResend) setCodeError(msg);
      else setStartError(msg);
    } finally {
      setSending(false);
    }
  };

  const submitEmail = (e: FormEvent) => {
    e.preventDefault();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setStartError("Enter the email address you want to sign in with.");
      emailRef.current?.focus();
      return;
    }
    void sendCode(false);
  };

  const changeDigits = (d: string[]) => {
    setDigits(d);
    if (codeError) setCodeError(null);
  };

  /** Back to the first step, keeping the address so it can be corrected. */
  const changeEmail = () => {
    setStep("choose");
    setDigits(EMPTY);
    setCodeError(null);
    setNotice(null);
    lastTried.current = null;
    setTimeout(() => emailRef.current?.focus(), 0);
  };

  // Auto-submit once all six boxes are filled (once per distinct code).
  useEffect(() => {
    const code = digits.join("");
    if (step !== "code" || code.length !== CODE_LENGTH || verifying || lastTried.current === code) return;
    lastTried.current = code;
    setVerifying(true);
    setCodeError(null);
    setNotice(null);
    verifyEmailCode(email.trim(), code)
      .then((me: User) => {
        // Drop anything cached while a guest; keep the fresh identity.
        queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
        queryClient.setQueryData(ME_KEY, me);
        navigate(next, { replace: true });
      })
      .catch((err: unknown) => {
        setCodeError(verifyErrorMessage(err));
        setDigits(EMPTY);
        lastTried.current = null;
        setTimeout(() => codeRef.current?.focus(0), 0);
      })
      .finally(() => setVerifying(false));
    // Runs per code attempt; email/next/navigate don't change mid-attempt.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [digits, step]);

  return {
    step,
    email,
    setEmail,
    emailRef,
    submitEmail,
    sending,
    startError,
    digits,
    changeDigits,
    codeRef,
    verifying,
    codeError,
    notice,
    cooldown,
    resend: () => void sendCode(true),
    changeEmail,
  };
}
