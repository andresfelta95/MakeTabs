import { Link, Navigate, useSearchParams } from "react-router-dom";
import PixelSprite from "../components/PixelSprite";
import PianoRollBackdrop from "../components/PianoRollBackdrop";
import CodeInput from "../components/CodeInput";
import { AppleLogo, GoogleG, MailIcon, SpotifyIcon } from "../components/BrandIcons";
import { SPRITES } from "../lib/sprites";
import { rememberSpotifyReturn, safeNext } from "../lib/safeNext";
import { providerLoginUrl } from "../api/auth";
import { useAuth, useProviders } from "../hooks/useAuth";
import { useEmailLogin } from "../hooks/useEmailLogin";
import { loginErrorMessage } from "../lib/authErrors";

export default function Login() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const errorCode = params.get("error");
  const { user, isLoading } = useAuth();

  // Already signed in: go where you were headed — unless a link/sign-in error
  // brought you here, which you should get to read first.
  if (!isLoading && user && !errorCode) return <Navigate to={next} replace />;

  return <LoginScreen next={next} errorCode={errorCode} signedIn={!!user} />;
}

function LoginScreen({
  next,
  errorCode,
  signedIn,
}: {
  next: string;
  errorCode: string | null;
  signedIn: boolean;
}) {
  const { data: providers } = useProviders();
  const {
    step, email, setEmail, emailRef, submitEmail, sending, startError,
    digits, changeDigits, codeRef, verifying, codeError, notice, cooldown, resend, changeEmail,
  } = useEmailLogin(next);

  const bannerError = errorCode ? loginErrorMessage(errorCode) : null;

  const showGoogle = providers?.google === true;
  const showApple = providers?.apple === true;
  const showSpotify = providers ? providers.spotify : true;
  const showEmail = providers ? providers.email : true;

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-base px-5 py-10">
      <PianoRollBackdrop seed={5} intensity={0.75} className="absolute inset-0" />
      <div
        aria-hidden
        className="absolute inset-0"
        style={{
          background: "radial-gradient(38rem 30rem at 50% 45%, var(--bg-base) 30%, transparent 100%)",
        }}
      />

      <main className="relative w-full max-w-sm">
        {/* Brand */}
        <div className="mb-7 text-center">
          <Link to="/" className="inline-flex flex-col items-center gap-4" aria-label="MakeTabs home">
            <span className="flex h-16 w-16 items-center justify-center border border-accent/25 bg-accent-soft">
              <PixelSprite sprite={SPRITES.pick} className="h-10 w-10 text-accent pix-glow pix-bob" />
            </span>
            <span className="font-pixel text-lg leading-relaxed text-primary">
              Make<span className="text-accent">Tabs</span>
            </span>
          </Link>
          <p className="mt-2 text-sm text-secondary">
            Sign in to get guitar tabs for any song.
          </p>
        </div>

        <div className="relative border border-theme bg-elevated/95 p-6 shadow-xl backdrop-blur-sm">
          <span aria-hidden className="absolute left-0 top-0 h-2.5 w-2.5 border-l border-t border-accent opacity-80" />
          <span aria-hidden className="absolute bottom-0 right-0 h-2.5 w-2.5 border-b border-r border-accent opacity-80" />

          {bannerError && (
            <div
              role="alert"
              className="mb-5 border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-600 dark:text-red-300"
            >
              {bannerError}
              {signedIn && (
                <>
                  {" "}
                  <Link to="/account" className="font-semibold underline">
                    Back to your account
                  </Link>
                </>
              )}
            </div>
          )}

          {step === "choose" ? (
            <>
              <h1 className="mb-4 font-pixel text-[10px] text-secondary">Sign in or sign up</h1>

              <div className="space-y-2.5">
                {showGoogle && (
                  // Google identity guidelines: white (light) / #131314 (dark)
                  // fill with its outline, the four-colour G, "Continue with Google".
                  <a
                    href={providerLoginUrl("google", next)}
                    className="flex h-11 w-full items-center justify-center gap-3 rounded-full border border-[#747775] bg-white px-4
                               font-['Roboto',system-ui,sans-serif] text-sm font-medium text-[#1F1F1F] transition hover:bg-[#f2f2f2]
                               dark:border-[#8E918F] dark:bg-[#131314] dark:text-[#E3E3E3] dark:hover:bg-[#1f1f21]"
                  >
                    <GoogleG />
                    Continue with Google
                  </a>
                )}
                {showApple && (
                  // Apple HIG: a black button on light backgrounds, white on
                  // dark; the logo and "Continue with Apple" share its colour.
                  <a
                    href={providerLoginUrl("apple", next)}
                    className="flex h-11 w-full items-center justify-center gap-2 rounded-full bg-black px-4
                               font-['-apple-system',BlinkMacSystemFont,system-ui,sans-serif] text-[15px] font-medium text-white
                               transition hover:bg-black/85 dark:bg-white dark:text-black dark:hover:bg-white/90"
                  >
                    <AppleLogo className="-mt-0.5 h-[17px] w-[17px]" />
                    Continue with Apple
                  </a>
                )}
                {showSpotify && (
                  // Spotify green survives here and only here (DESIGN.md).
                  <a
                    href={providerLoginUrl("spotify", next)}
                    onClick={() => rememberSpotifyReturn(next, false)}
                    className="flex h-11 w-full items-center justify-center gap-3 rounded-full bg-spotify-green px-4
                               text-sm font-semibold text-black shadow-lg shadow-spotify-green/20 transition hover:brightness-105"
                  >
                    <SpotifyIcon />
                    Continue with Spotify
                  </a>
                )}
              </div>

              {showEmail && (
                <>
                  <div className="my-5 flex items-center gap-3" aria-hidden>
                    <span className="h-px flex-1 bg-current opacity-15" />
                    <span className="font-pixel text-[8px] text-secondary">or</span>
                    <span className="h-px flex-1 bg-current opacity-15" />
                  </div>

                  <form onSubmit={submitEmail} noValidate>
                    <label htmlFor="login-email" className="mb-1.5 block text-sm font-semibold text-primary">
                      Email
                    </label>
                    <input
                      ref={emailRef}
                      id="login-email"
                      type="email"
                      inputMode="email"
                      autoComplete="email"
                      spellCheck={false}
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      aria-invalid={!!startError || undefined}
                      aria-describedby="login-email-help"
                      className="w-full border border-theme bg-card px-3 py-2.5 text-sm text-primary placeholder:text-secondary
                                 focus:border-accent/60 focus:outline-none focus:ring-2 focus:ring-accent/30"
                    />
                    <p
                      id="login-email-help"
                      aria-live="polite"
                      className={`mt-1.5 text-xs ${startError ? "text-red-600 dark:text-red-300" : "text-secondary"}`}
                    >
                      {startError ?? "We'll email you a 6-digit code and a sign-in link. No password."}
                    </p>
                    <button
                      type="submit"
                      disabled={sending}
                      className="mt-3 flex w-full items-center justify-center gap-2 border border-accent bg-accent px-4 py-3
                                 font-pixel text-[9px] text-on-accent transition hover:brightness-110 disabled:cursor-wait disabled:opacity-60"
                    >
                      <MailIcon />
                      {sending ? "Sending…" : "Email me a code"}
                    </button>
                  </form>
                </>
              )}
            </>
          ) : (
            <div>
              <h1 className="font-pixel text-[10px] text-accent">Check your inbox</h1>
              <p id="code-help" className="mt-3 text-sm leading-relaxed text-secondary">
                Enter the 6-digit code we sent to{" "}
                <span className="break-words font-semibold text-primary">{email.trim()}</span>
              </p>

              <div className="mt-5">
                <CodeInput
                  ref={codeRef}
                  digits={digits}
                  onChange={changeDigits}
                  disabled={verifying}
                  invalid={!!codeError}
                  describedBy="code-help code-status"
                />
              </div>

              <p
                id="code-status"
                role={codeError ? "alert" : "status"}
                className={`mt-3 min-h-[1.25rem] text-center text-sm ${
                  codeError ? "text-red-600 dark:text-red-300" : "text-secondary"
                }`}
              >
                {verifying ? "Checking…" : (codeError ?? notice ?? "")}
              </p>

              <p className="mt-3 text-center text-xs leading-relaxed text-secondary">
                or click the link we sent to <span className="break-words">{email.trim()}</span> — it signs you
                in too. Codes and links last 15 minutes.
              </p>

              <div className="mt-5 flex flex-col gap-2">
                <button
                  type="button"
                  onClick={resend}
                  disabled={cooldown > 0 || sending}
                  className="border border-theme px-4 py-2.5 font-pixel text-[8px] text-secondary transition-colors
                             enabled:hover:border-accent/40 enabled:hover:text-primary disabled:opacity-60"
                >
                  {sending
                    ? "Sending…"
                    : cooldown > 0
                      ? `Resend code in 0:${String(cooldown).padStart(2, "0")}`
                      : "Resend code"}
                </button>
                <button
                  type="button"
                  onClick={changeEmail}
                  className="py-1.5 text-xs text-secondary underline-offset-2 hover:text-primary hover:underline"
                >
                  Use a different email
                </button>
              </div>
            </div>
          )}
        </div>

        <p className="mt-6 text-center text-sm">
          <Link to={next} className="font-semibold text-accent hover:underline">
            Keep browsing as a guest →
          </Link>
        </p>
        <p className="mt-3 text-center text-xs text-secondary">
          You can play every tab without an account. With one, you can ask for new songs and keep folders.
        </p>
      </main>
    </div>
  );
}
