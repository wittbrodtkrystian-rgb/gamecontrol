// Wykresy ECharts (import modułowy — tylko używane elementy). Paleta kategoryczna zwalidowana
// skryptem dataviz (CVD ΔE ≥ 8 dla dark i light) — kolory w zmiennych --tm-chart-1..4.
import { BarChart, LineChart, ScatterChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, MarkPointComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { memo, useEffect, useRef } from "react";
import { usePrefs } from "../../lib/prefs";

echarts.use([LineChart, BarChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent, MarkLineComponent, MarkPointComponent, CanvasRenderer]);

export interface ChartSeries {
  name: string;
  data: [number, number][];
  unit?: string;
  type?: "line" | "bar" | "scatter";
  step?: boolean;
}

export interface ChartMarker {
  ts: number; // ms
  label: string;
  severity: "info" | "warning" | "critical";
}

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export const TimeChart = memo(function TimeChart({ series, height = 220, yMin, yMax, unit, markers, categoryX, ariaLabel }: {
  series: ChartSeries[]; height?: number; yMin?: number; yMax?: number; unit?: string; markers?: ChartMarker[]; categoryX?: string[]; ariaLabel: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const { theme, locale } = usePrefs();

  useEffect(() => {
    if (!el.current) return;
    chart.current = echarts.init(el.current, undefined, { renderer: "canvas" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      chart.current?.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const colors = [cssVar("--tm-chart-1"), cssVar("--tm-chart-2"), cssVar("--tm-chart-3"), cssVar("--tm-chart-4")];
    const text = cssVar("--tm-muted"), grid = cssVar("--tm-grid"), fg = cssVar("--tm-text"), surface = cssVar("--tm-surface-solid");
    const sevColor = { info: cssVar("--tm-accent"), warning: cssVar("--tm-warn"), critical: cssVar("--tm-crit") };
    const xs = series.flatMap((s) => (s.data.length ? [s.data[0][0], s.data[s.data.length - 1][0]] : []));
    const span = xs.length ? Math.max(...xs) - Math.min(...xs) : 0;
    const fmtTime = (v: number) => new Date(v).toLocaleString(locale, span > 86400e3 * 2
      ? { day: "2-digit", month: "2-digit" }
      : span < 900e3 ? { hour: "2-digit", minute: "2-digit", second: "2-digit" } : { hour: "2-digit", minute: "2-digit" });
    c.setOption(
      {
        color: colors,
        animation: false,
        grid: { left: 8, right: 12, top: series.length > 1 ? 30 : 12, bottom: 4, containLabel: true },
        legend: series.length > 1 ? { top: 0, left: 0, icon: "roundRect", itemWidth: 10, itemHeight: 3, textStyle: { color: text, fontSize: 11 } } : undefined,
        tooltip: {
          trigger: categoryX ? "item" : "axis",
          axisPointer: { type: "line", lineStyle: { color: cssVar("--tm-border-strong") } },
          backgroundColor: surface, borderColor: cssVar("--tm-border-strong"), textStyle: { color: fg, fontSize: 12 },
          valueFormatter: (v: unknown) => (typeof v === "number" ? `${v.toLocaleString(locale, { maximumFractionDigits: 1 })}${unit ? ` ${unit}` : ""}` : String(v)),
        },
        xAxis: categoryX
          ? { type: "category", data: categoryX, axisLabel: { color: text, fontSize: 10 }, axisLine: { lineStyle: { color: grid } }, axisTick: { show: false } }
          : { type: "time", axisLabel: { color: text, fontSize: 10, formatter: fmtTime, hideOverlap: true }, axisLine: { lineStyle: { color: grid } }, splitLine: { show: false } },
        yAxis: { type: "value", min: yMin, max: yMax, scale: yMin === undefined, axisLabel: { color: text, fontSize: 10 }, splitLine: { lineStyle: { color: grid } } },
        series: series.map((s, i) => ({
          name: s.name, type: s.type ?? "line", data: categoryX ? s.data.map((p) => p[1]) : s.data, showSymbol: s.data.length < 3, symbolSize: 8,
          step: s.step ? "end" : undefined, smooth: false, lineStyle: { width: 2 }, emphasis: { focus: "series" },
          itemStyle: s.type === "bar" ? { borderRadius: [4, 4, 0, 0] } : undefined, barMaxWidth: 28,
          markLine: i === 0 && markers?.length ? {
            symbol: "none", silent: false, label: { show: false },
            data: markers.map((m) => ({ xAxis: m.ts, name: m.label, lineStyle: { color: sevColor[m.severity], type: "dashed", width: 1 } })),
            tooltip: { formatter: (p: { name: string }) => p.name },
          } : undefined,
        })),
      },
      { notMerge: true },
    );
  }, [series, yMin, yMax, unit, markers, categoryX, theme, locale]);

  return <div ref={el} style={{ height }} role="img" aria-label={ariaLabel} className="w-full" />;
});
