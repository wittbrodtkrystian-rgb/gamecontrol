import { motion } from "framer-motion";
import { memo, useMemo } from "react";

/** Łuk temperatury/obciążenia (270°). Kolor statusu tylko z ikoną/etykietą obok (wywołujący). */
export const ArcGauge = memo(function ArcGauge({ value, max = 100, warn, crit, size = 112, children, label }: {
  value: number | null; max?: number; warn?: number; crit?: number; size?: number; children?: React.ReactNode; label: string;
}) {
  const r = 44;
  const C = 2 * Math.PI * r;
  const arc = C * 0.75;
  const pct = value === null ? 0 : Math.max(0, Math.min(1, value / max));
  const color = value === null ? "var(--tm-border-strong)" : crit !== undefined && value >= crit ? "var(--tm-crit)" : warn !== undefined && value >= warn ? "var(--tm-warn)" : "var(--tm-accent)";
  const tick = (v: number | undefined) => {
    if (v === undefined) return null;
    const a = (135 + 270 * Math.min(1, v / max)) * (Math.PI / 180);
    return <line x1={50 + 38 * Math.cos(a)} y1={50 + 38 * Math.sin(a)} x2={50 + 49 * Math.cos(a)} y2={50 + 49 * Math.sin(a)} stroke="var(--tm-muted)" strokeWidth={1.2} strokeLinecap="round" opacity={0.6} />;
  };
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg viewBox="0 0 100 100" width={size} height={size} className="-rotate-0">
        <circle cx="50" cy="50" r={r} fill="none" stroke="var(--tm-border)" strokeWidth="6" strokeDasharray={`${arc} ${C}`} strokeLinecap="round" transform="rotate(135 50 50)" />
        <motion.circle cx="50" cy="50" r={r} fill="none" stroke={color} strokeWidth="6" strokeLinecap="round" transform="rotate(135 50 50)"
          strokeDasharray={`${arc} ${C}`} initial={false} animate={{ strokeDashoffset: arc * (1 - pct) }} transition={{ duration: 0.6, ease: "easeOut" }} />
        {tick(warn)}
        {tick(crit)}
      </svg>
      <div className="absolute inset-0 grid place-items-center">{children}</div>
    </div>
  );
});

/** Lekka linia trendu w SVG (bez biblioteki — renderowana przy każdej próbce). */
export const Sparkline = memo(function Sparkline({ points, height = 34, color = "var(--tm-accent)", min, max, label }: {
  points: [number, number][]; height?: number; color?: string; min?: number; max?: number; label?: string;
}) {
  const d = useMemo(() => {
    if (points.length < 2) return null;
    const xs = points.map((p) => p[0]);
    const ys = points.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    let y0 = min ?? Math.min(...ys), y1 = max ?? Math.max(...ys);
    if (y1 - y0 < 1e-6) { y0 -= 1; y1 += 1; }
    const W = 200, H = height;
    const sx = (x: number) => ((x - x0) / (x1 - x0 || 1)) * W;
    const sy = (y: number) => H - 2 - ((y - y0) / (y1 - y0)) * (H - 4);
    const line = points.map((p, i) => `${i ? "L" : "M"}${sx(p[0]).toFixed(1)},${sy(p[1]).toFixed(1)}`).join("");
    return { line, area: `${line}L${W},${H}L0,${H}Z` };
  }, [points, height, min, max]);
  if (!d) return <div style={{ height }} />;
  return (
    <svg viewBox={`0 0 200 ${height}`} preserveAspectRatio="none" width="100%" height={height} role="img" aria-label={label} className="block overflow-visible">
      <path d={d.area} fill={color} opacity={0.08} />
      <path d={d.line} fill="none" stroke={color} strokeWidth={1.6} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  );
});

/** Pierścień wyniku 0–100 (Hardware Health). */
export function ScoreRing({ score, size = 148 }: { score: number | null; size?: number }) {
  const r = 52, C = 2 * Math.PI * r;
  const pct = score === null ? 0 : score / 100;
  const color = score === null ? "var(--tm-border-strong)" : score >= 80 ? "var(--tm-ok)" : score >= 60 ? "var(--tm-warn)" : "var(--tm-crit)";
  return (
    <svg viewBox="0 0 120 120" width={size} height={size} aria-hidden>
      <circle cx="60" cy="60" r={r} fill="none" stroke="var(--tm-border)" strokeWidth="8" />
      <motion.circle cx="60" cy="60" r={r} fill="none" stroke={color} strokeWidth="8" strokeLinecap="round" transform="rotate(-90 60 60)"
        strokeDasharray={C} initial={{ strokeDashoffset: C }} animate={{ strokeDashoffset: C * (1 - pct) }} transition={{ duration: 0.9, ease: "easeOut" }} />
    </svg>
  );
}
