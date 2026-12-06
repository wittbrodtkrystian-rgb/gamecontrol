// Diagnostyka mikrofonu w całości w przeglądarce (Web Audio API). Dźwięk nie jest nigdzie wysyłany ani zapisywany.
import { AudioLines, Mic, MicOff, SlidersHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button, Chip, Field, Kpi, PageHeader, Panel, Select, SeverityIcon } from "../components/ui/primitives";
import { fmtNumber } from "../lib/format";
import { usePrefs } from "../lib/prefs";

export interface AudioMetrics { peakDb: number; rmsDb: number; noiseDb: number | null; clips: number }

const db = (x: number) => (x <= 1e-9 ? -120 : 20 * Math.log10(x));

/** Ocena poziomów (czysta funkcja — testowana). */
export function audioVerdict(m: AudioMetrics | null, elapsedS: number): "idle" | "clip" | "quiet" | "noisy" | "ok" {
  if (!m || elapsedS < 3) return "idle";
  if (m.clips > 3) return "clip";
  if (m.peakDb < -30) return "quiet";
  if (m.noiseDb !== null && m.noiseDb > -45) return "noisy";
  return "ok";
}

export function Audio() {
  const { t, locale } = usePrefs();
  const [running, setRunning] = useState(false);
  const [denied, setDenied] = useState(false);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [m, setM] = useState<AudioMetrics | null>(null);
  const [started, setStarted] = useState(0);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stopRef = useRef<() => void>(() => {});

  useEffect(() => () => stopRef.current(), []);

  const start = async () => {
    setDenied(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { deviceId: deviceId || undefined, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
      setDevices((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audioinput"));
      const ctx = new AudioContext();
      const src = ctx.createMediaStreamSource(stream);
      const an = ctx.createAnalyser();
      an.fftSize = 2048;
      an.smoothingTimeConstant = 0.6;
      src.connect(an);
      const time = new Float32Array(an.fftSize);
      const freq = new Uint8Array(an.frequencyBinCount);
      let peak = 0, clips = 0, raf = 0, last = 0;
      const rmsHist: number[] = [];
      const t0 = performance.now();
      setStarted(Date.now());
      const loop = (now: number) => {
        an.getFloatTimeDomainData(time);
        let sum = 0, framePeak = 0;
        for (const v of time) {
          const a = Math.abs(v);
          sum += v * v;
          if (a > framePeak) framePeak = a;
        }
        if (framePeak >= 0.999) clips++;
        peak = Math.max(peak, framePeak);
        const rms = Math.sqrt(sum / time.length);
        rmsHist.push(rms);
        if (rmsHist.length > 600) rmsHist.shift();
        an.getByteFrequencyData(freq);
        drawSpectrum(canvas.current, freq, ctx.sampleRate);
        if (now - last > 250) {
          last = now;
          const sorted = [...rmsHist].sort((a, b) => a - b);
          const noise = (now - t0) > 2000 ? db(sorted[Math.floor(sorted.length * 0.1)]) : null; // 10. percentyl RMS ≈ szum tła
          setM({ peakDb: db(peak), rmsDb: db(rms), noiseDb: noise, clips });
        }
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
      stopRef.current = () => {
        cancelAnimationFrame(raf);
        stream.getTracks().forEach((tr) => tr.stop());
        ctx.close();
      };
      setRunning(true);
    } catch {
      setDenied(true);
    }
  };

  const stop = () => {
    stopRef.current();
    stopRef.current = () => {};
    setRunning(false);
  };

  const elapsed = started ? (Date.now() - started) / 1000 : 0;
  const v = audioVerdict(m, elapsed);
  const sev = v === "clip" ? "critical" : v === "quiet" || v === "noisy" ? "warning" : v === "ok" ? "ok" : "info";
  const f = (x: number | null | undefined) => (x === null || x === undefined ? "—" : fmtNumber(x, 1, locale));

  return (
    <div className="space-y-4">
      <PageHeader title={t("audio.title")} subtitle={t("audio.subtitle")} />
      <Panel title={t("audio.micTest")} icon={Mic}>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          {devices.length > 0 && (
            <div className="sm:w-80">
              <Field label={t("audio.device")}>
                <Select value={deviceId} disabled={running} onChange={(e) => setDeviceId(e.target.value)}>
                  <option value="">{t("audio.defaultDevice")}</option>
                  {devices.map((d, i) => <option key={d.deviceId || i} value={d.deviceId}>{d.label || `${t("audio.device")} ${i + 1}`}</option>)}
                </Select>
              </Field>
            </div>
          )}
          <div className="py-1.5">
            {running ? <Button icon={MicOff} onClick={stop}>{t("audio.stop")}</Button> : <Button icon={Mic} variant="primary" onClick={start}>{t("audio.start")}</Button>}
          </div>
        </div>
        {denied && <p className="mt-3 text-[12.5px] text-crit" role="alert">{t("audio.denied")}</p>}
        <div className="mt-5 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Kpi label={t("audio.peak")} value={f(m?.peakDb)} unit="dBFS" />
          <Kpi label={t("audio.rms")} value={f(m?.rmsDb)} unit="dBFS" />
          <Kpi label={t("audio.noise")} value={f(m?.noiseDb)} unit="dBFS" />
          <Kpi label={t("audio.clips")} value={m ? String(m.clips) : "—"} tone={m && m.clips > 3 ? "crit" : undefined} />
        </div>
        <div className="mt-5">
          <p className="label-caps mb-1.5">{t("audio.spectrum")}</p>
          <canvas ref={canvas} width={1200} height={180} className="h-[140px] w-full rounded-[12px] border border-line bg-bg/40" role="img" aria-label={t("audio.spectrum")} />
        </div>
        <p className="mt-4 flex items-start gap-2 text-[13px] text-fg/90" role="status">
          <SeverityIcon severity={sev} /> <span><strong className="mr-1 font-medium">{t("audio.verdict")}:</strong>{t(`audio.v.${v}`)}</span>
        </p>
        <p className="mt-2 text-[11px] text-faint">{t("audio.method")}</p>
      </Panel>
      <Panel title={t("audio.plannedTitle")} icon={SlidersHorizontal} actions={<Chip>{t("common.planned")}</Chip>}>
        <p className="flex items-start gap-2 text-[12.5px] text-muted"><AudioLines size={15} className="mt-0.5 shrink-0" aria-hidden />{t("audio.planned")}</p>
      </Panel>
    </div>
  );
}

function drawSpectrum(c: HTMLCanvasElement | null, freq: Uint8Array, sampleRate: number) {
  if (!c) return;
  const g = c.getContext("2d");
  if (!g) return;
  const W = c.width, H = c.height;
  g.clearRect(0, 0, W, H);
  const color = getComputedStyle(document.documentElement).getPropertyValue("--tm-accent").trim() || "#38bdf8";
  const maxF = Math.min(sampleRate / 2, 16000);
  const bins = Math.floor((freq.length * maxF) / (sampleRate / 2));
  const bars = 96;
  const bw = W / bars;
  g.fillStyle = color;
  for (let i = 0; i < bars; i++) {
    // skala logarytmiczna częstotliwości (40 Hz – 16 kHz)
    const f0 = 40 * Math.pow(maxF / 40, i / bars);
    const f1 = 40 * Math.pow(maxF / 40, (i + 1) / bars);
    const b0 = Math.floor((f0 / maxF) * bins), b1 = Math.max(b0 + 1, Math.floor((f1 / maxF) * bins));
    let v = 0;
    for (let b = b0; b < b1 && b < freq.length; b++) v = Math.max(v, freq[b]);
    const h = (v / 255) * (H - 6);
    g.globalAlpha = 0.85;
    g.beginPath();
    g.roundRect(i * bw + 1, H - h, Math.max(1, bw - 2), h, [3, 3, 0, 0]);
    g.fill();
  }
}
