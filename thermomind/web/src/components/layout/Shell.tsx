import { AnimatePresence, motion } from "framer-motion";
import {
  AudioLines, Box, Ellipsis, Gamepad2, HeartPulse, LayoutGrid, PanelLeftClose, PanelLeftOpen, Settings, Smartphone, Stethoscope, type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Key } from "../../lib/i18n/pl";
import { usePrefs } from "../../lib/prefs";
import { useConnection } from "../../lib/telemetry";
import { cx } from "../ui/primitives";

export interface NavItem { path: string; key: Key; icon: LucideIcon; primary?: boolean; planned?: boolean }

export const NAV: NavItem[] = [
  { path: "/", key: "nav.dashboard", icon: LayoutGrid, primary: true },
  { path: "/doctor", key: "nav.doctor", icon: Stethoscope, primary: true },
  { path: "/blackbox", key: "nav.blackbox", icon: Box, primary: true },
  { path: "/gaming", key: "nav.gaming", icon: Gamepad2, primary: true },
  { path: "/health", key: "nav.health", icon: HeartPulse },
  { path: "/audio", key: "nav.audio", icon: AudioLines },
  { path: "/remote", key: "nav.remote", icon: Smartphone, planned: true },
  { path: "/settings", key: "nav.settings", icon: Settings },
];

export const isActive = (route: string, path: string) => (path === "/" ? route === "/" : route.startsWith(path));

function Logo({ compact }: { compact?: boolean }) {
  const { t } = usePrefs();
  return (
    <div className="flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" width={28} height={28} className="shrink-0" />
      {!compact && (
        <div className="min-w-0 leading-tight">
          <div className="font-[family-name:var(--font-display)] text-[15px] font-semibold tracking-tight text-fg">ThermoMind</div>
          <div className="truncate text-[10.5px] text-faint">{t("app.tagline")}</div>
        </div>
      )}
    </div>
  );
}

export function ConnPill() {
  const { conn, mode } = useConnection();
  const { t } = usePrefs();
  const dot = conn === "open" ? "bg-ok" : conn === "connecting" ? "bg-warn animate-pulse" : "bg-crit";
  return (
    <div className="flex items-center gap-2">
      {mode === "demo" && (
        <span className="inline-flex h-6 items-center rounded-full border border-warn/40 bg-warn/12 px-2.5 text-[10.5px] font-semibold tracking-[0.08em] text-warn">{t("mode.demo")}</span>
      )}
      <span className="inline-flex h-6 items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 text-[11px] text-muted" role="status">
        <span className={cx("h-1.5 w-1.5 rounded-full", dot)} aria-hidden />
        <span className="hidden sm:inline">{conn === "open" ? (mode === "demo" ? t("conn.open") : t("mode.live")) : t(`conn.${conn}`)}</span>
        <span className="sm:hidden">{t(`conn.${conn}`).split(" ")[0]}</span>
      </span>
    </div>
  );
}

function Sidebar({ route, go, collapsed, setCollapsed }: { route: string; go: (p: string) => void; collapsed: boolean; setCollapsed: (v: boolean) => void }) {
  const { t } = usePrefs();
  return (
    <motion.aside
      initial={false}
      animate={{ width: collapsed ? 76 : 244 }}
      transition={{ type: "spring", bounce: 0, duration: 0.35 }}
      className="glass fixed inset-y-3 left-3 z-30 hidden flex-col rounded-[22px] p-3 lg:flex"
      aria-label="Nawigacja"
    >
      <div className={cx("mb-6 mt-1 flex items-center", collapsed ? "justify-center" : "px-2")}>
        <Logo compact={collapsed} />
      </div>
      <nav className="flex flex-1 flex-col gap-1">
        {NAV.map((n) => {
          const active = isActive(route, n.path);
          return (
            <a key={n.path} href={n.path} onClick={(e) => { e.preventDefault(); go(n.path); }} aria-current={active ? "page" : undefined}
              title={collapsed ? t(n.key) : undefined}
              className={cx("relative flex h-10 items-center gap-3 rounded-[12px] text-[13px] transition-colors", collapsed ? "justify-center" : "px-3",
                active ? "text-fg" : "text-muted hover:bg-surface-strong hover:text-fg")}>
              {active && <motion.span layoutId="nav-active" className="absolute inset-0 rounded-[12px] border border-line-strong bg-surface-strong" transition={{ type: "spring", bounce: 0.12, duration: 0.4 }} />}
              <n.icon size={18} strokeWidth={1.7} className={cx("relative shrink-0", active && "text-accent")} aria-hidden />
              {!collapsed && <span className="relative flex-1 truncate">{t(n.key)}</span>}
              {!collapsed && n.planned && <span className="relative text-[10px] text-faint">{t("common.planned")}</span>}
            </a>
          );
        })}
      </nav>
      <button type="button" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? t("nav.expand") : t("nav.collapse")}
        className={cx("flex h-9 items-center gap-2 rounded-[10px] text-[12px] text-faint hover:bg-surface-strong hover:text-fg", collapsed ? "justify-center" : "px-3")}>
        {collapsed ? <PanelLeftOpen size={16} strokeWidth={1.7} aria-hidden /> : <PanelLeftClose size={16} strokeWidth={1.7} aria-hidden />}
        {!collapsed && t("nav.collapse")}
      </button>
    </motion.aside>
  );
}

function MobileDock({ route, go }: { route: string; go: (p: string) => void }) {
  const { t } = usePrefs();
  const [more, setMore] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const primary = NAV.filter((n) => n.primary);
  const rest = NAV.filter((n) => !n.primary);
  const restActive = rest.some((n) => isActive(route, n.path));
  useEffect(() => {
    if (!more) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setMore(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setMore(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => (document.removeEventListener("mousedown", close), document.removeEventListener("keydown", esc));
  }, [more]);
  const item = (n: NavItem, onClick: () => void, active: boolean) => (
    <a key={n.path} href={n.path} onClick={(e) => { e.preventDefault(); onClick(); }} aria-current={active ? "page" : undefined}
      className={cx("relative flex h-12 flex-1 flex-col items-center justify-center gap-0.5 rounded-[14px] text-[10px]", active ? "text-fg" : "text-muted")}>
      {active && <motion.span layoutId="dock-active" className="absolute inset-0 rounded-[14px] bg-surface-strong" />}
      <n.icon size={19} strokeWidth={1.7} className={cx("relative", active && "text-accent")} aria-hidden />
      <span className="relative max-w-full truncate px-1">{t(n.key)}</span>
    </a>
  );
  return (
    <div ref={ref} className="fixed inset-x-3 bottom-3 z-40 lg:hidden" style={{ paddingBottom: "env(safe-area-inset-bottom)" }}>
      <AnimatePresence>
        {more && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 10 }}
            className="glass absolute bottom-[68px] right-0 w-56 rounded-[18px] p-1.5" role="menu">
            {rest.map((n) => (
              <a key={n.path} href={n.path} role="menuitem" onClick={(e) => { e.preventDefault(); go(n.path); setMore(false); }}
                className={cx("flex h-11 items-center gap-3 rounded-[12px] px-3 text-[13px]", isActive(route, n.path) ? "bg-surface-strong text-fg" : "text-muted")}>
                <n.icon size={17} strokeWidth={1.7} aria-hidden /> <span className="flex-1">{t(n.key)}</span>
                {n.planned && <span className="text-[10px] text-faint">{t("common.planned")}</span>}
              </a>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
      <nav className="glass mx-auto flex max-w-md items-center gap-1 rounded-[20px] p-1.5" aria-label="Nawigacja">
        {primary.map((n) => item(n, () => go(n.path), isActive(route, n.path)))}
        <button type="button" onClick={() => setMore(!more)} aria-expanded={more} aria-haspopup="menu"
          className={cx("relative flex h-12 flex-1 flex-col items-center justify-center gap-0.5 rounded-[14px] text-[10px]", restActive || more ? "text-fg" : "text-muted")}>
          {restActive && <span className="absolute inset-0 rounded-[14px] bg-surface-strong" />}
          <Ellipsis size={19} strokeWidth={1.7} className={cx("relative", restActive && "text-accent")} aria-hidden />
          <span className="relative">{restActive ? t(rest.find((n) => isActive(route, n.path))!.key) : "…"}</span>
        </button>
      </nav>
    </div>
  );
}

export function Shell({ route, go, children }: { route: string; go: (p: string) => void; children: ReactNode }) {
  const { t } = usePrefs();
  const { mode } = useConnection();
  const [collapsed, setCollapsedS] = useState(() => localStorage.getItem("tm.nav.collapsed") === "1");
  const setCollapsed = (v: boolean) => (localStorage.setItem("tm.nav.collapsed", v ? "1" : "0"), setCollapsedS(v));
  return (
    <div className="min-h-dvh">
      <div className="tm-backdrop" aria-hidden />
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-solid focus:px-3 focus:py-2">Przejdź do treści</a>
      <Sidebar route={route} go={go} collapsed={collapsed} setCollapsed={setCollapsed} />
      <div className={cx("transition-[padding] duration-300", collapsed ? "lg:pl-[92px]" : "lg:pl-[260px]")}>
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 px-4 backdrop-blur-md sm:px-6 lg:bg-transparent lg:backdrop-blur-none">
          <div className="lg:hidden"><Logo compact /></div>
          <div className="hidden lg:block" />
          <ConnPill />
        </header>
        {mode === "demo" && (
          <div className="mx-4 mb-4 rounded-[14px] border border-warn/30 bg-warn/8 px-4 py-2.5 text-[12.5px] text-warn sm:mx-6" role="note">
            <strong className="mr-1.5 font-semibold tracking-wide">{t("mode.demo")}</strong>
            <span className="text-fg/85">{t("mode.demoBanner")}</span>
          </div>
        )}
        <main id="main" className="mx-auto max-w-[1600px] px-4 pb-32 sm:px-6 lg:pb-10">{children}</main>
      </div>
      <MobileDock route={route} go={go} />
    </div>
  );
}
