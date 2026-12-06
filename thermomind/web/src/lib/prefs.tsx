// Preferencje interfejsu (motyw, język, jednostka) + tłumaczenia. Zapis w localStorage.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { en } from "./i18n/en";
import { pl, type Key } from "./i18n/pl";
import type { TempUnit } from "./format";

export type Theme = "glass" | "dark" | "light";
export type Lang = "pl" | "en";

const DICTS = { pl, en } as const;

export function translate(lang: Lang, key: Key, params?: Record<string, string | number>): string {
  let s: string = DICTS[lang][key] ?? pl[key] ?? key;
  if (params) for (const [k, v] of Object.entries(params)) s = s.replaceAll(`{${k}}`, String(v));
  return s;
}

interface Prefs {
  theme: Theme;
  lang: Lang;
  unit: TempUnit;
  setTheme: (t: Theme) => void;
  setLang: (l: Lang) => void;
  setUnit: (u: TempUnit) => void;
  t: (key: Key, params?: Record<string, string | number>) => string;
  locale: string;
}

const Ctx = createContext<Prefs | null>(null);

function stored<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  const v = typeof localStorage !== "undefined" ? localStorage.getItem(key) : null;
  return allowed.includes(v as T) ? (v as T) : fallback;
}

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeS] = useState<Theme>(() => stored("tm.theme", ["glass", "dark", "light"] as const, "glass"));
  const [lang, setLangS] = useState<Lang>(() =>
    stored("tm.lang", ["pl", "en"] as const, navigator.language?.startsWith("pl") || !navigator.language ? "pl" : "en"),
  );
  const [unit, setUnitS] = useState<TempUnit>(() => stored("tm.unit", ["C", "F"] as const, "C"));

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "light" ? "#eef2f7" : "#071321");
  }, [theme]);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const setTheme = useCallback((t: Theme) => (localStorage.setItem("tm.theme", t), setThemeS(t)), []);
  const setLang = useCallback((l: Lang) => (localStorage.setItem("tm.lang", l), setLangS(l)), []);
  const setUnit = useCallback((u: TempUnit) => (localStorage.setItem("tm.unit", u), setUnitS(u)), []);
  const t = useCallback((key: Key, params?: Record<string, string | number>) => translate(lang, key, params), [lang]);

  const value = useMemo(
    () => ({ theme, lang, unit, setTheme, setLang, setUnit, t, locale: lang === "pl" ? "pl-PL" : "en-GB" }),
    [theme, lang, unit, setTheme, setLang, setUnit, t],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function usePrefs(): Prefs {
  const c = useContext(Ctx);
  if (!c) throw new Error("PrefsProvider missing");
  return c;
}
