import { memo } from "react";
import { fmtValue, unitLabel } from "../../lib/format";
import { usePrefs } from "../../lib/prefs";
import { useAvailability, useMetric } from "../../lib/telemetry";
import { cx } from "../ui/primitives";

/** Jedna metryka: wartość bieżąca + min/śr./maks od początku statystyk. Brak odczytu → „Brak danych”. */
export const MetricRow = memo(function MetricRow({ id, label, dense }: { id: string; label?: string; dense?: boolean }) {
  const { reading, stats } = useMetric(id);
  const { unit: tu, locale, t } = usePrefs();
  const name = label ?? reading?.label ?? id;
  if (!reading || reading.value === null) {
    return (
      <div className="flex items-baseline justify-between gap-3 py-1.5" title={t("common.noDataHint")}>
        <span className="truncate text-[12.5px] text-muted">{name}</span>
        <span className="shrink-0 text-[12px] text-faint">{t("common.noData")}</span>
      </div>
    );
  }
  const u = unitLabel(reading.unit, tu);
  const f = (v: number | null | undefined) => fmtValue(v, reading.unit, tu, locale);
  const nominal = reading.quality === "nominal";
  return (
    <div className={cx("grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3", dense ? "py-1" : "py-1.5")}>
      <span className="truncate text-[12.5px] text-muted" title={`${name} · ${t("common.source")}: ${reading.source}`}>{name}</span>
      <span className="num text-right text-[14px] font-medium text-fg" title={nominal ? t("common.nominal") : undefined}>
        {nominal && <span className="mr-0.5 text-faint">≈</span>}
        {f(reading.value)}
        {u && <span className="ml-0.5 text-[11px] font-normal text-muted">{u}</span>}
      </span>
      {stats && stats.n > 1 && !dense && (
        <span className="num col-span-2 text-[10.5px] text-faint">
          {t("common.min")} {f(stats.min)} · {t("common.avg")} {f(stats.avg)} · {t("common.max")} {f(stats.max)}
        </span>
      )}
    </div>
  );
});

/** Lista metryk: dostępne jako wiersze, niedostępne zbiorczo w jednej linii (bez udawania wartości). */
export function MetricList({ items, dense }: { items: { id: string; label: string }[]; dense?: boolean }) {
  const avail = useAvailability(items.map((i) => i.id));
  const { t } = usePrefs();
  const present = items.filter((_, i) => avail[i]);
  const missing = items.filter((_, i) => !avail[i]);
  return (
    <div>
      <div className="divide-y divide-line/60">
        {present.map((i) => <MetricRow key={i.id} id={i.id} label={i.label} dense={dense} />)}
      </div>
      {missing.length > 0 && (
        <p className="mt-2 text-[11px] leading-snug text-faint" title={t("common.noDataHint")}>
          {t("common.noData")}: {missing.map((m) => m.label).join(", ")}
        </p>
      )}
    </div>
  );
}

/** Duża wartość (do łuków i kafelków). */
export function useBigValue(id: string) {
  const { reading, stats } = useMetric(id);
  const { unit: tu, locale } = usePrefs();
  const v = reading?.value ?? null;
  return {
    raw: v,
    text: v === null ? "—" : fmtValue(v, reading!.unit, tu, locale),
    unit: reading ? unitLabel(reading.unit, tu) : "",
    reading,
    stats,
  };
}
