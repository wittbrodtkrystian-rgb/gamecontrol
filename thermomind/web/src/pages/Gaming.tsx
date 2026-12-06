import { ArrowLeft, FlaskConical, Gamepad2, Lightbulb, Monitor, Play, Plus, Save, Trash2, Layers } from "lucide-react";
import { useEffect, useState } from "react";
import { TimeChart } from "../components/ui/Chart";
import { Button, Chip, EmptyState, Field, Input, Kpi, PageHeader, Panel, Select, Tabs, cx } from "../components/ui/primitives";
import { useToast } from "../components/ui/Toast";
import { api } from "../lib/api";
import { fmtDuration, fmtNumber, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Key } from "../lib/i18n/pl";
import { usePrefs } from "../lib/prefs";
import { useConnection } from "../lib/telemetry";
import type { AgentSettings, FrameStats, GameProfile, GameSession, GamingLive, Scenario, Suggestion } from "../lib/types";

type Tab = "live" | "sessions" | "compare" | "lab" | "profiles";

function StatsKpis({ s }: { s: FrameStats }) {
  const { t, lang, locale } = usePrefs();
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
      <Kpi label={t("gaming.avgFps")} value={fmtNumber(s.avg_fps, 0, locale)} />
      <Kpi label={t("gaming.p1")} value={fmtNumber(s.p1_low_fps, 0, locale)} unit="FPS" />
      <Kpi label={t("gaming.p01")} value={fmtNumber(s.p01_low_fps, 0, locale)} unit="FPS" />
      <Kpi label={t("gaming.stutter")} value={String(s.stutter_count)} sub={`${fmtNumber(s.stutter_pct, 2, locale)}% ${t("gaming.frames").toLowerCase()}`}
        tone={s.stutter_pct >= 1 ? "warn" : undefined} />
      <Kpi label={t("gaming.frametimeP99")} value={fmtNumber(s.p99_frametime_ms, 1, locale)} unit="ms" />
      <Kpi label={t("gaming.duration")} value={fmtDuration(s.duration_s, lang)} sub={`${s.frames.toLocaleString(locale)} ${t("gaming.frames").toLowerCase()}`} />
    </div>
  );
}

function Suggestions({ items }: { items: Suggestion[] }) {
  const { t } = usePrefs();
  if (!items.length) return null;
  return (
    <Panel title={t("gaming.suggestions")} icon={Lightbulb}>
      <ul className="space-y-3">
        {items.map((s) => (
          <li key={s.id}>
            <p className="flex flex-wrap items-center gap-2 text-[13px] font-medium text-fg">{s.title}{s.heuristic && <Chip>{t("gaming.heuristic")}</Chip>}</p>
            <p className="mt-0.5 text-[12.5px] text-muted">{s.detail}</p>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function TelemetryTable({ tel }: { tel: Record<string, { avg: number; max: number; p90: number }> }) {
  const { t, locale } = usePrefs();
  const rows = Object.entries(tel);
  if (!rows.length) return <p className="text-[12.5px] text-faint">{t("common.noData")}</p>;
  return (
    <table className="w-full text-[12.5px]">
      <thead><tr className="text-left text-faint"><th className="py-1 font-normal">{t("gaming.metric")}</th><th className="py-1 text-right font-normal">{t("common.avg")}</th><th className="py-1 text-right font-normal">P90</th><th className="py-1 text-right font-normal">{t("common.max")}</th></tr></thead>
      <tbody className="divide-y divide-line/60">
        {rows.map(([k, v]) => <tr key={k}><td className="py-1.5 text-fg">{k}</td>{[v.avg, v.p90, v.max].map((x, i) => <td key={i} className="num py-1.5 text-right text-muted">{fmtNumber(x, 1, locale)}</td>)}</tr>)}
      </tbody>
    </table>
  );
}

function Live() {
  const { t, lang, locale } = usePrefs();
  const toast = useToast();
  const { data, reload } = useApi<GamingLive>(`/api/gaming/live?lang=${lang}`, 2000);
  if (!data) return <p className="text-faint">{t("common.loading")}</p>;
  const end = async () => {
    const r = await api.post<{ saved_session_id: number | null }>("/api/gaming/sessions/end");
    toast(r.saved_session_id ? t("gaming.sessionSaved", { id: r.saved_session_id }) : t("gaming.sessionTooShort"), r.saved_session_id ? "ok" : "warning");
    reload();
  };
  const pm = data.presentmon;
  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className={cx("grid h-10 w-10 place-items-center rounded-[12px] border", data.active ? "border-accent/40 bg-accent/10 text-accent" : "border-line text-muted")}><Gamepad2 size={19} aria-hidden /></div>
            <div>
              <p className="text-[14px] font-medium text-fg">{data.active ? t("gaming.detected", { game: data.game ?? "?" }) : data.detected ? t("gaming.detected", { game: data.detected }) : t("gaming.noGame")}</p>
              <p className="text-[12px] text-muted">
                {data.started_at ? `${fmtTime(data.started_at, locale)} · ` : ""}{t("common.source")}: {data.source === "demo" ? t("gaming.demoSource") : data.source ?? "—"}
              </p>
            </div>
          </div>
          {data.active && <Button icon={Save} onClick={end}>{t("gaming.endSession")}</Button>}
        </div>
        {pm.reason !== "DEMO" && (
          <p className="mt-3 text-[12px] text-muted">
            {t("gaming.pmStatus")}: <span className={pm.running ? "text-ok" : pm.available ? "text-fg" : "text-warn"}>{pm.running ? t("gaming.pmRunning") : pm.available ? t("common.available") : t("gaming.pmMissing")}</span>
            {!pm.available && <span className="block text-faint">{t("gaming.pmHint")}</span>}
            {pm.reason && pm.available && <span className="text-faint"> · {pm.reason}</span>}
          </p>
        )}
      </Panel>
      {data.stats ? <Panel><StatsKpis s={data.stats} /></Panel> : null}
      {data.fps_history.length > 1 && (
        <Panel title={t("gaming.fpsOverTime")} icon={Gamepad2}>
          <TimeChart series={[{ name: "FPS", data: data.fps_history.map(([x, y]) => [x * 1000, y] as [number, number]) }]} unit="FPS" yMin={0} height={220} ariaLabel={t("gaming.fpsOverTime")} />
        </Panel>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        {data.active && <Panel title={t("gaming.telemetry")} icon={Monitor}><TelemetryTable tel={data.telemetry} /></Panel>}
        <Suggestions items={data.suggestions} />
      </div>
      <Panel title={t("gaming.osd")} icon={Layers} actions={<Chip>{t("common.planned")}</Chip>}>
        <p className="text-[12.5px] text-muted">{t("gaming.osdPlanned")}</p>
      </Panel>
    </div>
  );
}

function SessionDetail({ id, onBack }: { id: number; onBack: () => void }) {
  const { t, locale } = usePrefs();
  const { data } = useApi<GameSession>(`/api/gaming/sessions/${id}`);
  if (!data) return <p className="text-faint">{t("common.loading")}</p>;
  const fps = (data.series?.fps ?? []).map(([x, y]) => [(data.started_at + x) * 1000, y] as [number, number]);
  const hist = data.series?.histogram ?? [];
  return (
    <div className="space-y-4">
      <Button icon={ArrowLeft} variant="ghost" onClick={onBack}>{t("gaming.tab.sessions")}</Button>
      <Panel title={`${data.game} · ${fmtTime(data.started_at, locale, true)}`} icon={Gamepad2} actions={data.source === "demo" ? <Chip tone="warn">DEMO</Chip> : <Chip>{data.source}</Chip>}>
        {data.stats ? <StatsKpis s={data.stats} /> : <p className="text-faint">{t("common.noData")}</p>}
      </Panel>
      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title={t("gaming.fpsOverTime")}>{fps.length > 1 ? <TimeChart series={[{ name: "FPS", data: fps }]} unit="FPS" yMin={0} ariaLabel={t("gaming.fpsOverTime")} /> : <p className="text-faint">{t("common.noData")}</p>}</Panel>
        <Panel title={`${t("gaming.histogram")} (ms)`}>
          {hist.length ? <TimeChart series={[{ name: t("gaming.frames"), type: "bar", data: hist.map((h, i) => [i, h.count] as [number, number]) }]} categoryX={hist.map((h) => h.bucket)} ariaLabel={t("gaming.histogram")} /> : <p className="text-faint">{t("common.noData")}</p>}
        </Panel>
        {data.telemetry && <Panel title={t("gaming.telemetry")} icon={Monitor}><TelemetryTable tel={data.telemetry} /></Panel>}
        <Suggestions items={data.suggestions ?? []} />
      </div>
    </div>
  );
}

function Sessions() {
  const { t, locale, lang } = usePrefs();
  const { data } = useApi<{ sessions: GameSession[] }>("/api/gaming/sessions", 15000);
  const [open, setOpen] = useState<number | null>(null);
  if (open !== null) return <SessionDetail id={open} onBack={() => setOpen(null)} />;
  if (!data) return <p className="text-faint">{t("common.loading")}</p>;
  if (!data.sessions.length) return <Panel><EmptyState icon={Gamepad2} title={t("gaming.tab.sessions")} body={t("gaming.noSessions")} /></Panel>;
  return (
    <Panel pad={false}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-[12.5px]">
          <thead><tr className="border-b border-line text-left text-faint">
            <th className="px-4 py-2.5 font-normal">{t("gaming.profileName")}</th><th className="px-2 py-2.5 font-normal">{t("bb.date")}</th>
            <th className="px-2 py-2.5 text-right font-normal">{t("gaming.duration")}</th><th className="px-2 py-2.5 text-right font-normal">{t("gaming.avgFps")}</th>
            <th className="px-2 py-2.5 text-right font-normal">{t("gaming.p1")}</th><th className="px-4 py-2.5 text-right font-normal">{t("gaming.stutter")}</th>
          </tr></thead>
          <tbody className="divide-y divide-line/60">
            {data.sessions.map((s) => (
              <tr key={s.id} className="cursor-pointer hover:bg-surface-strong" onClick={() => setOpen(s.id)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setOpen(s.id)}>
                <td className="px-4 py-2.5 text-fg">{s.game} {s.source === "demo" && <Chip tone="warn" className="ml-1">DEMO</Chip>}</td>
                <td className="num px-2 py-2.5 text-muted">{fmtTime(s.started_at, locale, true)}</td>
                <td className="num px-2 py-2.5 text-right text-muted">{fmtDuration(s.stats?.duration_s, lang)}</td>
                <td className="num px-2 py-2.5 text-right text-fg">{fmtNumber(s.stats?.avg_fps, 0, locale)}</td>
                <td className="num px-2 py-2.5 text-right text-muted">{fmtNumber(s.stats?.p1_low_fps, 0, locale)}</td>
                <td className="num px-4 py-2.5 text-right text-muted">{s.stats?.stutter_count ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

const CMP: { k: string; key?: Key; label?: string; higherBetter: boolean }[] = [
  { k: "avg_fps", key: "gaming.avgFps", higherBetter: true }, { k: "p1_low_fps", key: "gaming.p1", higherBetter: true },
  { k: "p01_low_fps", key: "gaming.p01", higherBetter: true }, { k: "stutter_pct", key: "gaming.stutter", higherBetter: false },
  { k: "p99_frametime_ms", key: "gaming.frametimeP99", higherBetter: false }, { k: "cpu.temp", label: "CPU °C", higherBetter: false },
  { k: "gpu.temp", label: "GPU °C", higherBetter: false }, { k: "cpu.load", label: "CPU %", higherBetter: false }, { k: "gpu.load", label: "GPU %", higherBetter: true },
];

interface Cmp { a: { id: number; game: string; started_at: number }; b: { id: number; game: string; started_at: number }; diff: Record<string, { a: number | null; b: number | null; delta: number | null; pct: number | null }> }

function Compare() {
  const { t, locale } = usePrefs();
  const { data } = useApi<{ sessions: GameSession[] }>("/api/gaming/sessions");
  const [a, setA] = useState<number | null>(null);
  const [b, setB] = useState<number | null>(null);
  const { data: cmp } = useApi<Cmp>(a && b && a !== b ? `/api/gaming/compare?a=${a}&b=${b}` : null);
  const sessions = data?.sessions ?? [];
  if (sessions.length < 2) return <Panel><EmptyState icon={Gamepad2} title={t("gaming.tab.compare")} body={`${t("gaming.compareHint")} ${t("gaming.noSessions")}`} /></Panel>;
  const opt = (s: GameSession) => <option key={s.id} value={s.id}>{s.game} · {fmtTime(s.started_at, locale, true)}{s.source === "demo" ? " · DEMO" : ""}</option>;
  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("gaming.compareA")}><Select value={a ?? ""} onChange={(e) => setA(Number(e.target.value) || null)}><option value="">{t("gaming.selectSession")}</option>{sessions.map(opt)}</Select></Field>
          <Field label={t("gaming.compareB")}><Select value={b ?? ""} onChange={(e) => setB(Number(e.target.value) || null)}><option value="">{t("gaming.selectSession")}</option>{sessions.map(opt)}</Select></Field>
        </div>
      </Panel>
      {cmp ? (
        <Panel pad={false}>
          <table className="w-full text-[12.5px]">
            <thead><tr className="border-b border-line text-left text-faint"><th className="px-4 py-2.5 font-normal">{t("gaming.metric")}</th><th className="px-2 py-2.5 text-right font-normal">A</th><th className="px-2 py-2.5 text-right font-normal">B</th><th className="px-4 py-2.5 text-right font-normal">{t("gaming.change")}</th></tr></thead>
            <tbody className="divide-y divide-line/60">
              {CMP.map((c) => {
                const d = cmp.diff[c.k];
                if (!d) return null;
                const better = d.delta === null || d.delta === 0 ? null : (d.delta > 0) === c.higherBetter;
                return (
                  <tr key={c.k}>
                    <td className="px-4 py-2.5 text-fg">{c.key ? t(c.key) : c.label}</td>
                    <td className="num px-2 py-2.5 text-right text-muted">{fmtNumber(d.a, 1, locale)}</td>
                    <td className="num px-2 py-2.5 text-right text-muted">{fmtNumber(d.b, 1, locale)}</td>
                    <td className={cx("num px-4 py-2.5 text-right", better === null ? "text-muted" : better ? "text-ok" : "text-warn")}>
                      {d.delta === null ? "—" : `${d.delta > 0 ? "+" : ""}${fmtNumber(d.delta, 1, locale)}${d.pct !== null ? ` (${d.pct > 0 ? "+" : ""}${fmtNumber(d.pct, 1, locale)}%)` : ""}`}
                      {better !== null && <span className="ml-1.5 text-[11px]">{better ? t("gaming.better") : t("gaming.worse")}</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Panel>
      ) : <p className="text-[12.5px] text-faint">{t("gaming.compareHint")}</p>}
    </div>
  );
}

function Lab() {
  const { t, lang } = usePrefs();
  const toast = useToast();
  const { data, reload } = useApi<{ demo: boolean; active: string | null; scenarios: Scenario[] }>(`/api/gaming/scenarios?lang=${lang}`);
  if (!data) return <p className="text-faint">{t("common.loading")}</p>;
  if (!data.demo) return <Panel><EmptyState icon={FlaskConical} title={t("gaming.tab.lab")} body={t("gaming.labDemoOnly")} /></Panel>;
  const run = async (s: Scenario) => {
    try {
      await api.post(`/api/gaming/scenarios/${s.id}`);
      toast(t("gaming.labRunning", { s: s.title }));
      reload();
    } catch (e) {
      toast(`${t("common.error")}: ${(e as Error).message}`, "critical");
    }
  };
  return (
    <div className="space-y-4">
      <p className="rounded-[14px] border border-warn/30 bg-warn/8 px-4 py-2.5 text-[12.5px] text-warn">{t("gaming.labIntro")}</p>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {data.scenarios.map((s) => {
          const active = data.active === s.id;
          return (
            <Panel key={s.id} className={cx(active && "ring-1 ring-accent/40")} title={s.title} icon={FlaskConical}
              actions={active ? <Chip tone="accent">{t("gaming.labActive")}</Chip> : <Button size="sm" icon={Play} onClick={() => run(s)}>{t("gaming.labRun")}</Button>}>
              <p className="text-[12.5px] text-muted">{s.description}</p>
              {s.expected.length > 0 && (
                <div className="mt-3">
                  <p className="label-caps mb-1">{t("gaming.labExpected")}</p>
                  <div className="flex flex-wrap gap-1">{s.expected.map((e) => <Chip key={e}>{e}</Chip>)}</div>
                </div>
              )}
            </Panel>
          );
        })}
      </div>
    </div>
  );
}

function Profiles() {
  const { t } = usePrefs();
  const toast = useToast();
  const { data, setData } = useApi<AgentSettings>("/api/settings");
  const [draft, setDraft] = useState<GameProfile>({ exe: "", name: "", target_fps: null, notes: "" });
  const [err, setErr] = useState<string | null>(null);
  if (!data) return <p className="text-faint">{t("common.loading")}</p>;
  const save = async (profiles: GameProfile[]) => {
    try {
      setData(await api.put<AgentSettings>("/api/settings", { profiles }));
      setErr(null);
      toast(t("common.saved"));
      return true;
    } catch (e) {
      setErr((e as Error).message);
      return false;
    }
  };
  const add = async () => {
    if (!draft.exe.trim() || !draft.name.trim()) return setErr(t("set.invalid"));
    if (await save([...data.profiles.filter((p) => p.exe.toLowerCase() !== draft.exe.trim().toLowerCase()), { ...draft, exe: draft.exe.trim(), name: draft.name.trim() }]))
      setDraft({ exe: "", name: "", target_fps: null, notes: "" });
  };
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
      <Panel title={t("gaming.tab.profiles")} icon={Gamepad2}>
        <p className="mb-3 text-[12.5px] text-muted">{t("gaming.profilesHint")}</p>
        {data.profiles.length === 0 ? <p className="text-[12.5px] text-faint">{t("gaming.noProfiles")}</p> : (
          <ul className="divide-y divide-line/60">
            {data.profiles.map((p) => (
              <li key={p.exe} className="flex items-center gap-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] text-fg">{p.name}</p>
                  <p className="text-[11.5px] text-faint">{p.exe}{p.target_fps ? ` · ${t("gaming.profileTarget")}: ${p.target_fps}` : ""}</p>
                </div>
                <Button size="sm" variant="danger" icon={Trash2} onClick={() => save(data.profiles.filter((x) => x.exe !== p.exe))}>{t("common.delete")}</Button>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel title={t("common.add")} icon={Plus}>
        <Field label={t("gaming.profileExe")}><Input value={draft.exe} maxLength={120} onChange={(e) => setDraft({ ...draft, exe: e.target.value })} placeholder="game.exe" /></Field>
        <Field label={t("gaming.profileName")}><Input value={draft.name} maxLength={120} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
        <Field label={t("gaming.profileTarget")}><Input type="number" min={10} max={1000} value={draft.target_fps ?? ""} onChange={(e) => setDraft({ ...draft, target_fps: e.target.value ? Number(e.target.value) : null })} /></Field>
        {err && <p className="mt-1 text-[12px] text-crit" role="alert">{err}</p>}
        <Button className="mt-3 w-full" variant="primary" icon={Plus} onClick={add}>{t("common.add")}</Button>
      </Panel>
    </div>
  );
}

export function Gaming() {
  const { t } = usePrefs();
  const { mode } = useConnection();
  const [tab, setTab] = useState<Tab>(() => (new URLSearchParams(location.search).get("tab") as Tab) || "live");
  useEffect(() => {
    const u = new URL(location.href);
    u.searchParams.set("tab", tab);
    history.replaceState(null, "", u.pathname + u.search);
  }, [tab]);
  const tabs: { id: Tab; label: string }[] = [
    { id: "live", label: t("gaming.tab.live") }, { id: "sessions", label: t("gaming.tab.sessions") }, { id: "compare", label: t("gaming.tab.compare") },
    { id: "lab", label: `${t("gaming.tab.lab")}${mode === "demo" ? "" : " · DEMO"}` }, { id: "profiles", label: t("gaming.tab.profiles") },
  ];
  return (
    <div>
      <PageHeader title={t("gaming.title")} subtitle={t("gaming.subtitle")} />
      <Tabs value={tab} tabs={tabs} onChange={setTab} />
      {tab === "live" && <Live />}
      {tab === "sessions" && <Sessions />}
      {tab === "compare" && <Compare />}
      {tab === "lab" && <Lab />}
      {tab === "profiles" && <Profiles />}
    </div>
  );
}
