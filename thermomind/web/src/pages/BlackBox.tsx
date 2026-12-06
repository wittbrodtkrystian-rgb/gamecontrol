import { Activity, ArrowLeft, Database, Download, Flag, HardDriveDownload, ListTree, Radio, Thermometer, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { TimeChart, type ChartMarker } from "../components/ui/Chart";
import { Button, Chip, EmptyState, Input, Kpi, PageHeader, Panel, Segmented, SeverityBadge, SeverityIcon } from "../components/ui/primitives";
import { useToast } from "../components/ui/Toast";
import { api, download } from "../lib/api";
import { fmtBytes, fmtNumber, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { usePrefs } from "../lib/prefs";
import type { BlackBoxStatus, Incident, Series, TmEvent } from "../lib/types";

interface Timeline { from: number; to: number; series: Series; events: TmEvent[]; incidents: Incident[] }

const toMs = (pts: [number, number][] | undefined) => (pts ?? []).map(([x, y]) => [x * 1000, y] as [number, number]);

function StatusPanel({ s }: { s: BlackBoxStatus }) {
  const { t, locale } = usePrefs();
  return (
    <Panel title={s.recording ? t("bb.recording") : t("bb.notRecording")} icon={Radio}
      actions={s.recording ? <Chip tone="ok"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ok" />REC</Chip> : <Chip tone="crit">OFF</Chip>}>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi label={t("bb.buffer")} value={`${Math.round((100 * s.ring_fill) / Math.max(1, s.ring_capacity))}`} unit="%"
          sub={`${s.ring_fill} / ${s.ring_capacity}`} />
        <Kpi label={t("bb.lastFlush")} value={s.last_flush ? fmtTime(s.last_flush, locale) : "—"}
          sub={s.last_flush_ms !== null ? `${fmtNumber(s.last_flush_ms, 1, locale)} ms · ${s.pending_samples} ${t("bb.pending")}` : undefined} />
        <Kpi label={t("bb.loss")} value={`≤ ${s.max_data_loss_s}`} unit="s" sub={t("bb.lossHint", { s: s.flush_interval_s })} />
        <Kpi label={t("bb.db")} value={fmtBytes(s.db.size_bytes)} sub={`${s.db.raw_samples.toLocaleString(locale)} ${t("bb.samples")} · ${s.db.aggregate_rows.toLocaleString(locale)} ${t("bb.aggregates")}`} />
      </div>
      <div className="mt-4 flex flex-wrap gap-2 text-[11.5px]">
        <Chip tone={s.system_log ? "ok" : "muted"}>{t("bb.systemLog")}: {s.system_log ? t("bb.systemLogOn") : t("bb.systemLogOff")}</Chip>
        {s.write_errors > 0 && <Chip tone="crit">{t("bb.writeErrors")}: {s.write_errors}</Chip>}
      </div>
    </Panel>
  );
}

function IncidentDetail({ id, onBack }: { id: number; onBack: () => void }) {
  const { t, locale, lang } = usePrefs();
  const toast = useToast();
  const { data, error } = useApi<Incident>(`/api/blackbox/incidents/${id}`);
  const exp = async (fmt: "json" | "md" | "html") => {
    try {
      await download(`/api/blackbox/incidents/${id}/export?format=${fmt}&lang=${lang}`, `thermomind-incident-${id}.${fmt}`);
    } catch (e) {
      toast(`${t("common.error")}: ${(e as Error).message}`, "critical");
    }
  };
  if (error) return <Panel><p className="text-crit">{error}</p></Panel>;
  if (!data) return <Panel><p className="text-faint">{t("common.loading")}</p></Panel>;
  const r = data.report;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button icon={ArrowLeft} variant="ghost" onClick={onBack}>{t("bb.incidents")}</Button>
        {r && <div className="flex gap-2">
          <Button size="sm" icon={Download} onClick={() => exp("html")}>HTML</Button>
          <Button size="sm" icon={Download} onClick={() => exp("md")}>Markdown</Button>
          <Button size="sm" icon={Download} onClick={() => exp("json")}>JSON</Button>
        </div>}
      </div>
      <Panel title={`${t("bb.report")} #${data.id}: ${data.title}`} icon={Flag}>
        <p className="text-[12.5px] text-muted">{fmtTime(data.ts, locale, true)} · {fmtTime(data.window_start, locale)} – {fmtTime(data.window_end, locale)}{r ? ` · ${r.samples} ${t("bb.samples")}` : ""}</p>
        {data.note && <p className="mt-2 text-[13px] text-fg/85">„{data.note}”</p>}
        {r?.data_loss_note && (
          <p className="mt-3 flex items-start gap-2 rounded-[12px] border border-warn/30 bg-warn/8 p-3 text-[12.5px] text-warn">
            <TriangleAlert size={15} className="mt-0.5 shrink-0" aria-hidden /> <span><strong>{t("bb.dataLoss")}:</strong> {r.data_loss_note}</span>
          </p>
        )}
        {!r && <p className="mt-3 text-[12.5px] text-faint">{t("bb.noReport")}</p>}
      </Panel>
      {r && (
        <div className="grid gap-4 xl:grid-cols-2">
          <Panel title={t("bb.correlations")} icon={Activity}>
            {r.correlations.length === 0 ? <p className="text-[12.5px] text-faint">{t("bb.noCorrelations")}</p> : (
              <table className="w-full text-[12.5px]">
                <thead><tr className="text-left text-faint"><th className="py-1 font-normal">{t("gaming.metric")}</th><th className="py-1 text-right font-normal">{t("bb.before")}</th><th className="py-1 text-right font-normal">{t("bb.last")}</th><th className="py-1 text-right font-normal">z</th></tr></thead>
                <tbody className="divide-y divide-line/60">
                  {r.correlations.map((c) => (
                    <tr key={c.metric}><td className="py-1.5 text-fg">{c.label}</td><td className="num py-1.5 text-right text-muted">{fmtNumber(c.before, 1, locale)}</td><td className="num py-1.5 text-right text-fg">{fmtNumber(c.last, 1, locale)}</td><td className="num py-1.5 text-right text-muted">{fmtNumber(c.z, 1, locale)}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="mt-2 text-[11px] text-faint">{t("bb.correlationsHint")}</p>
          </Panel>
          <Panel title={t("bb.summary")} icon={Thermometer}>
            <table className="w-full text-[12.5px]">
              <thead><tr className="text-left text-faint"><th className="py-1 font-normal">{t("gaming.metric")}</th><th className="py-1 text-right font-normal">{t("common.min")}</th><th className="py-1 text-right font-normal">{t("common.avg")}</th><th className="py-1 text-right font-normal">{t("common.max")}</th><th className="py-1 text-right font-normal">{t("bb.last")}</th></tr></thead>
              <tbody className="divide-y divide-line/60">
                {Object.entries(r.summary).map(([k, v]) => (
                  <tr key={k}><td className="py-1.5 text-fg">{v.label}</td>{[v.min, v.avg, v.max, v.last].map((x, i) => <td key={i} className="num py-1.5 text-right text-muted">{fmtNumber(x, 1, locale)}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <Panel title={t("bb.events")} icon={ListTree}>
            <EventList events={r.events} />
          </Panel>
          <Panel title={t("bb.systemLog")} icon={HardDriveDownload}>
            {r.system_events.length === 0 ? <p className="text-[12.5px] text-faint">{t("bb.noSystemEvents")}</p> : (
              <ul className="divide-y divide-line/60 text-[12.5px]">
                {r.system_events.map((e, i) => <li key={i} className="py-1.5"><span className="num mr-2 text-faint">{fmtTime(e.ts, locale)}</span><span className="text-fg">{e.summary}</span> <span className="text-faint">({e.provider} {e.event_id})</span></li>)}
              </ul>
            )}
          </Panel>
          {r.doctor.diagnoses.length > 0 && (
            <Panel title={t("doctor.title")} icon={Activity} className="xl:col-span-2">
              <ul className="space-y-2">
                {r.doctor.diagnoses.map((d) => <li key={d.id} className="flex items-start gap-2 text-[12.5px]"><SeverityBadge severity={d.severity} /><span className="pt-0.5 text-fg/90">{d.title}</span></li>)}
              </ul>
            </Panel>
          )}
        </div>
      )}
    </div>
  );
}

function EventList({ events }: { events: TmEvent[] }) {
  const { t, locale } = usePrefs();
  if (!events.length) return <p className="text-[12.5px] text-faint">{t("bb.noEvents")}</p>;
  return (
    <ul className="max-h-80 divide-y divide-line/60 overflow-auto pr-1">
      {events.map((e, i) => (
        <li key={e.id ?? i} className="flex items-start gap-2.5 py-2 text-[12.5px]">
          <SeverityIcon severity={e.severity} size={15} />
          <span className="num w-[68px] shrink-0 text-faint">{fmtTime(e.ts, locale)}</span>
          <span className="min-w-0 text-fg/90">{e.title}</span>
        </li>
      ))}
    </ul>
  );
}

export function BlackBox() {
  const { t, locale } = usePrefs();
  const toast = useToast();
  const [minutes, setMinutes] = useState(60);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const { data: st } = useApi<BlackBoxStatus>("/api/blackbox/status", 5000);
  const { data: tl, reload: reloadTl } = useApi<Timeline>(`/api/blackbox/timeline?minutes=${minutes}`, 30000);
  const { data: inc, reload: reloadInc } = useApi<{ incidents: Incident[] }>("/api/blackbox/incidents", 30000);

  const markers = useMemo<ChartMarker[]>(() => [
    ...(tl?.events ?? []).filter((e) => e.severity !== "info").map((e) => ({ ts: e.ts * 1000, label: `${fmtTime(e.ts, locale)} · ${e.title}`, severity: e.severity })),
    ...(tl?.incidents ?? []).map((i) => ({ ts: i.ts * 1000, label: `${fmtTime(i.ts, locale)} · ${i.title}`, severity: "critical" as const })),
  ], [tl, locale]);
  const temps = useMemo(() => tl ? [
    { name: "CPU", data: toMs(tl.series["cpu.temp"]) }, { name: "GPU", data: toMs(tl.series["gpu.temp"]) },
  ].filter((s) => s.data.length) : [], [tl]);
  const loads = useMemo(() => tl ? [
    { name: "CPU", data: toMs(tl.series["cpu.load"]) }, { name: "GPU", data: toMs(tl.series["gpu.load"]) }, { name: "RAM", data: toMs(tl.series["mem.load"]) },
  ].filter((s) => s.data.length) : [], [tl]);

  const mark = async () => {
    setBusy(true);
    try {
      const r = await api.post<Incident>("/api/blackbox/incidents", { note: note.trim() || null });
      setNote("");
      toast(t("bb.incidentMarked"));
      reloadInc();
      reloadTl();
      if (r?.id) setOpenId(r.id);
    } catch (e) {
      toast(`${t("common.error")}: ${(e as Error).message}`, "critical");
    } finally {
      setBusy(false);
    }
  };

  if (openId !== null) return <div><PageHeader title={t("bb.title")} subtitle={t("bb.subtitle")} /><IncidentDetail id={openId} onBack={() => setOpenId(null)} /></div>;

  return (
    <div className="space-y-4">
      <PageHeader title={t("bb.title")} subtitle={t("bb.subtitle")} />
      {st && st.recovered_incidents.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[14px] border border-warn/30 bg-warn/8 px-4 py-3 text-[12.5px] text-warn" role="alert">
          <span>{t("bb.recovered", { n: st.recovered_incidents.length })}</span>
          <Button size="sm" onClick={() => setOpenId(st.recovered_incidents[0])}>{t("common.details")}</Button>
        </div>
      )}
      {st && <StatusPanel s={st} />}
      <Panel title={t("bb.mark")} icon={Flag}>
        <p className="mb-3 text-[12.5px] text-muted">{t("bb.markHint")}</p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder={t("bb.notePlaceholder")} aria-label={t("bb.notePlaceholder")}
            onKeyDown={(e) => e.key === "Enter" && !busy && mark()} className="font-[family-name:var(--font-sans)]" />
          <Button variant="primary" icon={Flag} onClick={mark} disabled={busy}>{t("bb.mark")}</Button>
        </div>
      </Panel>
      <Panel title={t("bb.timeline")} icon={Activity}
        actions={<Segmented label={t("bb.timeline")} value={minutes} onChange={setMinutes}
          options={[15, 60, 360, 1440].map((m) => ({ value: m, label: m < 60 ? t("common.minutes", { n: m }) : t("common.hours", { n: m / 60 }) }))} />}>
        {!tl ? <p className="text-faint">{t("common.loading")}</p> : temps.length === 0 && loads.length === 0 ? (
          <EmptyState icon={Database} title={t("common.noData")} body={t("bb.noHistory")} />
        ) : (
          <div className="grid gap-4 xl:grid-cols-2">
            <div><p className="label-caps mb-1">{t("w.tempChart")} (°C)</p><TimeChart series={temps} unit="°C" markers={markers} height={220} ariaLabel={t("w.tempChart")} /></div>
            <div><p className="label-caps mb-1">{t("w.loadChart")} (%)</p><TimeChart series={loads} unit="%" yMin={0} yMax={100} markers={markers} height={220} ariaLabel={t("w.loadChart")} /></div>
          </div>
        )}
        <p className="mt-2 text-[11px] text-faint">{t("bb.markersHint")}</p>
      </Panel>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title={t("bb.events")} icon={ListTree}><EventList events={[...(tl?.events ?? [])].reverse()} /></Panel>
        <Panel title={t("bb.incidents")} icon={Flag}>
          {!inc?.incidents.length ? <p className="text-[12.5px] text-faint">{t("bb.noIncidents")}</p> : (
            <ul className="max-h-80 divide-y divide-line/60 overflow-auto pr-1">
              {inc.incidents.map((i) => (
                <li key={i.id}>
                  <button type="button" onClick={() => setOpenId(i.id)} className="flex w-full items-start gap-3 rounded-[10px] px-1 py-2 text-left hover:bg-surface-strong">
                    <Flag size={15} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[13px] text-fg">{i.title}</span>
                      <span className="block text-[11.5px] text-faint">{fmtTime(i.ts, locale, true)}{i.note ? ` · ${i.note}` : ""}</span>
                    </span>
                    {i.has_report && <Chip>{t("bb.report")}</Chip>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}
