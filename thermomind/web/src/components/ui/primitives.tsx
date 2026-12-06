import { AlertTriangle, CheckCircle2, CircleAlert, Info, type LucideIcon } from "lucide-react";
import { motion } from "framer-motion";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";
import { usePrefs } from "../../lib/prefs";
import type { Certainty, Severity } from "../../lib/types";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Panel({ children, className, title, icon: Icon, actions, pad = true }: {
  children: ReactNode; className?: string; title?: ReactNode; icon?: LucideIcon; actions?: ReactNode; pad?: boolean;
}) {
  return (
    <section className={cx("glass rounded-[18px] min-w-0", pad && "p-4 sm:p-5", className)}>
      {(title || actions) && (
        <header className="mb-3 flex items-center justify-between gap-3">
          <h2 className="flex min-w-0 items-center gap-2 text-[13px] font-medium tracking-tight text-fg">
            {Icon && <Icon size={16} strokeWidth={1.75} className="shrink-0 text-accent" aria-hidden />}
            <span className="truncate">{title}</span>
          </h2>
          {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="font-[family-name:var(--font-display)] text-[26px] font-semibold tracking-[-0.02em] text-fg sm:text-[30px]">{title}</h1>
        {subtitle && <p className="mt-1 text-[13px] text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

type BtnVariant = "primary" | "ghost" | "subtle" | "danger";
export function Button({ variant = "subtle", icon: Icon, children, className, size = "md", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: BtnVariant; icon?: LucideIcon; size?: "sm" | "md";
}) {
  const v: Record<BtnVariant, string> = {
    primary: "bg-accent text-[#04121f] hover:brightness-110 font-medium shadow-[0_6px_20px_-10px_var(--tm-accent)]",
    subtle: "bg-surface-strong text-fg border border-line hover:border-line-strong",
    ghost: "text-muted hover:text-fg hover:bg-surface-strong",
    danger: "bg-crit/12 text-crit border border-crit/30 hover:bg-crit/20",
  };
  return (
    <button
      type="button"
      className={cx(
        "inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-[10px] transition-[background,border,color,filter] duration-150 disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "h-8 px-2.5 text-[12px]" : "h-9 px-3.5 text-[13px]",
        v[variant],
        className,
      )}
      {...rest}
    >
      {Icon && <Icon size={size === "sm" ? 14 : 15} strokeWidth={1.75} aria-hidden />}
      {children}
    </button>
  );
}

export function IconButton({ icon: Icon, label, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { icon: LucideIcon; label: string }) {
  return (
    <button type="button" aria-label={label} title={label}
      className={cx("grid h-8 w-8 place-items-center rounded-[9px] text-muted transition hover:bg-surface-strong hover:text-fg", className)} {...rest}>
      <Icon size={15} strokeWidth={1.75} aria-hidden />
    </button>
  );
}

export function Segmented<T extends string | number>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="relative inline-flex rounded-[11px] border border-line bg-surface p-0.5">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button key={String(o.value)} type="button" role="radio" aria-checked={active} onClick={() => onChange(o.value)}
            className={cx("relative z-10 h-7 rounded-[9px] px-3 text-[12px] transition-colors", active ? "text-fg" : "text-muted hover:text-fg")}>
            {active && <motion.span layoutId={`seg-${label}`} className="absolute inset-0 -z-10 rounded-[9px] border border-line-strong bg-surface-strong" transition={{ type: "spring", bounce: 0.15, duration: 0.35 }} />}
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function Toggle({ checked, onChange, label, disabled, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean; hint?: string }) {
  return (
    <label className={cx("flex items-start justify-between gap-4 py-2", disabled && "opacity-55")}>
      <span className="min-w-0">
        <span className="block text-[13px] text-fg">{label}</span>
        {hint && <span className="mt-0.5 block text-[12px] text-muted">{hint}</span>}
      </span>
      <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
        className={cx("relative mt-0.5 h-[22px] w-[38px] shrink-0 rounded-full border transition-colors", checked ? "border-accent/60 bg-accent/80" : "border-line-strong bg-surface-strong")}>
        <motion.span className="absolute top-[2px] h-4 w-4 rounded-full bg-white shadow" animate={{ left: checked ? 18 : 2 }} transition={{ type: "spring", stiffness: 500, damping: 32 }} />
      </button>
    </label>
  );
}

export function Field({ label, hint, children, error }: { label: string; hint?: string; children: ReactNode; error?: string | null }) {
  return (
    <label className="block py-1.5">
      <span className="mb-1 block text-[12px] text-muted">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[11px] text-faint">{hint}</span>}
      {error && <span className="mt-1 block text-[11px] text-crit">{error}</span>}
    </label>
  );
}

const inputCls = "h-9 w-full rounded-[10px] border border-line bg-surface px-3 text-[13px] text-fg placeholder:text-faint focus:border-accent/60 focus:outline-none";
export const Input = (p: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(inputCls, "num", p.className)} />;
export const Select = (p: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(inputCls, "pr-8", p.className)} />;

const SEV_META: Record<Severity | "ok", { icon: LucideIcon; cls: string; key: "sev.info" | "sev.warning" | "sev.critical" | "sev.ok" }> = {
  info: { icon: Info, cls: "text-accent bg-accent/10 border-accent/25", key: "sev.info" },
  warning: { icon: AlertTriangle, cls: "text-warn bg-warn/10 border-warn/25", key: "sev.warning" },
  critical: { icon: CircleAlert, cls: "text-crit bg-crit/10 border-crit/30", key: "sev.critical" },
  ok: { icon: CheckCircle2, cls: "text-ok bg-ok/10 border-ok/25", key: "sev.ok" },
};

/** Status zawsze jako ikona + etykieta (nigdy sam kolor). */
export function SeverityBadge({ severity, label }: { severity: Severity | "ok"; label?: string }) {
  const { t } = usePrefs();
  const m = SEV_META[severity];
  return (
    <span className={cx("inline-flex h-6 items-center gap-1 rounded-full border px-2 text-[11px] font-medium", m.cls)}>
      <m.icon size={12} strokeWidth={2} aria-hidden />
      {label ?? t(m.key)}
    </span>
  );
}

export function SeverityIcon({ severity, size = 16 }: { severity: Severity | "ok"; size?: number }) {
  const m = SEV_META[severity];
  return <m.icon size={size} strokeWidth={1.9} className={m.cls.split(" ")[0]} aria-hidden />;
}

export function CertaintyBadge({ certainty }: { certainty: Certainty }) {
  const { t } = usePrefs();
  const dots = certainty === "confirmed" ? 3 : certainty === "likely" ? 2 : 1;
  return (
    <span className="inline-flex h-6 items-center gap-1.5 rounded-full border border-line px-2 text-[11px] text-muted" title={t(`cert.${certainty}`)}>
      <span className="flex gap-0.5" aria-hidden>
        {[0, 1, 2].map((i) => <span key={i} className={cx("h-1.5 w-1.5 rounded-full", i < dots ? "bg-fg/80" : "bg-line-strong")} />)}
      </span>
      {t(`cert.${certainty}`)}
    </span>
  );
}

export function Chip({ children, tone = "muted", className }: { children: ReactNode; tone?: "muted" | "accent" | "warn" | "ok" | "crit"; className?: string }) {
  const tones = {
    muted: "border-line text-muted", accent: "border-accent/30 text-accent bg-accent/8", warn: "border-warn/30 text-warn bg-warn/8",
    ok: "border-ok/30 text-ok bg-ok/8", crit: "border-crit/30 text-crit bg-crit/8",
  };
  return <span className={cx("inline-flex h-[22px] items-center gap-1 rounded-full border px-2 text-[11px] font-medium", tones[tone], className)}>{children}</span>;
}

export function NoData({ hint, compact }: { hint?: string; compact?: boolean }) {
  const { t } = usePrefs();
  return (
    <div className={cx("flex flex-col items-start text-muted", compact ? "gap-0" : "gap-1 py-2")} title={hint ?? t("common.noDataHint")}>
      <span className="text-[13px]">{t("common.noData")}</span>
      {!compact && <span className="text-[11px] text-faint">{hint ?? t("common.noDataHint")}</span>}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, body, action }: { icon: LucideIcon; title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-10 text-center">
      <div className="grid h-11 w-11 place-items-center rounded-[14px] border border-line bg-surface-strong text-accent"><Icon size={20} strokeWidth={1.6} aria-hidden /></div>
      <p className="text-[14px] font-medium text-fg">{title}</p>
      {body && <p className="max-w-md text-[12.5px] text-muted">{body}</p>}
      {action}
    </div>
  );
}

export function Meter({ value, max = 100, tone = "accent", label }: { value: number | null; max?: number; tone?: "accent" | "warn" | "crit" | "ok"; label?: string }) {
  const pct = value === null ? 0 : Math.max(0, Math.min(100, (100 * value) / max));
  const col = { accent: "var(--tm-accent)", warn: "var(--tm-warn)", crit: "var(--tm-crit)", ok: "var(--tm-ok)" }[tone];
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-line" role="meter" aria-valuenow={value ?? undefined} aria-valuemin={0} aria-valuemax={max} aria-label={label}>
      <motion.div className="h-full rounded-full" style={{ background: col }} initial={false} animate={{ width: `${pct}%` }} transition={{ duration: 0.5, ease: "easeOut" }} />
    </div>
  );
}

export function Kpi({ label, value, unit, sub, tone }: { label: string; value: string; unit?: string; sub?: ReactNode; tone?: "warn" | "crit" | "ok" }) {
  return (
    <div className="min-w-0">
      <div className="label-caps">{label}</div>
      <div className={cx("num mt-1 font-[family-name:var(--font-display)] text-[26px] font-semibold leading-none tracking-tight", tone === "warn" ? "text-warn" : tone === "crit" ? "text-crit" : "text-fg")}>
        {value}
        {unit && <span className="ml-1 text-[13px] font-normal text-muted">{unit}</span>}
      </div>
      {sub && <div className="mt-1.5 text-[11.5px] text-muted">{sub}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, tabs, onChange }: { value: T; tabs: { id: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div role="tablist" className="mb-4 flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((tb) => (
        <button key={tb.id} role="tab" aria-selected={value === tb.id} type="button" onClick={() => onChange(tb.id)}
          className={cx("relative h-9 shrink-0 px-3 text-[13px] transition-colors", value === tb.id ? "text-fg" : "text-muted hover:text-fg")}>
          {tb.label}
          {value === tb.id && <motion.span layoutId="tab-underline" className="absolute inset-x-2 -bottom-px h-[2px] rounded-full bg-accent" />}
        </button>
      ))}
    </div>
  );
}
