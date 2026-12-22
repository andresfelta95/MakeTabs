import { Link, NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import { useTheme } from "../context/ThemeContext";
import { EIGHTBITIFY_URL } from "../lib/eightbitify";
import { loginHref } from "../lib/safeNext";
import PixelSprite from "./PixelSprite";
import { SPRITES } from "../lib/sprites";
import { Led } from "./pixel";

interface LayoutProps {
  children: React.ReactNode;
}

export default function Layout({ children }: LayoutProps) {
  const { theme, toggle } = useTheme();

  return (
    <div className="flex min-h-screen flex-col bg-base text-primary">
      {import.meta.env.VITE_TEST_VERSION && (
        <p className="bg-accent px-3 py-1.5 text-center text-xs font-semibold text-on-accent">
          Preview of the new MakeTabs. Nothing you do here changes tabs.paisbru.com.
        </p>
      )}
      <header className="sticky top-0 z-10 border-b border-theme bg-elevated/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-2 px-3 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-2 sm:gap-6">
            <Link to="/" className="flex shrink-0 items-center gap-2.5" aria-label="MakeTabs home">
              <PixelSprite sprite={SPRITES.pick} className="h-6 w-6 text-accent pix-glow" />
              <span className="hidden font-pixel text-[13px] tracking-tight md:inline">
                Make<span className="text-accent">Tabs</span>
              </span>
            </Link>

            <nav className="flex items-center gap-0.5 sm:gap-1" aria-label="Main">
              <PageLink to="/" label="Home" sprite={SPRITES.amp} />
              <PageLink to="/tabs" label="Tabs" sprite={SPRITES.pick} />
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-1.5 sm:gap-3">
            <span className="hidden items-center gap-1.5 font-mono text-[10px] uppercase tracking-widest text-secondary lg:flex">
              <Led pulse /> rig on
            </span>
            <button
              onClick={toggle}
              aria-label="Toggle theme"
              className="rounded-full p-2 text-secondary transition-colors hover:bg-card-hover hover:text-primary"
            >
              {theme === "dark" ? <SunIcon /> : <MoonIcon />}
            </button>
            <AccountEntry />
          </div>
        </div>
        {/* Amp power-line: a hairline of warm glow under the header */}
        <div className="h-px w-full bg-gradient-to-r from-transparent via-accent/50 to-transparent" />
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6">{children}</main>
      <footer className="px-4 py-6 text-center text-xs text-secondary">
        Want an 8-bit version?{" "}
        <a href={EIGHTBITIFY_URL} className="underline underline-offset-2 hover:text-primary">
          Try 8bitify
        </a>
      </footer>
    </div>
  );
}

function PageLink({
  to,
  label,
  sprite,
}: {
  to: string;
  label: string;
  sprite: (typeof SPRITES)[keyof typeof SPRITES];
}) {
  return (
    <NavLink
      to={to}
      end={to === "/"}
      className={({ isActive }) =>
        `flex items-center gap-1.5 whitespace-nowrap px-2 py-1.5 text-sm font-semibold transition-colors sm:px-2.5 ${
          isActive ? "bg-accent-soft text-accent" : "text-secondary hover:bg-card-hover hover:text-primary"
        }`
      }
    >
      {/* Phones get labels only. */}
      <PixelSprite sprite={sprite} className="hidden h-4 w-4 shrink-0 sm:block" />
      {label}
    </NavLink>
  );
}

/** Signed in: your initial + name, linking to /account. Guests: "Sign in". */
function AccountEntry() {
  const { user, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) return <span className="h-8 w-8" aria-hidden />;

  if (!user) {
    return (
      <Link
        to={loginHref(`${location.pathname}${location.search}`)}
        className="flex items-center gap-1.5 whitespace-nowrap border border-accent/60 px-2 py-2 font-pixel text-[8px] text-accent sm:px-2.5
                   transition-colors hover:bg-accent hover:text-on-accent"
      >
        Sign in
      </Link>
    );
  }

  const name = user.display_name || user.email || "Account";
  const initial = name.trim().charAt(0).toUpperCase() || "?";
  return (
    <NavLink
      to="/account"
      title="Your account"
      aria-label={`Your account (${name})`}
      className={({ isActive }) =>
        `flex items-center gap-2 border py-1 pl-1 pr-1 transition-colors sm:pr-2.5 ${
          isActive ? "border-accent/60 bg-accent-soft" : "border-theme hover:border-accent/40"
        }`
      }
    >
      <span aria-hidden className="flex h-6 w-6 items-center justify-center bg-accent font-pixel text-[9px] text-on-accent">
        {initial}
      </span>
      <span className="hidden max-w-[9rem] truncate text-sm text-secondary sm:block">{name}</span>
    </NavLink>
  );
}

function SunIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="12" cy="12" r="5" />
      <line x1="12" y1="1" x2="12" y2="3" />
      <line x1="12" y1="21" x2="12" y2="23" />
      <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
      <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
      <line x1="1" y1="12" x2="3" y2="12" />
      <line x1="21" y1="12" x2="23" y2="12" />
      <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
      <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
    </svg>
  );
}

function MoonIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M21 12.79A9 9 0 1111.21 3a7 7 0 109.79 9.79z" />
    </svg>
  );
}
