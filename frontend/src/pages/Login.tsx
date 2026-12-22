import { Navigate, useSearchParams } from "react-router-dom";
import { Button, CodeInput, Heading, Panel, TextField } from "pixelkit";
import BrandButton from "../components/BrandButton";
import Layout from "../components/Layout";
import { providerLoginUrl } from "../api/auth";
import { useAuth, useProviders } from "../hooks/useAuth";
import { useEmailLogin } from "../hooks/useEmailLogin";
import { loginErrorMessage } from "../lib/authErrors";
import { rememberSpotifyReturn, safeNext } from "../lib/safeNext";

export default function Login() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const errorCode = params.get("error");
  const { user, isLoading } = useAuth();

  // Already signed in: go where you were headed, unless a sign-in error brought
  // you here, which you should get to read first.
  if (!isLoading && user && !errorCode) return <Navigate to={next} replace />;

  return <LoginScreen next={next} errorCode={errorCode} signedIn={!!user} />;
}

interface LoginScreenProps {
  next: string;
  errorCode: string | null;
  signedIn: boolean;
}

function LoginScreen({ next, errorCode, signedIn }: LoginScreenProps) {
  const login = useEmailLogin(next);
  return (
    <Layout title="Sign in" narrow>
      {errorCode && (
        <p role="alert" className="notice error-text">
          {loginErrorMessage(errorCode)}{" "}
          {signedIn && (
            <a href="/account" className="text-link">
              Back to your account
            </a>
          )}
        </p>
      )}
      {login.step === "choose" ? <Choose next={next} login={login} /> : <EnterCode login={login} />}
      <p className="after-panel">
        <a href={next} className="text-link">
          Keep browsing as a guest
        </a>
      </p>
      <p className="after-panel pk-dim small">
        You can play every tab without an account. With one, you can ask for new songs and keep folders.
      </p>
    </Layout>
  );
}

type EmailLogin = ReturnType<typeof useEmailLogin>;

function Choose({ next, login }: { next: string; login: EmailLogin }) {
  const { data: providers } = useProviders();
  const showEmail = providers ? providers.email : true;
  return (
    <>
      <Heading level={1} hint="Get guitar tabs for any song.">
        Sign in or sign up
      </Heading>
      <Panel className="sign-in">
        {providers?.google && <BrandButton brand="google" href={providerLoginUrl("google", next)} />}
        {providers?.apple && <BrandButton brand="apple" href={providerLoginUrl("apple", next)} />}
        {(!providers || providers.spotify) && (
          <BrandButton
            brand="spotify"
            href={providerLoginUrl("spotify", next)}
            onClick={() => rememberSpotifyReturn(next, false)}
          />
        )}
        {showEmail && (
          <>
            <p className="or pk-dim">or</p>
            <form onSubmit={login.submitEmail} noValidate>
              <TextField
                ref={login.emailRef}
                label="Email"
                type="email"
                inputMode="email"
                autoComplete="email"
                spellCheck={false}
                placeholder="you@example.com"
                value={login.email}
                onChange={(e) => login.setEmail(e.target.value)}
                error={login.startError ?? undefined}
                hint="We'll email you a 6-digit code and a sign-in link. No password."
              />
              <Button type="submit" kind="primary" wide busy={login.sending}>
                {login.sending ? "Sending…" : "Email me a code"}
              </Button>
              <p className="pk-sr" role="alert">
                {login.startError}
              </p>
            </form>
          </>
        )}
      </Panel>
    </>
  );
}

function EnterCode({ login }: { login: EmailLogin }) {
  const { cooldown, sending, verifying, codeError, notice } = login;
  return (
    <>
      <Heading
        level={1}
        hint={
          <>
            Enter the 6-digit code we sent to <b className="email">{login.email.trim()}</b>
          </>
        }
      >
        Check your inbox
      </Heading>
      <Panel className="sign-in">
        <div ref={login.codeBox} className="code-box">
          <CodeInput
            label="Code"
            value={login.code}
            onChange={login.changeCode}
            onComplete={login.verify}
            disabled={verifying}
            error={codeError ?? undefined}
            autoFocus
          />
        </div>
        <p role="status" className="code-status">
          {verifying ? "Checking…" : notice}
        </p>
        <p className="pk-sr" role="alert">
          {codeError}
        </p>
        <p className="pk-dim small">
          Or open the link in the email: it signs you in too. Codes and links last 15 minutes.
        </p>
        <Button wide icon="restore" busy={sending} disabled={cooldown > 0} onClick={login.resend}>
          {sending
            ? "Sending…"
            : cooldown > 0
              ? `New code in 0:${String(cooldown).padStart(2, "0")}`
              : "Send a new code"}
        </Button>
        <Button wide kind="ghost" onClick={login.changeEmail}>
          Use a different email
        </Button>
      </Panel>
    </>
  );
}
