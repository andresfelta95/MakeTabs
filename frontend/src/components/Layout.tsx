import { useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { IconButton, LinkButton, Logo, Modal, Select, Spinner, Toggle } from "pixelkit";
import { useAuth } from "../hooks/useAuth";
import { useNarrow } from "../hooks/useNarrow";
import { useSettings, type Theme } from "../context/Settings";
import { EIGHTBITIFY_URL } from "../lib/eightbitify";
import { loginHref } from "../lib/safeNext";

interface LayoutProps {
  /** Shown in the browser tab before the site's name. */
  title?: string;
  /** For short pages such as sign-in: one narrow column. */
  narrow?: boolean;
  children: ReactNode;
}

export default function Layout({ title, narrow, children }: LayoutProps) {
  useEffect(() => {
    document.title = title ? `${title} | MakeTabs` : "MakeTabs: guitar tabs for any song";
  }, [title]);

  const [settings, setSettings] = useState(false);
  return (
    <>
      <a href="#content" className="skip-link">
        Skip to the content
      </a>
      {import.meta.env.VITE_TEST_VERSION && (
        <p className="preview-note">
          Preview of the new MakeTabs. Nothing you do here changes tabs.paisbru.com.
        </p>
      )}
      <Header onSettings={() => setSettings(true)} />
      <main id="content" tabIndex={-1} className={narrow ? "page page-narrow" : "page"}>
        {children}
      </main>
      <footer className="app-footer pk-dim">
        <p>
          Want an 8-bit version? <a href={EIGHTBITIFY_URL}>Try 8bitify</a>
        </p>
        <p>© 2027 Andres Tangarife</p>
      </footer>
      <SettingsDialog open={settings} onClose={() => setSettings(false)} />
    </>
  );
}

/** The whole page while something it cannot do without is loading. */
export function LoadingPage({ label = "Loading" }: { label?: string }) {
  return (
    <Layout>
      <Loading label={label} />
    </Layout>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <p className="loading pk-dim" role="status">
      <Spinner /> {label}…
    </p>
  );
}

function Header({ onSettings }: { onSettings: () => void }) {
  const { pathname } = useLocation();
  const phone = useNarrow();
  return (
    <header className="app-header pk-rack">
      <div>
        <a href="/" className="brand" aria-label="MakeTabs, home">
          <Logo app="maketabs" height={phone ? 24 : 30} />
        </a>
        <nav aria-label="Main" className="pk-nav">
          <a href="/" aria-current={pathname === "/" ? "page" : undefined}>
            Home
          </a>
          <a
            href="/tabs"
            aria-current={pathname === "/tabs" ? "page" : pathname.startsWith("/tab/") ? "true" : undefined}
          >
            Tabs
          </a>
        </nav>
        <span className="grow" />
        <IconButton icon="settings" label="Settings" onClick={onSettings} />
        <AccountEntry />
      </div>
    </header>
  );
}

function SettingsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { theme, setTheme, animations, setAnimations } = useSettings();
  return (
    <Modal open={open} onClose={onClose} title="Settings">
      <Select label="Colours" value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
        <option value="dark">Dark</option>
        <option value="light">Light</option>
        <option value="system">Same as this device</option>
      </Select>
      <Toggle label="Animations" checked={animations} onChange={(e) => setAnimations(e.target.checked)} />
      <p className="pk-dim small">Remembered in this browser.</p>
    </Modal>
  );
}

/** Signed in: your name, linking to /account. Guests: "Sign in". */
function AccountEntry() {
  const { user, isLoading } = useAuth();
  const { pathname, search } = useLocation();

  if (isLoading) return <span className="account-gap" aria-hidden />;
  if (!user) {
    if (pathname === "/login") return null;
    return (
      <LinkButton href={loginHref(`${pathname}${search}`)} icon="user" className="account" aria-label="Sign in">
        Sign in
      </LinkButton>
    );
  }
  const name = user.display_name || user.email || "Account";
  return (
    <LinkButton
      href="/account"
      icon="user"
      className="account"
      title="Your account"
      aria-label={`Your account (${name})`}
      aria-current={pathname === "/account" ? "page" : undefined}
    >
      {name}
    </LinkButton>
  );
}
