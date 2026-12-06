import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, Eye, RefreshCw, Send, Settings2, ShieldCheck, Sparkles, Stethoscope } from "lucide-react";
import { useState } from "react";
import { Button, CertaintyBadge, Chip, EmptyState, PageHeader, Panel, Segmented, SeverityBadge, SeverityIcon, cx } from "../components/ui/primitives";
import { api } from "../lib/api";
import { fmtDuration, fmtTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { usePrefs } from "../lib/prefs";
import type { Diagnosis, DoctorReport } from "../lib/types";

const WINDOWS = [300, 900, 1800, 3600, 7200];

function DiagnosisCard({ d }: { d: Diagnosis }) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(d.severity !== "info");
  return (
    <article className="glass rounded-[18px] p-4 sm:p-5">
      <header className="flex items-start gap-3">
        <div className="mt-0.5"><SeverityIcon severity={d.severity} size={20} /></div>
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] font-semibold tracking-tight text-fg">{d.title}</h3>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <SeverityBadge severity={d.severity} />
            <CertaintyBadge certainty={d.certainty} />
            <Chip>{t("doctor.confidence")}: {Math.round(d.confidence * 100)}%</Chip>
            <Chip>{d.component.toUpperCase()}</Chip>
          </div>
        </div>
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label={t("common.details")}
          className="grid h-8 w-8 shrink-0 place-items-center rounded-[9px] text-muted hover:bg-surface-strong hover:text-fg">
          <ChevronDown size={16} className={cx("transition-transform", open && "rotate-180")} aria-hidden />
        </button>
      </header>
      <p className="mt-3 text-[13px] leading-relaxed text-fg/85">{d.description}</p>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              <section>
                <h4 className="label-caps mb-1.5">{t("doctor.cause")}</h4>
                <p className="text-[13px] text-fg/85">{d.probable_cause}</p>
                <h4 className="label-caps mb-1.5 mt-4">{t("doctor.evidence")}</h4>
                <dl className="divide-y divide-line/60 rounded-[12px] border border-line">
                  {d.evidence.map((e, i) => (
                    <div key={i} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-3 py-2 text-[12.5px]">
                      <dt className="text-muted">{e.label}</dt>
                      <dd className="num text-right text-fg">{e.value}</dd>
                      {e.detail && <dd className="col-span-2 mt-0.5 text-[11px] text-faint">{e.detail}</dd>}
                    </div>
                  ))}
                </dl>
                <p className="mt-2 text-[11px] text-faint">{t("doctor.quality")}: {d.evidence_quality} · {t("doctor.engine")}: {d.rule}</p>
              </section>
              <section>
                <h4 className="label-caps mb-1.5">{t("doctor.recommendations")}</h4>
                <ol className="list-decimal space-y-1.5 pl-5 text-[13px] text-fg/85 marker:text-faint">
                  {d.recommendations.map((r, i) => <li key={i}>{r}</li>)}
                </ol>
                {d.alternatives.length > 0 && (
                  <>
                    <h4 className="label-caps mb-1.5 mt-4">{t("doctor.alternatives")}</h4>
                    <ul className="list-disc space-y-1 pl-5 text-[12.5px] text-muted marker:text-faint">
                      {d.alternatives.map((r, i) => <li key={i}>{r}</li>)}
                    </ul>
                  </>
                )}
              </section>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </article>
  );
}

interface Preview { provider: string; model: string; enabled: boolean; cloud: boolean; consent: boolean; payload: unknown }
interface Explained { provider: string; model: string; text: string }

function LlmPanel({ windowS, go }: { windowS: number; go: (p: string) => void }) {
  const { t, lang } = usePrefs();
  const { data: pv } = useApi<Preview>(`/api/doctor/explain/preview?window_s=${windowS}&lang=${lang}`);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<Explained | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!pv) return null;
  const send = async () => {
    setBusy(true);
    setErr(null);
    try {
      setRes(await api.post<Explained>("/api/doctor/explain", { window_s: windowS, lang }));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel title={t("doctor.llmTitle")} icon={Sparkles}>
      {!pv.enabled ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-2xl text-[12.5px] text-muted">{t("doctor.llmOff")}</p>
          <Button size="sm" icon={Settings2} onClick={() => go("/settings")}>{t("doctor.llmEnable")}</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <p className={cx("flex items-start gap-2 text-[12.5px]", pv.cloud ? "text-warn" : "text-ok")}>
            <ShieldCheck size={15} className="mt-0.5 shrink-0" aria-hidden />
            {pv.cloud ? t("doctor.llmCloudWarn", { provider: pv.provider }) : t("doctor.llmLocal")}
          </p>
          {pv.cloud && !pv.consent && <p className="text-[12.5px] text-crit">{t("doctor.llmConsentMissing")}</p>}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" icon={Eye} variant="ghost" onClick={() => setShow(!show)} aria-expanded={show}>{t("doctor.llmPreview")}</Button>
            <Button size="sm" icon={Send} variant="primary" disabled={busy || (pv.cloud && !pv.consent)} onClick={send}>
              {busy ? t("common.loading") : t("doctor.llmSend")}
            </Button>
          </div>
          {show && (
            <pre className="max-h-72 overflow-auto rounded-[12px] border border-line bg-bg/60 p-3 font-[family-name:var(--font-mono)] text-[11px] leading-relaxed text-muted">
              {JSON.stringify(pv.payload, null, 2)}
            </pre>
          )}
          {err && <p className="text-[12.5px] text-crit" role="alert">{err}</p>}
          {res && (
            <div className="rounded-[14px] border border-line bg-surface p-4">
              <p className="label-caps mb-2">{t("doctor.llmResult", { provider: res.provider, model: res.model })}</p>
              <div className="whitespace-pre-wrap text-[13px] leading-relaxed text-fg/90">{res.text}</div>
              <p className="mt-3 text-[11px] text-faint">{t("doctor.llmDisclaimer")}</p>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}

export function Doctor({ go }: { go: (p: string) => void }) {
  const { t, lang, locale } = usePrefs();
  const [windowS, setWindowS] = useState(300);
  const { data, error, loading, reload } = useApi<DoctorReport>(`/api/doctor?window_s=${windowS}&lang=${lang}`, 30000);
  const opts = WINDOWS.map((w) => ({ value: w, label: w < 3600 ? t("common.minutes", { n: w / 60 }) : t("common.hours", { n: w / 3600 }) }));
  return (
    <div className="space-y-4">
      <PageHeader title={t("doctor.title")} subtitle={t("doctor.subtitle")}
        actions={<>
          <Segmented label={t("doctor.window")} value={windowS} options={opts} onChange={setWindowS} />
          <Button icon={RefreshCw} onClick={reload} disabled={loading}>{t("doctor.analyze")}</Button>
        </>}
      />
      {error && <Panel><p className="text-[13px] text-crit" role="alert">{t("common.error")}: {error}</p></Panel>}
      {data && (
        <>
          <p className="text-[12px] text-faint">
            {t("doctor.samples", { n: data.samples, s: fmtDuration(data.window_s, lang) })} · {data.engine} · {fmtTime(data.generated_at, locale)}
          </p>
          {data.status === "insufficient_data" && data.diagnoses.length > 0 && (
            <p className="rounded-[14px] border border-line bg-surface px-4 py-2.5 text-[12.5px] text-muted">{t("doctor.insufficient")}</p>
          )}
          {data.status === "insufficient_data" && data.diagnoses.length === 0 ? (
            <Panel><EmptyState icon={Stethoscope} title={t("status.insufficient")} body={t("doctor.insufficient")} /></Panel>
          ) : data.diagnoses.length === 0 ? (
            <Panel><EmptyState icon={ShieldCheck} title={t("doctor.noIssues")} body={t("doctor.noIssuesHint")} /></Panel>
          ) : (
            <div className="grid gap-4">{data.diagnoses.map((d) => <DiagnosisCard key={d.id} d={d} />)}</div>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            {data.missing_metrics.length > 0 && (
              <Panel title={t("doctor.missing")} icon={Eye}>
                <p className="mb-2 text-[12.5px] text-muted">{t("doctor.missingHint")}</p>
                <div className="flex flex-wrap gap-1.5">{data.missing_metrics.map((m) => <Chip key={m}>{m}</Chip>)}</div>
              </Panel>
            )}
            {data.notes.length > 0 && (
              <Panel title={t("doctor.notes")} icon={Stethoscope}>
                <ul className="list-disc space-y-1 pl-5 text-[12.5px] text-muted">{data.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
              </Panel>
            )}
          </div>
          <LlmPanel windowS={windowS} go={go} />
        </>
      )}
    </div>
  );
}
