import { Activity, BadgeCheck, Cpu, Database, Gauge, Info, KeyRound, Palette, Plug, Save, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Button, Chip, Field, Input, PageHeader, Panel, Segmented, Select, Toggle, cx } from "../components/ui/primitives";
import { useToast } from "../components/ui/Toast";
import { useAgent } from "../lib/agent";
import { api } from "../lib/api";
import { fmtNumber } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Key } from "../lib/i18n/pl";
import { usePrefs, type Lang, type Theme } from "../lib/prefs";
import type { AgentSettings } from "../lib/types";

type Patch = Partial<Omit<AgentSettings, "llm">> & { llm?: Partial<AgentSettings["llm"]> };

function useSave(setData: (s: AgentSettings) => void) {
  const { t } = usePrefs();
  const toast = useToast();
  const [err, setErr] = useState<string | null>(null);
  const save = async (patch: Patch, quiet = false) => {
    try {
      setData(await api.put<AgentSettings>("/api/settings", patch));
      setErr(null);
      if (!quiet) toast(t("common.saved"));
      return true;
    } catch (e) {
      setErr(`${t("set.invalid")}: ${(e as Error).message}`);
      return false;
    }
  };
  return { save, err };
}

function NumField({ label, value, onChange, min, max, step = 1, hint }: { label: string; value: number; onChange: (v: number) => void; min: number; max: number; step?: number; hint?: string }) {
  const bad = !(value >= min && value <= max);
  return (
    <Field label={label} hint={hint ?? `${min} – ${max}`} error={bad ? `${min} – ${max}` : null}>
      <Input type="number" value={Number.isFinite(value) ? value : ""} min={min} max={max} step={step} onChange={(e) => onChange(e.target.valueAsNumber)} aria-invalid={bad} />
    </Field>
  );
}

function Section({ title, icon, children, onSave, err, dirty }: { title: string; icon: typeof Save; children: ReactNode; onSave?: () => void; err?: string | null; dirty?: boolean }) {
  const { t } = usePrefs();
  return (
    <Panel title={title} icon={icon} actions={onSave ? <Button size="sm" variant={dirty ? "primary" : "subtle"} icon={Save} disabled={!dirty} onClick={onSave}>{t("common.save")}</Button> : undefined}>
      {children}
      {err && <p className="mt-2 text-[12px] text-crit" role="alert">{err}</p>}
    </Panel>
  );
}

function Draft<K extends keyof AgentSettings>({ data, keys, children }: { data: AgentSettings; keys: K[]; children: (d: Pick<AgentSettings, K>, set: (p: Partial<Pick<AgentSettings, K>>) => void, dirty: boolean) => ReactNode }) {
  const pick = () => Object.fromEntries(keys.map((k) => [k, data[k]])) as Pick<AgentSettings, K>;
  const [d, setD] = useState(pick);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => setD(pick()), [data]);
  const dirty = keys.some((k) => JSON.stringify(d[k]) !== JSON.stringify(data[k]));
  return <>{children(d, (p) => setD((x) => ({ ...x, ...p })), dirty)}</>;
}

function Appearance({ save }: { save: (p: Patch, quiet?: boolean) => Promise<boolean> }) {
  const { t, theme, setTheme, lang, setLang, unit, setUnit } = usePrefs();
  return (
    <Section title={t("set.appearance")} icon={Palette}>
      <div className="space-y-3">
        <Row label={t("set.theme")}>
          <Segmented<Theme> label={t("set.theme")} value={theme} onChange={setTheme}
            options={[{ value: "glass", label: t("set.theme.glass") }, { value: "dark", label: t("set.theme.dark") }, { value: "light", label: t("set.theme.light") }]} />
        </Row>
        <Row label={t("set.language")}>
          <Segmented<Lang> label={t("set.language")} value={lang} onChange={(l) => { setLang(l); save({ language: l }, true); }}
            options={[{ value: "pl", label: "Polski" }, { value: "en", label: "English" }]} />
        </Row>
        <Row label={t("set.units")}>
          <Segmented<"C" | "F"> label={t("set.units")} value={unit} onChange={(u) => { setUnit(u); save({ temperature_unit: u }, true); }}
            options={[{ value: "C", label: "°C" }, { value: "F", label: "°F" }]} />
        </Row>
      </div>
    </Section>
  );
}

const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex flex-wrap items-center justify-between gap-3"><span className="text-[13px] text-fg">{label}</span>{children}</div>
);

function AiSection({ data, save, err }: { data: AgentSettings; save: (p: Patch) => Promise<boolean>; err: string | null }) {
  const { t } = usePrefs();
  const toast = useToast();
  const { data: st, reload } = useApi<{ keys: Record<string, boolean>; defaults: Record<string, string> }>("/api/llm/status");
  const [llm, setLlm] = useState(data.llm);
  const [key, setKey] = useState("");
  useEffect(() => setLlm(data.llm), [data.llm]);
  const dirty = JSON.stringify(llm) !== JSON.stringify(data.llm);
  const cloud = llm.provider !== "ollama";
  const saveKey = async (clear = false) => {
    try {
      await api.put("/api/llm/key", { provider: llm.provider, key: clear ? null : key });
      setKey("");
      toast(t("common.saved"));
      reload();
    } catch (e) {
      toast(`${t("common.error")}: ${(e as Error).message}`, "critical");
    }
  };
  return (
    <Section title={t("set.ai")} icon={Sparkles} onSave={() => save({ llm })} err={err} dirty={dirty}>
      <p className="mb-2 text-[12px] text-muted">{t("doctor.llmOff")}</p>
      <Toggle label={t("set.llmEnabled")} checked={llm.enabled} onChange={(v) => setLlm({ ...llm, enabled: v })} />
      <div className="grid gap-x-4 sm:grid-cols-2">
        <Field label={t("set.provider")}>
          <Select value={llm.provider} onChange={(e) => {
            const p = e.target.value as AgentSettings["llm"]["provider"];
            setLlm({ ...llm, provider: p, model: st?.defaults[p] ?? llm.model });
          }}>
            <option value="ollama">Ollama ({t("set.local")})</option>
            <option value="openai">OpenAI</option>
            <option value="anthropic">Anthropic</option>
            <option value="gemini">Google Gemini</option>
          </Select>
        </Field>
        <Field label={t("set.model")}><Input value={llm.model} maxLength={120} onChange={(e) => setLlm({ ...llm, model: e.target.value })} className="font-[family-name:var(--font-sans)]" /></Field>
        <Field label={t("set.baseUrl")} hint={llm.provider === "ollama" ? "http://127.0.0.1:11434" : undefined}>
          <Input value={llm.base_url ?? ""} maxLength={300} onChange={(e) => setLlm({ ...llm, base_url: e.target.value || null })} className="font-[family-name:var(--font-sans)]" />
        </Field>
      </div>
      {cloud && (
        <>
          <Toggle label={t("set.consent")} checked={llm.cloud_consent} onChange={(v) => setLlm({ ...llm, cloud_consent: v })} />
          <div className="mt-2 rounded-[12px] border border-line p-3">
            <p className="mb-2 flex items-center gap-2 text-[12.5px]">
              <KeyRound size={14} className="text-accent" aria-hidden />
              {t("set.apiKey")} ({llm.provider}): <span className={st?.keys[llm.provider] ? "text-ok" : "text-faint"}>{st?.keys[llm.provider] ? t("set.apiKeySet") : t("set.apiKeyMissing")}</span>
            </p>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input type="password" autoComplete="off" value={key} maxLength={500} onChange={(e) => setKey(e.target.value)} placeholder="sk-…" aria-label={t("set.apiKey")} />
              <Button icon={Save} disabled={!key.trim()} onClick={() => saveKey()}>{t("set.apiKeySave")}</Button>
              {st?.keys[llm.provider] && <Button variant="danger" onClick={() => saveKey(true)}>{t("common.delete")}</Button>}
            </div>
            <p className="mt-2 text-[11px] text-faint">{t("set.apiKeyHint")}</p>
          </div>
        </>
      )}
    </Section>
  );
}

export function Settings() {
  const { t, locale } = usePrefs();
  const { status } = useAgent();
  const { data, setData } = useApi<AgentSettings>("/api/settings");
  const mon = useSave((s) => setData(s));
  const hist = useSave((s) => setData(s));
  const src = useSave((s) => setData(s));
  const ai = useSave((s) => setData(s));
  const app = useSave((s) => setData(s));
  const res = status?.resources;

  return (
    <div className="space-y-4">
      <PageHeader title={t("set.title")} />
      <div className="grid gap-4 xl:grid-cols-2">
        <Appearance save={app.save} />
        {data && (
          <Draft data={data} keys={["sample_interval_s", "background_interval_s", "flush_interval_s", "ring_minutes"]}>
            {(d, set, dirty) => (
              <Section title={t("set.monitoring")} icon={Activity} dirty={dirty} err={mon.err} onSave={() => mon.save(d)}>
                <div className="grid gap-x-4 sm:grid-cols-2">
                  <NumField label={t("set.sample")} value={d.sample_interval_s} min={0.25} max={10} step={0.25} onChange={(v) => set({ sample_interval_s: v })} />
                  <NumField label={t("set.background")} value={d.background_interval_s} min={1} max={60} onChange={(v) => set({ background_interval_s: v })} hint={t("set.backgroundHint")} />
                  <NumField label={t("set.flush")} value={d.flush_interval_s} min={1} max={60} onChange={(v) => set({ flush_interval_s: v })} hint={t("bb.lossHint", { s: d.flush_interval_s })} />
                  <NumField label={t("set.ring")} value={d.ring_minutes} min={2} max={120} onChange={(v) => set({ ring_minutes: v })} />
                </div>
              </Section>
            )}
          </Draft>
        )}
        {data && (
          <Draft data={data} keys={["raw_retention_hours", "aggregate_retention_days"]}>
            {(d, set, dirty) => (
              <Section title={t("set.history")} icon={Database} dirty={dirty} err={hist.err} onSave={() => hist.save(d)}>
                <div className="grid gap-x-4 sm:grid-cols-2">
                  <NumField label={t("set.rawRetention")} value={d.raw_retention_hours} min={1} max={336} onChange={(v) => set({ raw_retention_hours: v })} />
                  <NumField label={t("set.aggRetention")} value={d.aggregate_retention_days} min={1} max={3650} onChange={(v) => set({ aggregate_retention_days: v })} />
                </div>
                {status && <p className="mt-2 text-[11.5px] text-faint">{t("bb.db")}: {status.blackbox.db.raw_samples.toLocaleString(locale)} {t("bb.samples")}, {status.blackbox.db.aggregate_rows.toLocaleString(locale)} {t("bb.aggregates")}</p>}
              </Section>
            )}
          </Draft>
        )}
        {data && (
          <Draft data={data} keys={["lhm_http_url", "smart_enabled", "smart_interval_s", "presentmon_path", "game_detection"]}>
            {(d, set, dirty) => (
              <Section title={t("set.sources")} icon={Plug} dirty={dirty} err={src.err} onSave={() => src.save(d)}>
                <Field label={t("set.lhm")} hint={t("set.lhmHint")}><Input value={d.lhm_http_url} maxLength={300} onChange={(e) => set({ lhm_http_url: e.target.value })} className="font-[family-name:var(--font-sans)]" /></Field>
                <Field label={t("set.presentmon")}><Input value={d.presentmon_path ?? ""} maxLength={500} placeholder="C:\\Tools\\PresentMon.exe" onChange={(e) => set({ presentmon_path: e.target.value || null })} className="font-[family-name:var(--font-sans)]" /></Field>
                <Toggle label={t("set.smart")} checked={d.smart_enabled} onChange={(v) => set({ smart_enabled: v })} hint={t("set.smartHint")} />
                <NumField label={t("set.smartInterval")} value={d.smart_interval_s} min={60} max={86400} onChange={(v) => set({ smart_interval_s: v })} />
                <Toggle label={t("set.gameDetection")} checked={d.game_detection} onChange={(v) => set({ game_detection: v })} />
              </Section>
            )}
          </Draft>
        )}
        <Panel title={t("set.adapters")} icon={Cpu}>
          {!status ? <p className="text-faint">{t("common.loading")}</p> : (
            <ul className="divide-y divide-line/60">
              {status.adapters.map((a) => (
                <li key={a.id} className="flex items-start gap-3 py-2">
                  <span className={cx("mt-1.5 h-2 w-2 shrink-0 rounded-full", a.available ? "bg-ok" : "bg-line-strong")} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <p className="text-[13px] text-fg">{a.name} <span className="text-[11px] text-faint">· {a.available ? t("common.active") : t("set.unavailable")}{a.read_ms !== null ? ` · ${fmtNumber(a.read_ms, 1, locale)} ms` : ""}</span></p>
                    <p className="text-[11.5px] text-muted">{a.detail}</p>
                    {a.last_error && <p className="text-[11.5px] text-crit">{a.last_error}</p>}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {status && status.planned_sources.length > 0 && (
            <>
              <p className="label-caps mb-1 mt-4">{t("set.plannedSources")}</p>
              <ul className="space-y-1">
                {status.planned_sources.map((p) => <li key={p.id} className="text-[12px] text-muted"><Chip className="mr-1.5">{t("common.planned")}</Chip>{p.name} — <span className="text-faint">{p.note}</span></li>)}
              </ul>
            </>
          )}
        </Panel>
        {data && <AiSection data={data} save={ai.save} err={ai.err} />}
        <Panel title={t("set.privacy")} icon={ShieldCheck}>
          <ul className="space-y-2.5 text-[12.5px]">
            <li className="flex items-start gap-2 text-fg/90"><ShieldCheck size={15} className="mt-0.5 shrink-0 text-ok" aria-hidden />{t("set.noTelemetry")}</li>
            <li className="flex items-start gap-2 text-fg/90"><ShieldCheck size={15} className="mt-0.5 shrink-0 text-ok" aria-hidden />{t("set.safety")}</li>
            <li className="flex items-start gap-2 text-fg/90"><ShieldCheck size={15} className="mt-0.5 shrink-0 text-ok" aria-hidden />{t("set.localOnly")}</li>
            <li className="flex items-start gap-2 text-muted"><Info size={15} className="mt-0.5 shrink-0" aria-hidden /><span><strong className="font-medium text-fg">{t("set.cloudSync")}:</strong> {t("set.cloudSyncPlanned")}</span></li>
          </ul>
        </Panel>
        <Panel title={t("set.resources")} icon={Gauge}>
          {!res ? <p className="text-faint">{t("common.loading")}</p> : (
            <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-[12.5px] sm:grid-cols-3">
              <Stat label="RAM (RSS)" value={`${fmtNumber(res.rss_mb, 1, locale)} MB`} />
              <Stat label={`CPU ${t("common.avg")}`} value={res.cpu_pct_avg === null ? "—" : `${fmtNumber(res.cpu_pct_avg, 2, locale)}%`} />
              <Stat label={`CPU ${t("common.max")}`} value={res.cpu_pct_max === null ? "—" : `${fmtNumber(res.cpu_pct_max, 2, locale)}%`} />
              <Stat label={t("set.loopTime")} value={res.loop_ms === null ? "—" : `${fmtNumber(res.loop_ms, 1, locale)} ms`} />
              <Stat label={t("set.interval")} value={`${res.interval_s} s`} />
              <Stat label={t("set.clients")} value={`${res.visible_clients} / ${res.clients}`} />
            </div>
          )}
          <p className="mt-3 text-[11px] text-faint">{t("m.measuredNote")}</p>
        </Panel>
        <Panel title={t("set.plans")} icon={BadgeCheck}>
          <p className="mb-3 text-[12px] text-muted">{t("set.plansHint")}</p>
          {status && (
            <ul className="grid gap-1.5 sm:grid-cols-2">
              {status.features.features.map((f) => (
                <li key={f.id} className="flex items-center justify-between gap-2 rounded-[10px] border border-line px-2.5 py-1.5 text-[12px]">
                  <span className="truncate text-fg">{t(`feat.${f.id}` as Key)}</span>
                  <span className="flex shrink-0 gap-1">
                    <Chip>{f.tier.toUpperCase()}</Chip>
                    <Chip tone={f.status === "available" ? "ok" : f.status === "beta" ? "accent" : "muted"}>{t(`common.${f.status}` as Key)}</Chip>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        <Panel title={t("set.about")} icon={Info}>
          <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-[12.5px]">
            <span className="text-muted">{t("set.version")}</span><span className="text-fg">ThermoMind AI {status?.version ?? "—"} (Glass Premium)</span>
            <span className="text-muted">{t("set.platform")}</span><span className="text-fg">{status?.platform ?? "—"}</span>
            <span className="text-muted">{t("set.mode")}</span><span className="text-fg">{status ? (status.mode === "demo" ? t("mode.demo") : t("mode.live")) : "—"}</span>
          </div>
        </Panel>
      </div>
    </div>
  );
}

const Stat = ({ label, value }: { label: string; value: string }) => (
  <div><p className="label-caps">{label}</p><p className="num mt-0.5 text-fg">{value}</p></div>
);
