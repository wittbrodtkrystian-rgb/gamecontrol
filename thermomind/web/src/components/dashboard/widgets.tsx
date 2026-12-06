import { ArrowRight, Box as BoxIcon, Cpu, Fan, Gamepad2, HardDrive, MemoryStick, Monitor, Activity, CircuitBoard, Stethoscope, Thermometer, Zap, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { useAgent } from "../../lib/agent";
import { fmtDuration, fmtNumber, unitLabel } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { Key } from "../../lib/i18n/pl";
import { usePrefs } from "../../lib/prefs";
import { useIds, useLiveSeries, useMetric } from "../../lib/telemetry";
import type { DoctorReport } from "../../lib/types";
import { TimeChart } from "../ui/Chart";
import { Button, Chip, Meter, SeverityBadge, SeverityIcon } from "../ui/primitives";
import { ArcGauge, Sparkline } from "../ui/viz";
import { MetricList, MetricRow, useBigValue } from "./Metric";

export interface WidgetMeta { id: string; titleKey: Key; icon: LucideIcon; defaultSize: "s" | "m" | "l" | "xl"; minSize?: "s" | "m" | "l" | "xl"; render: (p: { go: (p: string) => void }) => ReactNode }

function BigTemp({ id, warn, crit, label }: { id: string; warn: number; crit: number; label: string }) {
  const b = useBigValue(id);
  const { t } = usePrefs();
  const lvl = b.raw === null ? null : b.raw >= crit ? "critical" : b.raw >= warn ? "warning" : null;
  return (
    <ArcGauge value={b.raw} max={110} warn={warn} crit={crit} label={`${label}: ${b.text} ${b.unit}`}>
      <div className="text-center">
        <div className="num font-[family-name:var(--font-display)] text-[24px] font-semibold leading-none text-fg">{b.text}<span className="text-[12px] font-normal text-muted">{b.raw !== null ? b.unit : ""}</span></div>
        <div className="mt-1 flex items-center justify-center gap-1 text-[10.5px] text-muted">
          {lvl && <SeverityIcon severity={lvl} size={11} />}
          {b.raw === null ? t("common.noData") : label}
        </div>
      </div>
    </ArcGauge>
  );
}

function Spark({ id, label }: { id: string; label: string }) {
  const [pts] = useLiveSeries([id], 2000);
  return pts.length > 1 ? <Sparkline points={pts.slice(-120)} label={label} /> : null;
}

function HardwareName({ name }: { name: string | null | undefined }) {
  return name ? <p className="mb-2 truncate text-[11.5px] text-faint" title={name}>{name}</p> : null;
}

function CpuWidget() {
  const { t } = usePrefs();
  const temp = useMetric("cpu.temp");
  const load = useMetric("cpu.load");
  return (
    <div>
      <HardwareName name={temp.reading?.hardware ?? load.reading?.hardware} />
      <div className="flex items-center gap-4">
        <BigTemp id="cpu.temp" warn={85} crit={95} label={t("m.temp")} />
        <div className="min-w-0 flex-1">
          <MetricList dense items={[
            { id: "cpu.load", label: t("m.load") }, { id: "cpu.load_max_core", label: t("m.loadMax") },
            { id: "cpu.clock", label: t("m.clock") }, { id: "cpu.power", label: t("m.power") }, { id: "cpu.voltage", label: t("m.voltage") },
          ]} />
        </div>
      </div>
      <div className="mt-3"><Spark id="cpu.temp" label={t("m.temp")} /></div>
    </div>
  );
}

function Throttle({ prefix }: { prefix: string }) {
  const th = useMetric(`${prefix}.throttle_thermal`).reading?.value;
  const pw = useMetric(`${prefix}.throttle_power`).reading?.value;
  const { t } = usePrefs();
  if (!th && !pw) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
      {t("m.throttle")}:
      {th ? <Chip tone="warn">{t("m.throttleThermal")}</Chip> : null}
      {pw ? <Chip tone="muted">{t("m.throttlePower")}</Chip> : null}
    </div>
  );
}

function GpuWidget() {
  const { t } = usePrefs();
  const gpuIds = useIds("gpu", ".load").map((i) => i.split(".")[0]);
  const prefixes = gpuIds.length ? gpuIds : ["gpu"];
  return (
    <div className="space-y-4">
      {prefixes.map((p) => <OneGpu key={p} p={p} t={t} />)}
    </div>
  );
}

function OneGpu({ p, t }: { p: string; t: ReturnType<typeof usePrefs>["t"] }) {
  const load = useMetric(`${p}.load`);
  return (
    <div>
      <HardwareName name={load.reading?.hardware} />
      <div className="flex items-center gap-4">
        <BigTemp id={`${p}.temp`} warn={83} crit={90} label={t("m.temp")} />
        <div className="min-w-0 flex-1">
          <MetricList dense items={[
            { id: `${p}.load`, label: t("m.load") }, { id: `${p}.hotspot`, label: t("m.hotspot") }, { id: `${p}.vram_temp`, label: t("m.vramTemp") },
            { id: `${p}.clock`, label: t("m.clock") }, { id: `${p}.mem_clock`, label: t("m.memClock") }, { id: `${p}.power`, label: t("m.power") },
            { id: `${p}.voltage`, label: t("m.voltage") }, { id: `${p}.fan`, label: t("m.fan") }, { id: `${p}.fan_rpm`, label: t("m.fanRpm") },
          ]} />
        </div>
      </div>
      <Throttle prefix={p} />
    </div>
  );
}

function UsageBar({ usedId, totalId, label }: { usedId: string; totalId: string; label: string }) {
  const used = useMetric(usedId).reading?.value ?? null;
  const total = useMetric(totalId).reading?.value ?? null;
  const { locale, t } = usePrefs();
  if (used === null || total === null || !total) {
    return (
      <div className="py-1.5">
        <div className="text-[12.5px] text-muted">{label}</div>
        <div className="text-[12px] text-faint" title={t("common.noDataHint")}>{t("common.noData")}</div>
      </div>
    );
  }
  const pct = (100 * used) / total;
  return (
    <div className="py-1.5">
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <span className="text-[12.5px] text-muted">{label}</span>
        <span className="num text-[13px] text-fg">{fmtNumber(used, 1, locale)} / {fmtNumber(total, 1, locale)} <span className="text-[11px] text-muted">GB</span> · {fmtNumber(pct, 0, locale)}%</span>
      </div>
      <Meter value={pct} tone={pct >= 95 ? "crit" : pct >= 85 ? "warn" : "accent"} label={label} />
    </div>
  );
}

function MemoryWidget() {
  const { t } = usePrefs();
  return (
    <div>
      <UsageBar usedId="mem.used" totalId="mem.total" label={t("m.ram")} />
      <UsageBar usedId="gpu.vram_used" totalId="gpu.vram_total" label={t("m.vram")} />
      <div className="mt-2"><MetricRow id="mem.load" label={t("m.memLoad")} /></div>
      <div className="mt-1"><Spark id="mem.load" label={t("m.memLoad")} /></div>
    </div>
  );
}

function ChartWidget({ ids, unit, yMin, yMax }: { ids: { id: string; label: string }[]; unit: string; yMin?: number; yMax?: number }) {
  const data = useLiveSeries(ids.map((i) => i.id), 2000);
  const { unit: tu, t } = usePrefs();
  const conv = unit === "°C" && tu === "F";
  const series = ids.map((s, i) => ({ name: s.label, data: conv ? data[i].map(([x, y]) => [x, y * 1.8 + 32] as [number, number]) : data[i] }))
    .filter((s) => s.data.length > 0);
  if (!series.length) return <p className="py-10 text-center text-[12.5px] text-faint">{t("common.noData")}</p>;
  return <TimeChart series={series} unit={unitLabel(unit, tu)} height={210} yMin={yMin} yMax={yMax} ariaLabel={series.map((s) => s.name).join(", ")} />;
}

function FpsWidget() {
  const { t } = usePrefs();
  const fps = useBigValue("game.fps");
  if (fps.raw === null) {
    return (
      <div className="flex flex-col items-start gap-1 py-2">
        <p className="text-[13.5px] text-fg">{t("fps.noGame")}</p>
        <p className="text-[12px] text-muted">{t("fps.noGameHint")}</p>
      </div>
    );
  }
  return (
    <div>
      <p className="mb-2 truncate text-[12px] text-muted">{fps.reading?.hardware}</p>
      <div className="flex items-end gap-5">
        <div>
          <div className="num font-[family-name:var(--font-display)] text-[40px] font-semibold leading-none text-fg">{fmtNumber(fps.raw, 0)}</div>
          <div className="label-caps mt-1">FPS</div>
        </div>
        <div className="min-w-0 flex-1">
          <MetricList dense items={[{ id: "game.frametime", label: t("m.frametime") }, { id: "game.frametime_max", label: `${t("m.frametime")} ${t("common.max")}` }]} />
        </div>
      </div>
      <div className="mt-3"><Spark id="game.fps" label="FPS" /></div>
    </div>
  );
}

function DynamicList({ prefix, suffixes, empty }: { prefix: string; suffixes: string[]; empty: string }) {
  const ids = useIds(prefix).filter((i) => suffixes.some((s) => i.endsWith(s)));
  const { t } = usePrefs();
  if (!ids.length) return <div className="py-1"><p className="text-[12.5px] text-muted">{t("common.noData")}</p><p className="mt-0.5 text-[11.5px] text-faint">{empty}</p></div>;
  return <div className="divide-y divide-line/60">{ids.map((id) => <MetricRow key={id} id={id} />)}</div>;
}

function FansWidget() {
  const { t } = usePrefs();
  const ids = useIds("fan.");
  const gpuFan = useMetric("gpu.fan_rpm").reading;
  if (!ids.length && !gpuFan) return <div><p className="text-[12.5px] text-muted">{t("common.noData")}</p><p className="mt-0.5 text-[11.5px] text-faint">{t("dash.noSensorsHint")}</p></div>;
  return (
    <div className="divide-y divide-line/60">
      {ids.map((id) => <MetricRow key={id} id={id} />)}
      {gpuFan && <MetricRow id="gpu.fan_rpm" label={`GPU · ${t("m.fanRpm")}`} />}
    </div>
  );
}

function PowerWidget() {
  const { t, locale } = usePrefs();
  const cpu = useMetric("cpu.power").reading?.value ?? null;
  const gpu = useMetric("gpu.power").reading?.value ?? null;
  const sum = cpu !== null && gpu !== null ? cpu + gpu : null;
  return (
    <div>
      {sum !== null && (
        <div className="mb-2">
          <div className="num font-[family-name:var(--font-display)] text-[30px] font-semibold leading-none text-fg">{fmtNumber(sum, 0, locale)}<span className="ml-1 text-[13px] font-normal text-muted">W</span></div>
          <p className="mt-1 text-[11px] text-faint">{t("m.sumPower")} — {t("m.sumNote")}</p>
        </div>
      )}
      <MetricList items={[
        { id: "cpu.power", label: t("m.cpuPower") }, { id: "gpu.power", label: t("m.gpuPower") }, { id: "gpu.power_limit", label: t("m.powerLimit") },
        { id: "battery.level", label: t("m.battery") },
      ]} />
    </div>
  );
}

function SystemWidget() {
  const { t, lang } = usePrefs();
  const { status } = useAgent();
  const up = useMetric("system.uptime").reading?.value ?? null;
  const inv = status?.inventory;
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-[12.5px]">
        <span className="text-muted">{t("m.uptime")}</span><span className="num truncate text-right text-fg">{up === null ? t("common.noData") : fmtDuration(up, lang)}</span>
        <span className="text-muted">{t("m.os")}</span><span className="truncate text-right text-fg" title={inv?.os ?? ""}>{inv?.os ?? "—"}</span>
        <span className="text-muted">CPU</span><span className="truncate text-right text-fg" title={inv?.cpu_name ?? ""}>{inv?.cpu_name ?? "—"}</span>
        <span className="text-muted">GPU</span><span className="truncate text-right text-fg">{inv?.gpu_names?.join(", ") || "—"}</span>
      </div>
      <div className="border-t border-line/60 pt-2">
        <MetricList dense items={[{ id: "agent.cpu", label: t("m.agentCpu") }, { id: "agent.rss", label: t("m.agentRam") }]} />
        <p className="mt-1 text-[10.5px] text-faint">{t("m.measuredNote")}</p>
      </div>
    </div>
  );
}

function StatusWidget({ go }: { go: (p: string) => void }) {
  const { t, lang } = usePrefs();
  const { data } = useApi<DoctorReport>(`/api/doctor?window_s=300&lang=${lang}`, 15000);
  if (!data) return <p className="text-[12.5px] text-faint">{t("common.loading")}</p>;
  const n = data.diagnoses.length;
  const insufficient = data.status === "insufficient_data";
  const head = n > 0 ? t("status.found", { n }) : insufficient ? t("status.insufficient") : t("status.ok");
  const worst = data.diagnoses.some((d) => d.severity === "critical") ? "critical" : data.diagnoses.some((d) => d.severity === "warning") ? "warning" : n ? "info" : "ok";
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5">
        {(n > 0 || !insufficient) && <SeverityIcon severity={worst} size={22} />}
        <p className="font-[family-name:var(--font-display)] text-[17px] font-semibold tracking-tight text-fg">{head}</p>
      </div>
      <ul className="mt-3 space-y-2">
        {data.diagnoses.slice(0, 3).map((d) => (
          <li key={d.id} className="flex items-start gap-2 text-[12.5px]">
            <SeverityBadge severity={d.severity} />
            <span className="min-w-0 pt-0.5 text-fg/90">{d.title}</span>
          </li>
        ))}
      </ul>
      {insufficient && n > 0 && <p className="mt-3 text-[11px] text-faint">{t("status.insufficient")}</p>}
      {data.missing_metrics.length > 0 && <p className="mt-1 text-[11px] text-faint">{t("doctor.missing")}: {data.missing_metrics.length}</p>}
      <div className="mt-auto pt-3">
        <Button size="sm" variant="ghost" icon={ArrowRight} onClick={() => go("/doctor")}>{t("status.open")}</Button>
      </div>
    </div>
  );
}

export const WIDGETS: WidgetMeta[] = [
  { id: "status", titleKey: "w.status", icon: Stethoscope, defaultSize: "m", render: ({ go }) => <StatusWidget go={go} /> },
  { id: "cpu", titleKey: "w.cpu", icon: Cpu, defaultSize: "m", render: () => <CpuWidget /> },
  { id: "gpu", titleKey: "w.gpu", icon: Monitor, defaultSize: "m", render: () => <GpuWidget /> },
  {
    id: "tempChart", titleKey: "w.tempChart", icon: Thermometer, defaultSize: "l", minSize: "m",
    render: () => <TempChart />,
  },
  { id: "loadChart", titleKey: "w.loadChart", icon: Activity, defaultSize: "l", minSize: "m", render: () => <LoadChart /> },
  { id: "memory", titleKey: "w.memory", icon: MemoryStick, defaultSize: "m", render: () => <MemoryWidget /> },
  { id: "fps", titleKey: "w.fps", icon: Gamepad2, defaultSize: "m", render: () => <FpsWidget /> },
  { id: "power", titleKey: "w.power", icon: Zap, defaultSize: "m", render: () => <PowerWidget /> },
  { id: "storage", titleKey: "w.storage", icon: HardDrive, defaultSize: "m", render: () => <StorageWidget /> },
  { id: "board", titleKey: "w.board", icon: CircuitBoard, defaultSize: "m", render: () => <BoardWidget /> },
  { id: "fans", titleKey: "w.fans", icon: Fan, defaultSize: "m", render: () => <FansWidget /> },
  { id: "system", titleKey: "w.system", icon: BoxIcon, defaultSize: "m", render: () => <SystemWidget /> },
];

function TempChart() {
  const { t } = usePrefs();
  return <ChartWidget unit="°C" ids={[{ id: "cpu.temp", label: "CPU" }, { id: "gpu.temp", label: "GPU" }, { id: "gpu.hotspot", label: `GPU ${t("m.hotspot")}` }]} />;
}
function LoadChart() {
  const { t } = usePrefs();
  return <ChartWidget unit="%" yMin={0} yMax={100} ids={[{ id: "cpu.load", label: "CPU" }, { id: "gpu.load", label: "GPU" }, { id: "mem.load", label: t("m.ram") }]} />;
}
function StorageWidget() {
  const { t } = usePrefs();
  return <DynamicList prefix="storage." suffixes={[".temp", ".life"]} empty={t("dash.noSensorsHint")} />;
}
function BoardWidget() {
  const { t } = usePrefs();
  return <DynamicList prefix="mb." suffixes={[".temp", ".voltage"]} empty={t("dash.noSensorsHint")} />;
}

