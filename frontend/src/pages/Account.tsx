import { useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Layout from "../components/Layout";
import Modal from "../components/Modal";
import PixelSprite from "../components/PixelSprite";
import { AppleLogo, GoogleG, MailIcon, SpotifyIcon } from "../components/BrandIcons";
import { Led, PixelHeading, PixelPanel, PixelTag } from "../components/pixel";
import { SPRITES } from "../lib/sprites";
import { loginErrorMessage } from "../lib/authErrors";
import { rememberSpotifyReturn } from "../lib/safeNext";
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
import type { AuthProvider, AuthSession, User } from "../types";

const SESSIONS_KEY = ["auth-sessions"] as const;

/** `/account` — the one page that requires a session (App wraps it in RequireAuth). */
export default function Account() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const linkError = params.get("error");

  if (!user) return null; // RequireAuth guarantees a user; this keeps types honest

  return (
    <Layout>
      <div className="mb-6">
        <PixelHeading as="h1" title="Your account" sprite={SPRITES.amp} hint="Profile, sign-in methods and devices" />
      </div>

      {linkError && (
        <div
          role="alert"
          className="mb-6 flex items-start justify-between gap-3 border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-600 dark:text-red-300"
        >
          <span>{loginErrorMessage(linkError)}</span>
          <button
            type="button"
            onClick={() => setParams({}, { replace: true })}
            className="shrink-0 font-mono text-xs underline"
            aria-label="Dismiss"
          >
            ✕
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ProfilePanel user={user} />
        <MethodsPanel user={user} />
        <div className="lg:col-span-2">
          <SessionsPanel />
        </div>
        <SignOutPanel />
        <DangerPanel />
      </div>
    </Layout>
  );
}

// ── Profile ────────────────────────────────────────────────────────────────

function ProfilePanel({ user }: { user: User }) {
  const name = user.display_name || user.email || "MakeTabs player";
  return (
    <PixelPanel label="Profile" className="h-full">
      <div className="flex items-center gap-4 p-4">
        <span
          aria-hidden
          className="flex h-14 w-14 shrink-0 items-center justify-center bg-accent font-pixel text-xl text-on-accent"
        >
          {name.trim().charAt(0).toUpperCase() || "?"}
        </span>
        <div className="min-w-0">
          <p className="truncate text-lg font-bold text-primary">{name}</p>
          {user.email ? (
            <p className="mt-0.5 flex flex-wrap items-center gap-2 text-sm text-secondary">
              <span className="break-all">{user.email}</span>
              <span className="inline-flex items-center gap-1.5 border border-theme px-1.5 py-0.5 font-mono text-[10px]">
                <Led on={user.email_verified} />
                {user.email_verified ? "verified" : "not verified"}
              </span>
            </p>
          ) : (
            <p className="mt-0.5 text-sm text-secondary">No email on this account</p>
          )}
          <p className="mt-1 font-mono text-[11px] text-secondary">Member since {formatDate(user.created_at)}</p>
        </div>
      </div>
    </PixelPanel>
  );
}

// ── Sign-in methods ────────────────────────────────────────────────────────

const METHODS: { id: AuthProvider; name: string; icon: ReactNode }[] = [
  { id: "email", name: "Email code", icon: <MailIcon className="h-[18px] w-[18px]" /> },
  { id: "google", name: "Google", icon: <GoogleG /> },
  { id: "apple", name: "Apple", icon: <AppleLogo className="h-[18px] w-[18px]" /> },
  { id: "spotify", name: "Spotify", icon: <SpotifyIcon className="h-[18px] w-[18px]" /> },
];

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
    <PixelPanel label="Sign-in methods" className="h-full">
      <ul className="divide-y divide-[color:var(--border)]">
        {rows.map((m) => {
          const isLinked = linked.has(m.id);
          const err = errors[m.id];
          return (
            <li key={m.id} className="px-4 py-3">
              <div className="flex items-center gap-3">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center border border-theme bg-card text-primary">
                  {m.icon}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-primary">{m.name}</p>
                  <p className="truncate text-xs text-secondary">
                    {m.id === "email"
                      ? isLinked || (user.email && user.email_verified)
                        ? `Codes go to ${user.email}`
                        : "Sign in with an email code once to add it"
                      : isLinked
                        ? m.id === "spotify"
                          ? "Linked — your playlists are on Home"
                          : "Linked"
                        : m.id === "spotify"
                          ? "Link to pick songs from your playlists"
                          : "Not linked"}
                  </p>
                </div>
                {m.id !== "email" && <MethodAction
                  provider={m.id}
                  isLinked={isLinked}
                  confirming={confirming === m.id}
                  busy={unlink.isPending && unlink.variables === m.id}
                  onAskUnlink={() => setConfirming(m.id)}
                  onCancel={() => setConfirming(null)}
                  onUnlink={() => unlink.mutate(m.id)}
                />}
              </div>
              {err && (
                <p role="alert" className="mt-2 text-xs text-red-600 dark:text-red-300">
                  {err}
                </p>
              )}
            </li>
          );
        })}
      </ul>
    </PixelPanel>
  );
}

function MethodAction({
  provider,
  isLinked,
  confirming,
  busy,
  onAskUnlink,
  onCancel,
  onUnlink,
}: {
  provider: Exclude<AuthProvider, "email">;
  isLinked: boolean;
  confirming: boolean;
  busy: boolean;
  onAskUnlink: () => void;
  onCancel: () => void;
  onUnlink: () => void;
}) {
  const small = "border px-2.5 py-1.5 font-pixel text-[8px] transition-colors disabled:opacity-50";
  if (!isLinked) {
    return (
      <a
        href={providerLinkUrl(provider, "/account")}
        onClick={() => provider === "spotify" && rememberSpotifyReturn("/account", true)}
        className={`${small} border-accent/60 text-accent hover:bg-accent hover:text-on-accent`}
      >
        Link
      </a>
    );
  }
  if (confirming) {
    return (
      <span className="flex shrink-0 gap-1.5">
        <button type="button" onClick={onUnlink} disabled={busy} className={`${small} border-red-500/60 text-red-600 hover:bg-red-500/10 dark:text-red-300`}>
          {busy ? "…" : "Unlink"}
        </button>
        <button type="button" onClick={onCancel} className={`${small} border-theme text-secondary hover:text-primary`}>
          Keep
        </button>
      </span>
    );
  }
  return (
    <button
      type="button"
      onClick={onAskUnlink}
      aria-label={`Unlink ${provider}`}
      className={`${small} border-theme text-secondary hover:border-accent/40 hover:text-primary`}
    >
      Unlink
    </button>
  );
}

// ── Sessions ───────────────────────────────────────────────────────────────

function SessionsPanel() {
  const queryClient = useQueryClient();
  const { data: sessions, isLoading, isError } = useQuery({ queryKey: SESSIONS_KEY, queryFn: getSessions });
  const [error, setError] = useState<string | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: SESSIONS_KEY });

  const revoke = useMutation({
    mutationFn: revokeSession,
    onSuccess: refresh,
    onError: () => setError("Couldn't sign that device out. Try again."),
  });
  const revokeOthers = useMutation({
    mutationFn: revokeOtherSessions,
    onSuccess: refresh,
    onError: () => setError("Couldn't sign the other devices out. Try again."),
  });

  const sorted = [...(sessions ?? [])].sort(
    (a, b) => Number(b.current) - Number(a.current) || b.last_seen_at.localeCompare(a.last_seen_at)
  );
  const others = sorted.filter((s) => !s.current).length;

  return (
    <PixelPanel
      label="Signed-in devices"
      meta={sessions ? <PixelTag>{sessions.length}</PixelTag> : undefined}
    >
      {isLoading ? (
        <p className="p-4 font-pixel text-[8px] text-secondary">Loading…</p>
      ) : isError ? (
        <p className="p-4 text-sm text-secondary" role="alert">
          Couldn't load your devices.
        </p>
      ) : (
        <>
          <ul className="divide-y divide-[color:var(--border)]">
            {sorted.map((s) => (
              <SessionRow
                key={s.id}
                session={s}
                busy={revoke.isPending && revoke.variables === s.id}
                onRevoke={() => {
                  setError(null);
                  revoke.mutate(s.id);
                }}
              />
            ))}
          </ul>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-theme px-4 py-3">
            <p className="text-xs text-secondary" aria-live="polite">
              {error ??
                (others > 0
                  ? `${others} other ${others === 1 ? "device is" : "devices are"} signed in.`
                  : "Only this device is signed in.")}
            </p>
            <button
              type="button"
              disabled={others === 0 || revokeOthers.isPending}
              onClick={() => {
                setError(null);
                revokeOthers.mutate();
              }}
              className="border border-accent/60 px-3 py-2 font-pixel text-[8px] text-accent transition-colors
                         enabled:hover:bg-accent enabled:hover:text-on-accent disabled:opacity-40"
            >
              {revokeOthers.isPending ? "Signing out…" : "Sign out everywhere else"}
            </button>
          </div>
        </>
      )}
    </PixelPanel>
  );
}

function SessionRow({ session, busy, onRevoke }: { session: AuthSession; busy: boolean; onRevoke: () => void }) {
  const device = describeAgent(session.user_agent);
  return (
    <li className="flex items-center gap-3 px-4 py-3">
      <Led on={session.current} pulse={session.current} />
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-primary">
          {device}
          {session.current && (
            <span className="border border-accent/50 bg-accent-soft px-1.5 py-0.5 font-pixel text-[7px] text-accent">
              This device
            </span>
          )}
        </p>
        <p className="font-mono text-[11px] text-secondary">
          Active {relativeTime(session.last_seen_at)} · signed in {formatDate(session.created_at)}
        </p>
      </div>
      {!session.current && (
        <button
          type="button"
          onClick={onRevoke}
          disabled={busy}
          aria-label={`Sign out ${device}`}
          className="border border-theme px-2.5 py-1.5 font-pixel text-[8px] text-secondary transition-colors hover:border-accent/40 hover:text-primary disabled:opacity-50"
        >
          {busy ? "…" : "Sign out"}
        </button>
      )}
    </li>
  );
}

// ── Sign out / delete ──────────────────────────────────────────────────────

function SignOutPanel() {
  const [busy, setBusy] = useState(false);
  return (
    <PixelPanel label="Sign out" className="h-full">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4">
        <p className="text-sm text-secondary">Sign out of MakeTabs on this device.</p>
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await logout();
            } finally {
              // A full load drops every cached query along with the session.
              window.location.assign("/");
            }
          }}
          className="border border-accent bg-accent px-4 py-2.5 font-pixel text-[8px] text-on-accent transition hover:brightness-110 disabled:opacity-60"
        >
          {busy ? "Signing out…" : "Sign out"}
        </button>
      </div>
    </PixelPanel>
  );
}

const CONFIRM_WORD = "DELETE";

function DangerPanel() {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const del = useMutation({
    mutationFn: deleteAccount,
    onSuccess: () => window.location.assign("/"),
    onError: () => setError("Couldn't delete your account just now. Nothing was removed — try again."),
  });

  const close = () => {
    if (del.isPending) return;
    setOpen(false);
    setTyped("");
    setError(null);
  };

  return (
    <div className="relative border border-red-500/40 bg-card">
      <div className="flex items-center justify-between gap-3 border-b border-red-500/30 px-3 py-2">
        <span className="font-pixel text-[9px] text-red-600 dark:text-red-400">Danger zone</span>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 p-4">
        <p className="text-sm text-secondary">Delete your account, folders and request history.</p>
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="border border-red-500/60 px-4 py-2.5 font-pixel text-[8px] text-red-600 transition-colors hover:bg-red-500/10 dark:text-red-300"
        >
          Delete account…
        </button>
      </div>

      <Modal open={open} onClose={close} labelledBy="delete-title" describedBy="delete-body" initialFocusRef={inputRef}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (typed.trim() !== CONFIRM_WORD) return;
            setError(null);
            del.mutate();
          }}
        >
          <PixelSprite sprite={SPRITES.folder} className="mb-3 h-9 w-9 text-red-500" />
          <h2 id="delete-title" className="text-xl font-bold text-primary">
            Delete your account?
          </h2>
          <div id="delete-body" className="mt-2 space-y-2 text-sm leading-relaxed text-secondary">
            <p>
              This permanently removes your account, every sign-in method and device, your folders and your
              request history. It can't be undone.
            </p>
            <p>Tabs and 16-bit tracks you requested stay in the shared library for everyone.</p>
          </div>
          <label htmlFor="delete-confirm" className="mt-4 block text-sm font-semibold text-primary">
            Type <span className="font-mono text-red-600 dark:text-red-300">{CONFIRM_WORD}</span> to confirm
          </label>
          <input
            ref={inputRef}
            id="delete-confirm"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            autoComplete="off"
            autoCapitalize="characters"
            spellCheck={false}
            className="mt-1.5 w-full border border-theme bg-card px-3 py-2 font-mono text-sm text-primary focus:border-red-500/60 focus:outline-none"
          />
          {error && (
            <p role="alert" className="mt-2 text-xs text-red-600 dark:text-red-300">
              {error}
            </p>
          )}
          <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              onClick={close}
              className="border border-theme px-4 py-2.5 font-pixel text-[8px] text-secondary hover:text-primary"
            >
              Keep my account
            </button>
            <button
              type="submit"
              disabled={typed.trim() !== CONFIRM_WORD || del.isPending}
              className="border border-red-600 bg-red-600 px-4 py-2.5 font-pixel text-[8px] text-white transition disabled:opacity-40"
            >
              {del.isPending ? "Deleting…" : "Delete forever"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

// ── Formatting ─────────────────────────────────────────────────────────────

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function relativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "—";
  const secs = Math.round((then - Date.now()) / 1000);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  const abs = Math.abs(secs);
  if (abs < 60) return "just now";
  if (abs < 3600) return rtf.format(Math.round(secs / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(secs / 3600), "hour");
  return rtf.format(Math.round(secs / 86400), "day");
}

/** "Firefox on Windows" from a user-agent string — good enough to recognise a device. */
function describeAgent(ua: string | null): string {
  if (!ua) return "Unknown device";
  const browser = /Edg\//.test(ua)
    ? "Edge"
    : /OPR\//.test(ua)
      ? "Opera"
      : /Firefox\//.test(ua)
        ? "Firefox"
        : /Chrome\//.test(ua)
          ? "Chrome"
          : /Safari\//.test(ua)
            ? "Safari"
            : "Browser";
  const os = /iPhone|iPad|iPod/.test(ua)
    ? "iOS"
    : /Android/.test(ua)
      ? "Android"
      : /Mac OS X/.test(ua)
        ? "macOS"
        : /Windows/.test(ua)
          ? "Windows"
          : /CrOS/.test(ua)
            ? "ChromeOS"
            : /Linux/.test(ua)
              ? "Linux"
              : "";
  return os ? `${browser} on ${os}` : browser;
}
