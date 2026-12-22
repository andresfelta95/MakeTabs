import { useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Heading, Icon, IconButton, Led, LinkButton, Modal, Panel, Tag } from "pixelkit";
import { AppleLogo, GoogleG, MailIcon, SpotifyIcon } from "../components/BrandIcons";
import FocusField from "../components/FocusField";
import Layout, { Loading } from "../components/Layout";
import {
  deleteAccount,
  getSessions,
  logout,
  providerLinkUrl,
  revokeOtherSessions,
  revokeSession,
  unlinkIdentity,
} from "../api/auth";
import { errorDetail } from "../api/client";
import { ME_KEY, useAuth, useProviders } from "../hooks/useAuth";
import { loginErrorMessage } from "../lib/authErrors";
import { rememberSpotifyReturn } from "../lib/safeNext";
import type { AuthProvider, AuthSession, User } from "../types";

const SESSIONS_KEY = ["auth-sessions"] as const;

/** `/account`, the one page that requires a session (App wraps it in RequireAuth). */
export default function Account() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const linkError = params.get("error");

  if (!user) return null; // RequireAuth guarantees a user; this keeps types honest

  return (
    <Layout title="Your account">
      <Heading level={1} hint="Profile, sign-in methods and devices.">
        Your account
      </Heading>
      {linkError && (
        <div role="alert" className="notice error-text">
          <span>{loginErrorMessage(linkError)}</span>
          <IconButton icon="close" label="Dismiss" onClick={() => setParams({}, { replace: true })} />
        </div>
      )}
      <div className="account-grid">
        <ProfilePanel user={user} />
        <MethodsPanel user={user} />
        <SessionsPanel />
        <DeletePanel />
      </div>
    </Layout>
  );
}

// ── Profile ────────────────────────────────────────────────────────────────

function ProfilePanel({ user }: { user: User }) {
  const [busy, setBusy] = useState(false);
  const signOut = async () => {
    setBusy(true);
    try {
      await logout();
    } finally {
      // A full load drops every cached query along with the session.
      window.location.assign("/");
    }
  };
  const name = user.display_name || user.email || "MakeTabs player";
  return (
    <Panel level={2} title="Profile" icon="user">
      <div className="profile">
        <span className="initial" aria-hidden>
          {name.trim().charAt(0).toUpperCase() || "?"}
        </span>
        <div>
          <p className="profile-name">{name}</p>
          {user.email ? (
            <p>
              {user.email !== name && <span className="email">{user.email} </span>}
              <Tag tone={user.email_verified ? "ok" : "plain"}>{user.email_verified ? "Verified" : "Not verified"}</Tag>
            </p>
          ) : (
            <p className="pk-dim">No email on this account</p>
          )}
          <p className="pk-dim small">Member since {formatDate(user.created_at)}</p>
        </div>
      </div>
      <Button icon="sign-out" busy={busy} onClick={() => void signOut()}>
        Sign out
      </Button>
    </Panel>
  );
}

// ── Sign-in methods ────────────────────────────────────────────────────────

const METHODS: { id: AuthProvider; name: string; icon: ReactNode }[] = [
  { id: "email", name: "Email code", icon: <MailIcon /> },
  { id: "google", name: "Google", icon: <GoogleG /> },
  { id: "apple", name: "Apple", icon: <AppleLogo /> },
  { id: "spotify", name: "Spotify", icon: <SpotifyIcon /> },
];

function methodState(id: AuthProvider, linked: boolean, user: User): string {
  if (id === "email")
    return linked || (user.email && user.email_verified)
      ? `Codes go to ${user.email}`
      : "Sign in with an email code once to add it";
  if (id === "spotify") return linked ? "Linked. Your playlists are on Home" : "Link it to pick songs from your playlists";
  return linked ? "Linked" : "Not linked";
}

function MethodsPanel({ user }: { user: User }) {
  const { data: providers } = useProviders();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState<AuthProvider | null>(null);
  const [errors, setErrors] = useState<Partial<Record<AuthProvider, string>>>({});

  const unlink = useMutation({
    mutationFn: unlinkIdentity,
    onMutate: (p) => setErrors((e) => ({ ...e, [p]: undefined })),
    onSuccess: () => {
      setConfirming(null);
      void queryClient.invalidateQueries({ queryKey: ME_KEY });
    },
    onError: (err, p) => {
      setConfirming(null);
      setErrors((e) => ({
        ...e,
        [p]:
          errorDetail(err) === "last_sign_in_method"
            ? "This is your only way in. Link another sign-in method first, then unlink this one."
            : "Couldn't unlink that right now. Try again in a moment.",
      }));
    },
  });

  const linked = new Set(user.providers);
  const rows = METHODS.filter((m) => {
    if (m.id === "email") return true;
    // Show a provider if you can link it, or if it's already linked.
    return linked.has(m.id) || (providers ? providers[m.id] : m.id !== "apple");
  });

  return (
    <Panel level={2} title="Sign-in methods" icon="lock">
      <ul className="lines">
        {rows.map((m) => (
          <li key={m.id}>
            <span className="brand-mark">{m.icon}</span>
            <div className="line-text">
              <p>
                <b>{m.name}</b>
              </p>
              <p className="pk-dim small">{methodState(m.id, linked.has(m.id), user)}</p>
              {errors[m.id] && (
                <p role="alert" className="error-text small">
                  {errors[m.id]}
                </p>
              )}
            </div>
            {m.id !== "email" && (
              <MethodAction
                provider={m.id}
                name={m.name}
                isLinked={linked.has(m.id)}
                confirming={confirming === m.id}
                busy={unlink.isPending && unlink.variables === m.id}
                onAskUnlink={() => setConfirming(m.id)}
                onCancel={() => setConfirming(null)}
                onUnlink={() => unlink.mutate(m.id)}
              />
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

interface MethodActionProps {
  provider: Exclude<AuthProvider, "email">;
  name: string;
  isLinked: boolean;
  confirming: boolean;
  busy: boolean;
  onAskUnlink: () => void;
  onCancel: () => void;
  onUnlink: () => void;
}

function MethodAction({ provider, name, isLinked, confirming, busy, onAskUnlink, onCancel, onUnlink }: MethodActionProps) {
  if (!isLinked) {
    return (
      <LinkButton
        size="sm"
        href={providerLinkUrl(provider, "/account")}
        aria-label={`Link ${name}`}
        onClick={() => provider === "spotify" && rememberSpotifyReturn("/account", true)}
      >
        Link
      </LinkButton>
    );
  }
  if (confirming) {
    return (
      <span className="row">
        <Button size="sm" kind="danger" busy={busy} aria-label={`Yes, unlink ${name}`} onClick={onUnlink}>
          Unlink
        </Button>
        <Button size="sm" aria-label={`Keep ${name}`} onClick={onCancel}>
          Keep
        </Button>
      </span>
    );
  }
  return (
    <Button size="sm" aria-label={`Unlink ${name}`} onClick={onAskUnlink}>
      Unlink
    </Button>
  );
}

// ── Devices ────────────────────────────────────────────────────────────────

function SessionsPanel() {
  const queryClient = useQueryClient();
  const { data: sessions, isLoading, isError } = useQuery({ queryKey: SESSIONS_KEY, queryFn: getSessions });
  const [error, setError] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: SESSIONS_KEY });

  const revoke = useMutation({
    mutationFn: revokeSession,
    onMutate: () => setError(null),
    onSuccess: refresh,
    onError: () => setError("Couldn't sign that device out. Try again."),
  });
  const revokeOthers = useMutation({
    mutationFn: revokeOtherSessions,
    onMutate: () => setError(null),
    onSuccess: refresh,
    onError: () => setError("Couldn't sign the other devices out. Try again."),
  });

  const sorted = [...(sessions ?? [])].sort(
    (a, b) => Number(b.current) - Number(a.current) || b.last_seen_at.localeCompare(a.last_seen_at)
  );
  const others = sorted.filter((s) => !s.current).length;

  return (
    <Panel level={2} title="Signed-in devices" icon="users">
      {isLoading ? (
        <Loading label="Loading your devices" />
      ) : isError ? (
        <p role="alert">Couldn't load your devices.</p>
      ) : (
        <>
          <ul className="lines">
            {sorted.map((s) => (
              <SessionLine
                key={s.id}
                session={s}
                busy={revoke.isPending && revoke.variables === s.id}
                onRevoke={() => revoke.mutate(s.id)}
              />
            ))}
          </ul>
          <div className="devices-end">
            <p className={error ? "error-text" : "pk-dim small"} aria-live="polite">
              {error ??
                (others > 0
                  ? `${others} other ${others === 1 ? "device is" : "devices are"} signed in.`
                  : "Only this device is signed in.")}
            </p>
            <Button size="sm" disabled={others === 0} busy={revokeOthers.isPending} onClick={() => revokeOthers.mutate()}>
              Sign out everywhere else
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}

function SessionLine({ session, busy, onRevoke }: { session: AuthSession; busy: boolean; onRevoke: () => void }) {
  const device = describeAgent(session.user_agent);
  return (
    <li>
      <Led state={session.current ? "ok" : "off"} />
      <div className="line-text">
        <p>
          <b>{device}</b> {session.current && <Tag>This device</Tag>}
        </p>
        <p className="pk-dim small">
          Active {relativeTime(session.last_seen_at)}, signed in {formatDate(session.created_at)}
        </p>
      </div>
      {!session.current && (
        <Button size="sm" busy={busy} aria-label={`Sign out ${device}`} onClick={onRevoke}>
          Sign out
        </Button>
      )}
    </li>
  );
}

// ── Delete ─────────────────────────────────────────────────────────────────

const CONFIRM_WORD = "DELETE";

function DeletePanel() {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const del = useMutation({ mutationFn: deleteAccount, onSuccess: () => window.location.assign("/") });
  const sure = typed.trim() === CONFIRM_WORD;

  const close = () => {
    if (del.isPending) return;
    setOpen(false);
    setTyped("");
    del.reset();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (sure && !del.isPending) del.mutate();
  };

  return (
    <Panel level={2} title="Delete account" icon="trash">
      <p>Removes your account, folders and request history. The tabs you asked for stay in the library.</p>
      <Button onClick={() => setOpen(true)}>Delete account…</Button>

      <Modal
        open={open}
        onClose={close}
        title="Delete your account?"
        actions={
          <>
            <Button onClick={close}>Keep my account</Button>
            <Button kind="danger" type="submit" form="delete-account" disabled={!sure} busy={del.isPending}>
              Delete forever
            </Button>
          </>
        }
      >
        <p>
          This permanently removes your account, every sign-in method and device, your folders and your request history.
          It can't be undone.
        </p>
        <p>The tabs you asked for stay in the shared library for everyone.</p>
        <form id="delete-account" onSubmit={submit}>
          <FocusField
            label={`Type ${CONFIRM_WORD} to confirm`}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
          />
        </form>
        {del.isError && (
          <p role="alert" className="error-text">
            <Icon name="warning" /> Couldn't delete your account just now. Nothing was removed. Try again.
          </p>
        )}
      </Modal>
    </Panel>
  );
}

// ── Formatting ─────────────────────────────────────────────────────────────

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "unknown"
    : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "at an unknown time";
  const secs = Math.round((then - Date.now()) / 1000);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  const abs = Math.abs(secs);
  if (abs < 60) return "just now";
  if (abs < 3600) return rtf.format(Math.round(secs / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(secs / 3600), "hour");
  return rtf.format(Math.round(secs / 86400), "day");
}

const BROWSERS: [RegExp, string][] = [
  [/Edg\//, "Edge"], [/OPR\//, "Opera"], [/Firefox\//, "Firefox"], [/Chrome\//, "Chrome"], [/Safari\//, "Safari"],
];
const SYSTEMS: [RegExp, string][] = [
  [/iPhone|iPad|iPod/, "iOS"], [/Android/, "Android"], [/Mac OS X/, "macOS"], [/Windows/, "Windows"], [/CrOS/, "ChromeOS"], [/Linux/, "Linux"],
];

/** "Firefox on Windows" from a user-agent string: enough to recognise a device. */
function describeAgent(ua: string | null): string {
  if (!ua) return "Unknown device";
  const first = (list: [RegExp, string][]) => list.find(([test]) => test.test(ua))?.[1];
  const system = first(SYSTEMS);
  const browser = first(BROWSERS) ?? "Browser";
  return system ? `${browser} on ${system}` : browser;
}
