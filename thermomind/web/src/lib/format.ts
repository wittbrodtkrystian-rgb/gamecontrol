export type TempUnit = "C" | "F";

export function convert(value: number, unit: string, tempUnit: TempUnit): { value: number; unit: string } {
  if (unit === "°C" && tempUnit === "F") return { value: value * 1.8 + 32, unit: "°F" };
  return { value, unit };
}

const DIGITS: Record<string, number> = { "°C": 1, "°F": 1, "%": 0, MHz: 0, V: 3, W: 1, RPM: 0, GB: 1, MB: 0, FPS: 0, ms: 1, s: 0 };

export function fmtNumber(v: number | null | undefined, digits = 1, locale = "pl-PL"): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return v.toLocaleString(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtValue(v: number | null | undefined, unit: string, tempUnit: TempUnit = "C", locale = "pl-PL"): string {
  if (v === null || v === undefined) return "—";
  const c = convert(v, unit, tempUnit);
  return fmtNumber(c.value, DIGITS[c.unit] ?? 1, locale);
}

export function unitLabel(unit: string, tempUnit: TempUnit = "C"): string {
  return unit === "°C" && tempUnit === "F" ? "°F" : unit === "bool" ? "" : unit;
}

export function fmtDuration(seconds: number | null | undefined, lang: "pl" | "en" = "pl"): string {
  if (seconds === null || seconds === undefined) return "—";
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const dd = lang === "pl" ? "d" : "d";
  if (d > 0) return `${d} ${dd} ${h} h ${m} min`;
  if (h > 0) return `${h} h ${m} min`;
  if (m > 0) return `${m} min ${s % 60} s`;
  return `${s} s`;
}

export function fmtTime(ts: number | null | undefined, locale = "pl-PL", withDate = false): string {
  if (!ts) return "—";
  const d = new Date(ts * 1000);
  return withDate
    ? d.toLocaleString(locale, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })
    : d.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function fmtBytes(b: number | null | undefined): string {
  if (b === null || b === undefined) return "—";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  let v = b;
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i ? 1 : 0)} ${u[i]}`;
}

/** Poziom temperatury względem progów (do koloru pierścienia i ikony statusu). */
export function tempLevel(v: number | null | undefined, warn: number, crit: number): "ok" | "warn" | "crit" | "none" {
  if (v === null || v === undefined) return "none";
  return v >= crit ? "crit" : v >= warn ? "warn" : "ok";
}
