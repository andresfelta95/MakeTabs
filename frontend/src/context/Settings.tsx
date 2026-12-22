import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { readChoice, saveChoice } from "../lib/storage";

export type Theme = "dark" | "light" | "system";

interface Settings {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  /** What the theme comes down to right now. */
  mode: "dark" | "light";
  animations: boolean;
  setAnimations: (on: boolean) => void;
}

const SettingsContext = createContext<Settings | null>(null);

export function useSettings(): Settings {
  const settings = useContext(SettingsContext);
  if (!settings) throw new Error("useSettings must be used inside <SettingsProvider>");
  return settings;
}

const LIGHT = "(prefers-color-scheme: light)";

/** Theme and animations, remembered in this browser. */
export function SettingsProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => {
    const saved = readChoice("theme");
    return saved === "light" || saved === "system" ? saved : "dark";
  });
  const [animations, setAnimations] = useState(() => readChoice("animations") !== "off");
  const [systemLight, setSystemLight] = useState(() => matchMedia(LIGHT).matches);

  useEffect(() => {
    const media = matchMedia(LIGHT);
    const update = () => setSystemLight(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  const mode = theme === "system" ? (systemLight ? "light" : "dark") : theme;

  useEffect(() => saveChoice("theme", theme), [theme]);
  useEffect(() => saveChoice("animations", animations ? "on" : "off"), [animations]);
  // The page behind the app (over-scroll, scroll bars) takes the same colours.
  useEffect(() => {
    document.documentElement.dataset.mode = mode;
  }, [mode]);

  const value = useMemo<Settings>(
    () => ({ theme, setTheme, mode, animations, setAnimations }),
    [theme, mode, animations]
  );
  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}
