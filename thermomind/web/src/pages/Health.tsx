import { Download, FileText, HardDrive, HeartPulse, TrendingUp } from "lucide-react";
import { TimeChart } from "../components/ui/Chart";
import { Button, Chip, Meter, PageHeader, Panel, SeverityIcon, cx } from "../components/ui/primitives";
import { useToast } from "../components/ui/Toast";
import { ScoreRing } from "../components/ui/viz";
import { download } from "../lib/api";
import { fmtNumber, fmtValue } from "../lib/format";
import { useApi } from "../lib/hooks";
import { usePrefs } from "../lib/prefs";
import type { HealthReport, SmartDevice } from "../lib/types";

function SmartTable({ devices }: { devices: SmartDevice[] }) {
  const { t, locale, unit } = usePrefs();
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-[12.5px]">
        <thead><tr className="border-b border-line text-left text-faint">
          <th className="py-2 pr-2 font-normal">{t("smart.model")}</th><th className="px-2 py-2 font-normal">{t("smart.type")}</th><th className="px-2 py-2 font-normal">{t("smart.status")}</th>
          <th className="px-2 py-2 text-right font-normal">{t("smart.temp")}</th><th className="px-2 py-2 text-right font-normal">{t("smart.hours")}</th>
          <th className="px-2 py-2 text-right font-normal">{t("smart.wear")}</th><th className="py-2 pl-2 font-normal">{t("smart.issues")}</th>
        </tr></thead>
        <tbody className="divide-y divide-line/60">
          {devices.map((d) => {
            const issues: string[] = [];
            if (d.reallocated) issues.push(`${t("smart.reallocated")}: ${d.reallocated}`);
            if (d.pending) issues.push(`${t("smart.pending")}: ${d.pending}`);
            if (d.uncorrectable) issues.push(`${t("smart.uncorrectable")}: ${d.uncorrectable}`);
            if (d.media_errors) issues.push(`${t("smart.mediaErrors")}: ${d.media_errors}`);
            if (d.critical_warning) issues.push(`critical_warning: ${d.critical_warning}`);
            if (d.crc_errors) issues.push(`CRC: ${d.crc_errors}`);
            return (
              <tr key={d.key}>
                <td className="py-2 pr-2 text-fg">{d.model}</td>
                <td className="px-2 py-2 uppercase text-muted">{d.type}</td>
                <td className="px-2 py-2">
                  {d.passed === null ? <span className="text-faint">—</span> : (
                    <span className={cx("inline-flex items-center gap-1", d.passed ? "text-ok" : "text-crit")}><SeverityIcon severity={d.passed ? "ok" : "critical"} size={13} />{d.passed ? t("smart.passed") : t("smart.failed")}</span>
                  )}
                </td>
                <td className="num px-2 py-2 text-right text-muted">{d.temperature === null ? "—" : `${fmtValue(d.temperature, "°C", unit, locale)}°`}</td>
                <td className="num px-2 py-2 text-right text-muted">{d.power_on_hours?.toLocaleString(locale) ?? "—"}</td>
                <td className="num px-2 py-2 text-right text-muted">{d.percentage_used === null ? "—" : `${d.percentage_used}%`}</td>
                <td className={cx("py-2 pl-2", issues.length ? "text-warn" : "text-faint")}>{issues.length ? issues.join(" · ") : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function Health() {
  const { t, lang, locale } = usePrefs();
  const toast = useToast();
  const { data } = useApi<HealthReport>(`/api/health-report?lang=${lang}`, 60000);
  const { data: smart } = useApi<{ devices: SmartDevice[]; available: boolean; adapter: { detail: string } | null }>("/api/smart", 60000);
  const dl = async (days: number) => {
    try {
      await download(`/api/reports/periodic?days=${days}&format=md&lang=${lang}`, `thermomind-report-${days}d.md`);
    } catch (e) {
      toast(`${t("common.error")}: ${(e as Error).message}`, "critical");
    }
  };
  return (
    <div className="space-y-4">
      <PageHeader title={t("health.title")} subtitle={t("health.subtitle")} />
      {!data ? <p className="text-faint">{t("common.loading")}</p> : (
        <div className="grid gap-4 xl:grid-cols-[360px_minmax(0,1fr)]">
          <Panel title={t("health.score")} icon={HeartPulse}>
            <div className="flex flex-col items-center py-2">
              <div className="relative">
                <ScoreRing score={data.score} />
                <div className="absolute inset-0 grid place-items-center text-center">
                  <div>
                    <div className="num font-[family-name:var(--font-display)] text-[38px] font-semibold leading-none text-fg">{data.score ?? "—"}</div>
                    <div className="mt-1 text-[11px] text-muted">/ 100</div>
                  </div>
                </div>
              </div>
              {data.score === null && <p className="mt-2 text-center text-[12.5px] text-muted">{t("health.noScore")}</p>}
              <div className="mt-4 grid w-full grid-cols-2 gap-3 text-[12px]">
                <div><p className="label-caps">{t("health.coverage")}</p><p className="num mt-0.5 text-fg">{Math.round(data.coverage * 100)}%</p></div>
                <div><p className="label-caps">{t("health.confidence")}</p><p className="mt-0.5 text-fg">{t(`health.conf.${data.confidence}`)}</p></div>
              </div>
              <p className="mt-4 text-[11px] leading-relaxed text-faint">{t("health.methodology", { v: data.methodology_version })} {t("health.history", { n: data.history_days })}</p>
              {data.notes.map((n, i) => <p key={i} className="mt-2 text-[11.5px] text-muted">{n}</p>)}
            </div>
          </Panel>
          <Panel title={t("health.categories")} icon={HeartPulse}>
            <ul className="space-y-4">
              {data.categories.map((c) => (
                <li key={c.id}>
                  <div className="mb-1.5 flex items-baseline justify-between gap-3">
                    <span className="text-[13px] text-fg">{c.label} <span className="text-[11px] text-faint">· {t("health.weight", { w: c.weight })}</span></span>
                    <span className="num text-[13px] text-fg">{c.score === null ? <span className="text-faint">{t("common.noData")}</span> : c.score}</span>
                  </div>
                  <Meter value={c.score} tone={c.score === null ? "accent" : c.score >= 80 ? "ok" : c.score >= 60 ? "warn" : "crit"} label={c.label} />
                  <p className="mt-1 text-[11.5px] text-muted">{c.detail}</p>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      )}
      <Panel title={t("health.smart")} icon={HardDrive} actions={smart?.devices.some((d) => d.key.startsWith("demo")) ? <Chip tone="warn">DEMO</Chip> : undefined}>
        {!smart ? <p className="text-faint">{t("common.loading")}</p> : smart.devices.length ? <SmartTable devices={smart.devices} /> : (
          <div><p className="text-[12.5px] text-muted">{t("health.noSmart")}</p>{smart.adapter?.detail && <p className="mt-1 text-[11.5px] text-faint">{smart.adapter.detail}</p>}</div>
        )}
      </Panel>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <Panel title={t("health.trends")} icon={TrendingUp}>
          {!data?.trends.length ? <p className="text-[12.5px] text-faint">{t("health.noTrends")}</p> : (
            <div className="space-y-4">
              {data.trends.map((tr) => (
                <div key={`${tr.metric}-${tr.bucket}`}>
                  <p className="mb-1 text-[12.5px] text-fg">{tr.metric} · {tr.bucket} <span className="text-muted">— {tr.slope_per_week > 0 ? "+" : ""}{fmtNumber(tr.slope_per_week, 2, locale)} °C / {t("health.week")} · R² {fmtNumber(tr.r2, 2, locale)} · {tr.days} {t("health.daysShort")}</span></p>
                  <TimeChart series={[{ name: tr.metric, data: tr.points.map(([x, y]) => [x * 1000, y] as [number, number]) }]} unit="°C" height={150} ariaLabel={tr.metric} />
                </div>
              ))}
            </div>
          )}
        </Panel>
        <Panel title={t("health.report")} icon={FileText}>
          <p className="mb-3 text-[12.5px] text-muted">{t("health.reportHint")}</p>
          <div className="flex flex-col gap-2">
            {[7, 30, 90].map((d) => <Button key={d} icon={Download} onClick={() => dl(d)}>{t("health.days", { n: d })} (Markdown)</Button>)}
          </div>
        </Panel>
      </div>
    </div>
  );
}
