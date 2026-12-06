"""AI Doctor — deterministyczny i statystyczny silnik diagnostyczny (działa offline).

Zasady:
  * każda diagnoza ma poziom pewności (`certainty`): confirmed tylko gdy problem zgłasza bezpośrednio
    sprzęt (flaga throttlingu, samoocena SMART); wnioskowanie z kilku pomiarów to `likely`, a hipotezy `possible`,
  * progi temperatur zależą od modelu (doctor/thresholds.py); progi ogólne obniżają pewność,
  * brak danych nie jest traktowany jako „wszystko w porządku” — trafia do `missing_metrics`.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from ..core.stats import linreg, mean, median, percentile, stdev, values_of
from ..gaming.frames import compute_frame_stats
from ..hardware.base import Inventory
from ..hardware.smart_adapter import SmartDevice
from ..models import Component, Diagnosis, DoctorReport, Evidence
from . import messages as msg
from .thresholds import ThermalLimit, cpu_limits, gpu_limits, motherboard_limit, storage_limits

KEY_METRICS = ("cpu.temp", "cpu.load", "cpu.clock", "gpu.temp", "gpu.load", "mem.load")
SEV_ORDER = {"info": 0, "warning": 1, "critical": 2}


@dataclass
class Context:
    window: list[tuple[float, dict]]
    inventory: Inventory = field(default_factory=Inventory)
    lang: str = "pl"
    mode: str = "live"
    qualities: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    smart: list[SmartDevice] = field(default_factory=list)
    frametimes: list[float] = field(default_factory=list)
    idle_baseline: dict[str, float] = field(default_factory=dict)
    trends: list[dict] = field(default_factory=list)
    now: float = field(default_factory=time.time)

    def vals(self, metric: str) -> list[float]:
        return values_of(self.window, metric)

    def paired(self, *metrics: str) -> list[tuple[float, ...]]:
        out = []
        for _, v in self.window:
            if all(v.get(m) is not None for m in metrics):
                out.append(tuple(v[m] for m in metrics))
        return out

    def measured(self, metric: str) -> bool:
        return self.qualities.get(metric, "measured") != "nominal"


def _f(x: float | None, unit: str = "", nd: int = 1) -> str:
    return "—" if x is None else f"{x:.{nd}f}{(' ' + unit) if unit else ''}"


class Doctor:
    def __init__(self) -> None:
        self.rules = [
            self.r_thermal, self.r_hotspot_delta, self.r_cpu_throttle, self.r_gpu_throttle, self.r_gpu_power_limit,
            self.r_cpu_power_limit, self.r_ram, self.r_memory_leak, self.r_vram, self.r_clock_instability,
            self.r_idle_power, self.r_fan_stopped, self.r_cooling_saturation, self.r_temp_jump, self.r_smart,
            self.r_frametime, self.r_bottleneck, self.r_cooling_trend,
        ]

    # --- API --------------------------------------------------------------------------------
    def analyze(self, ctx: Context) -> DoctorReport:
        diags: list[Diagnosis] = []
        notes: list[str] = []
        for rule in self.rules:
            try:
                diags.extend(rule(ctx) or [])
            except Exception as e:  # reguła nie może zatrzymać całej analizy
                notes.append(f"{rule.__name__}: {type(e).__name__}")
        diags.sort(key=lambda d: (-SEV_ORDER[d.severity], -d.confidence))
        span = (ctx.window[-1][0] - ctx.window[0][0]) if len(ctx.window) > 1 else 0.0
        present = {k for _, v in ctx.window for k in v}
        missing = [m for m in KEY_METRICS if m not in present or (m == "cpu.clock" and not ctx.measured(m))]
        if len(ctx.window) < 10:
            status = "insufficient_data"
        elif diags:
            status = max((d.severity for d in diags), key=lambda s: SEV_ORDER[s])
        else:
            status = "ok"
        return DoctorReport(generated_at=ctx.now, mode=ctx.mode, window_s=round(span, 1), samples=len(ctx.window),
                            status=status, missing_metrics=missing, diagnoses=diags, notes=notes)  # type: ignore[arg-type]

    # --- pomocnicze -------------------------------------------------------------------------
    def _diag(self, ctx: Context, rule: str, comp: Component, sev: str, cert: str, conf: float, key: str, params: dict,
              evidence: list[Evidence], quality_extra: str = "", uid: str | None = None) -> Diagnosis:
        text = msg.render(key, ctx.lang, **params)
        n = len(ctx.window)
        q = msg.CERTAINTY_NOTE[ctx.lang if ctx.lang in ("pl", "en") else "pl"][cert]
        samples = f"Próbek: {n}." if ctx.lang == "pl" else f"Samples: {n}."
        return Diagnosis(id=uid or rule, rule=rule, component=comp, severity=sev, certainty=cert,  # type: ignore[arg-type]
                         confidence=round(max(0.05, min(0.99, conf)), 2), evidence_quality=" ".join(x for x in (q, quality_extra, samples) if x),
                         evidence=evidence, detected_at=ctx.now, **text)

    def _limit_note(self, ctx: Context, lim: ThermalLimit) -> str:
        if ctx.lang == "en":
            return f"Threshold source: {'vendor data' if lim.source == 'vendor' else 'generic threshold'} ({lim.note})."
        return f"Źródło progu: {'dane producenta' if lim.source == 'vendor' else 'próg ogólny'} ({lim.note})."

    def _ev(self, ctx: Context, metric: str, label_pl: str, label_en: str, value: str, detail: str | None = None) -> Evidence:
        return Evidence(metric=metric, label=label_pl if ctx.lang == "pl" else label_en, value=value, detail=detail)

    # --- reguły termiczne -------------------------------------------------------------------
    def _thermal_targets(self, ctx: Context) -> list[tuple[str, Component, ThermalLimit, str, str]]:
        inv = ctx.inventory
        gl = gpu_limits(inv.gpu_names[0] if inv.gpu_names else None)
        t = [("cpu.temp", Component.cpu, cpu_limits(inv.cpu_name), "cpu", "cpu_overheat"),
             ("gpu.temp", Component.gpu, gl.core, "gpu", "gpu_overheat"),
             ("gpu.hotspot", Component.gpu, gl.hotspot, "hotspot", "hotspot_high"),
             ("gpu.vram_temp", Component.gpu, gl.vram, "vram", "vram_overheat")]
        present = {k for _, v in ctx.window[-5:] for k in v}
        for m in sorted(present):
            mm = re.match(r"^storage\.(.+)\.temp$", m)
            if mm:
                key = mm.group(1)
                t.append((m, Component.storage, storage_limits(inv.storage_types.get(key)), "storage", f"storage_overheat:{key}"))
            elif re.match(r"^mb\..+\.temp$", m):
                t.append((m, Component.motherboard, motherboard_limit(m), "board", f"board_overheat:{m}"))
        return t

    def r_thermal(self, ctx: Context) -> list[Diagnosis]:
        out = []
        for metric, comp, lim, part_key, rid in self._thermal_targets(ctx):
            vals = ctx.vals(metric)
            if len(vals) < 10:
                continue
            frac = sum(1 for v in vals if v >= lim.warn) / len(vals)
            mx = max(vals)
            if frac < 0.1 and mx < lim.critical:
                continue
            name = ctx.labels.get(metric, metric).split(" — ")[0]
            part = msg.part(part_key, ctx.lang, name=name)
            if comp == Component.cpu and lim.runs_at_limit_by_design and lim.tjmax and mx <= lim.tjmax + 1:
                load = self._load_at_hot(ctx, lim)
                if load is not None and load >= 80:
                    out.append(self._diag(ctx, "cpu_at_limit_by_design", comp, "info", "likely", 0.75, "at_limit_by_design",
                                          dict(cpu=ctx.inventory.cpu_name or "CPU", max=mx, load=load, tj=lim.tjmax),
                                          [self._ev(ctx, metric, "Maks. temperatura", "Max temperature", _f(mx, "°C")),
                                           self._ev(ctx, "cpu.load", "Obciążenie (mediana)", "Load (median)", _f(load, "%", 0))],
                                          self._limit_note(ctx, lim)))
                    continue
            crit_frac = sum(1 for v in vals if v >= lim.critical) / len(vals)
            sev = "critical" if crit_frac >= 0.1 else "warning"
            cert = "likely" if lim.source == "vendor" else "possible"
            conf = (0.85 if lim.source == "vendor" else 0.6) * min(1.0, len(vals) / 60)
            out.append(self._diag(ctx, rid.split(":")[0], comp, sev, cert, conf, "overheat",
                                  dict(part=part, pct=100 * frac, warn=lim.warn, max=mx),
                                  [self._ev(ctx, metric, "Maks.", "Max", _f(mx, "°C")),
                                   self._ev(ctx, metric, "95. percentyl", "95th percentile", _f(percentile(vals, 95), "°C")),
                                   self._ev(ctx, metric, "Próg ostrzegawczy / krytyczny", "Warning / critical threshold", f"{lim.warn:.0f} / {lim.critical:.0f} °C"),
                                   self._ev(ctx, metric, "Czas powyżej progu", "Time above threshold", f"{100 * frac:.0f}%")],
                                  self._limit_note(ctx, lim), uid=rid))
        return out

    def _load_at_hot(self, ctx: Context, lim: ThermalLimit) -> float | None:
        """Mediana obciążenia CPU w chwilach, gdy temperatura była blisko Tjmax."""
        thr = (lim.tjmax or lim.critical) - 3
        hot = [l for t, l in ctx.paired("cpu.temp", "cpu.load") if t >= thr]
        return median(hot) if hot else None

    def r_hotspot_delta(self, ctx: Context) -> list[Diagnosis]:
        rows = [(t, h) for t, h, l in ctx.paired("gpu.temp", "gpu.hotspot", "gpu.load") if l >= 80]
        if len(rows) < 20:
            return []
        delta = mean([h - t for t, h in rows]) or 0
        if delta < 25:
            return []
        return [self._diag(ctx, "hotspot_delta", Component.gpu, "warning", "possible", 0.5, "hotspot_delta", dict(delta=delta),
                           [self._ev(ctx, "gpu.hotspot", "Średnia różnica Hot Spot – rdzeń", "Mean hot-spot – core delta", _f(delta, "°C")),
                            self._ev(ctx, "gpu.temp", "Próbek pod obciążeniem", "Loaded samples", str(len(rows)))])]

    def _throttle_inference(self, ctx: Context, temp_m: str, clk_m: str, load_m: str, lim: ThermalLimit) -> tuple[float, float, float] | None:
        if not ctx.measured(clk_m):
            return None
        rows = [(t, c) for t, c, l in ctx.paired(temp_m, clk_m, load_m) if l >= 60]
        if len(rows) < 15:
            return None
        hot_thr = (lim.tjmax - 3) if lim.tjmax else lim.critical
        hot = [c for t, c in rows if t >= hot_thr]
        if len(hot) < 5:
            return None
        cool = [c for t, c in rows if t < lim.warn]
        base = median(cool) if len(cool) >= 5 else percentile([c for _, c in rows], 90)
        hot_med = median(hot)
        if not base or not hot_med:
            return None
        drop = 1 - hot_med / base
        return (drop, base, hot_med) if drop >= 0.07 else None

    def r_cpu_throttle(self, ctx: Context) -> list[Diagnosis]:
        lim = cpu_limits(ctx.inventory.cpu_name)
        res = self._throttle_inference(ctx, "cpu.temp", "cpu.clock", "cpu.load", lim)
        if not res:
            return []
        drop, base, hot = res
        detail = (f"przy temperaturze ≥ {(lim.tjmax or lim.critical) - 3:.0f} °C taktowanie spadło z {base:.0f} do {hot:.0f} MHz (−{100 * drop:.0f}%)."
                  if ctx.lang == "pl" else f"at ≥ {(lim.tjmax or lim.critical) - 3:.0f} °C clocks fell from {base:.0f} to {hot:.0f} MHz (−{100 * drop:.0f}%).")
        sev, extra = "warning", ""
        hot_load = self._load_at_hot(ctx, lim)
        if lim.runs_at_limit_by_design and hot_load is not None and hot_load >= 80:
            sev = "info"  # projektowe ograniczanie boostu przy Tjmax pod pełnym obciążeniem
            extra = (" Dla tego modelu przy pełnym obciążeniu jest to zachowanie projektowe." if ctx.lang == "pl"
                     else " For this model this is by-design behaviour under full load.")
        return [self._diag(ctx, "cpu_thermal_throttle", Component.cpu, sev, "likely", 0.7, "thermal_throttle",
                           dict(part=msg.part("cpu", ctx.lang), detail=detail + extra),
                           [self._ev(ctx, "cpu.clock", "Taktowanie bez przegrzania", "Clock when cool", _f(base, "MHz", 0)),
                            self._ev(ctx, "cpu.clock", "Taktowanie przy limicie", "Clock at limit", _f(hot, "MHz", 0)),
                            self._ev(ctx, "cpu.temp", "Maks. temperatura", "Max temperature", _f(max(ctx.vals("cpu.temp")), "°C"))],
                           self._limit_note(ctx, lim))]

    def r_gpu_throttle(self, ctx: Context) -> list[Diagnosis]:
        flags = [f for f, l in ctx.paired("gpu.throttle_thermal", "gpu.load") if l >= 50]
        temps = ctx.vals("gpu.temp")
        gl = gpu_limits(ctx.inventory.gpu_names[0] if ctx.inventory.gpu_names else None)
        part = msg.part("gpu", ctx.lang)
        if len(flags) >= 10:
            frac = sum(1 for f in flags if f >= 0.5) / len(flags)
            if frac >= 0.05:
                mx = max(temps) if temps else None
                sev = "critical" if frac >= 0.5 and mx is not None and mx >= gl.core.critical else "warning"
                detail = (f"sterownik zgłaszał ograniczenie termiczne przez {100 * frac:.0f}% czasu pod obciążeniem (maks. {_f(mx, '°C')})."
                          if ctx.lang == "pl" else f"the driver reported thermal limiting for {100 * frac:.0f}% of loaded time (max {_f(mx, '°C')}).")
                clocks = ctx.vals("gpu.clock")
                return [self._diag(ctx, "gpu_thermal_throttle", Component.gpu, sev, "confirmed", 0.95, "thermal_throttle",
                                   dict(part=part, detail=detail),
                                   [self._ev(ctx, "gpu.throttle_thermal", "Flaga thermal (NVML)", "Thermal flag (NVML)", f"{100 * frac:.0f}%"),
                                    self._ev(ctx, "gpu.temp", "Maks. temperatura", "Max temperature", _f(mx, "°C")),
                                    self._ev(ctx, "gpu.clock", "Zakres taktowań", "Clock range",
                                             f"{min(clocks):.0f}–{max(clocks):.0f} MHz" if clocks else "—")])]
            return []
        res = self._throttle_inference(ctx, "gpu.temp", "gpu.clock", "gpu.load", gl.core)
        if not res:
            return []
        drop, base, hot = res
        detail = (f"przy wysokiej temperaturze taktowanie spadło z {base:.0f} do {hot:.0f} MHz (−{100 * drop:.0f}%)."
                  if ctx.lang == "pl" else f"at high temperature clocks fell from {base:.0f} to {hot:.0f} MHz (−{100 * drop:.0f}%).")
        return [self._diag(ctx, "gpu_thermal_throttle", Component.gpu, "warning", "likely", 0.65, "thermal_throttle", dict(part=part, detail=detail),
                           [self._ev(ctx, "gpu.clock", "Taktowanie bez przegrzania", "Clock when cool", _f(base, "MHz", 0)),
                            self._ev(ctx, "gpu.clock", "Taktowanie przy wysokiej temp.", "Clock when hot", _f(hot, "MHz", 0))],
                           self._limit_note(ctx, gl.core))]

    def r_gpu_power_limit(self, ctx: Context) -> list[Diagnosis]:
        rows = [(f, p) for f, p, l in ctx.paired("gpu.throttle_power", "gpu.power", "gpu.load") if l >= 80]
        if len(rows) < 10:
            return []
        frac = sum(1 for f, _ in rows if f >= 0.5) / len(rows)
        if frac < 0.3:
            return []
        lim = ctx.vals("gpu.power_limit")
        power = median([p for _, p in rows]) or 0
        return [self._diag(ctx, "gpu_power_limit", Component.gpu, "info", "confirmed", 0.9, "power_limit_gpu",
                           dict(pct=100 * frac, power=power, limit=lim[-1] if lim else 0),
                           [self._ev(ctx, "gpu.throttle_power", "Flaga limitu mocy", "Power-limit flag", f"{100 * frac:.0f}%"),
                            self._ev(ctx, "gpu.power", "Pobór mocy (mediana)", "Power (median)", _f(power, "W", 0))])]

    def r_cpu_power_limit(self, ctx: Context) -> list[Diagnosis]:
        if not ctx.measured("cpu.clock"):
            return []
        lim = cpu_limits(ctx.inventory.cpu_name)
        rows = [(t, c, p, l) for t, c, p, l in ctx.paired("cpu.temp", "cpu.clock", "cpu.power", "cpu.load") if l >= 80]
        if len(rows) < 20:
            return []
        temps = [r[0] for r in rows]
        if (median(temps) or 0) >= lim.warn - 10:
            return []
        all_clk = ctx.vals("cpu.clock")
        peak = percentile(all_clk, 95) or 0
        loaded_clk = median([r[1] for r in rows]) or 0
        powers = [r[2] for r in rows]
        pm, ps = mean(powers) or 0, stdev(powers) or 0
        drop = 1 - loaded_clk / peak if peak else 0
        if drop < 0.15 or not pm or ps / pm > 0.05:
            return []
        return [self._diag(ctx, "cpu_power_limit", Component.cpu, "info", "possible", 0.45, "power_limit_cpu",
                           dict(load=median([r[3] for r in rows]), temp=median(temps), drop=100 * drop, power=pm),
                           [self._ev(ctx, "cpu.clock", "Szczytowe / pod obciążeniem", "Peak / loaded", f"{peak:.0f} / {loaded_clk:.0f} MHz"),
                            self._ev(ctx, "cpu.power", "Pobór mocy (śr. ± odch.)", "Power (mean ± sd)", f"{pm:.0f} ± {ps:.1f} W")])]

    # --- pamięć -----------------------------------------------------------------------------
    def r_ram(self, ctx: Context) -> list[Diagnosis]:
        vals = ctx.vals("mem.load")
        if len(vals) < 10:
            return []
        p90 = percentile(vals, 90) or 0
        if p90 < 90:
            return []
        used, total = ctx.vals("mem.used"), ctx.vals("mem.total")
        return [self._diag(ctx, "ram_pressure", Component.memory, "critical" if p90 >= 97 else "warning", "likely", 0.85, "ram_pressure",
                           dict(p90=p90, max=max(vals)),
                           [self._ev(ctx, "mem.load", "Wykorzystanie (P90)", "Usage (P90)", _f(p90, "%", 0)),
                            self._ev(ctx, "mem.used", "Użyte / całkowite", "Used / total",
                                     f"{used[-1]:.1f} / {total[-1]:.1f} GB" if used and total else "—")])]

    def r_memory_leak(self, ctx: Context) -> list[Diagnosis]:
        pts = [(ts, v["mem.used"]) for ts, v in ctx.window if v.get("mem.used") is not None]
        if len(pts) < 30 or pts[-1][0] - pts[0][0] < 120:
            return []
        reg = linreg([(t - pts[0][0], v) for t, v in pts])
        if not reg:
            return []
        slope, _, r2 = reg
        rate = slope * 3600
        growth = pts[-1][1] - pts[0][1]
        if rate < 0.5 or r2 < 0.7 or growth < 1.0:
            return []
        minutes = (pts[-1][0] - pts[0][0]) / 60
        return [self._diag(ctx, "memory_leak", Component.memory, "warning", "possible", 0.4 + 0.3 * r2, "memory_leak",
                           dict(rate=rate, minutes=minutes, r2=r2),
                           [self._ev(ctx, "mem.used", "Przyrost", "Growth", f"+{growth:.1f} GB"),
                            self._ev(ctx, "mem.used", "Tempo (regresja liniowa)", "Rate (linear regression)", f"{rate:.2f} GB/h, R² {r2:.2f}")])]

    def r_vram(self, ctx: Context) -> list[Diagnosis]:
        vals = ctx.vals("gpu.vram_load")
        if len(vals) < 10:
            return []
        p90 = percentile(vals, 90) or 0
        if p90 < 95:
            return []
        fs = compute_frame_stats(ctx.frametimes) if len(ctx.frametimes) >= 300 else None
        spikes = bool(fs and fs.stutter_pct >= 0.3)
        extra = ""
        if spikes:
            extra = " Jednocześnie wykryto skoki czasu klatki." if ctx.lang == "pl" else " Frametime spikes were detected at the same time."
        used, total = ctx.vals("gpu.vram_used"), ctx.vals("gpu.vram_total")
        return [self._diag(ctx, "vram_pressure", Component.gpu, "warning", "likely" if spikes else "possible", 0.75 if spikes else 0.5,
                           "vram_pressure", dict(p90=p90, used=used[-1] if used else 0, total=total[-1] if total else 0, extra=extra),
                           [self._ev(ctx, "gpu.vram_load", "Wykorzystanie VRAM (P90)", "VRAM usage (P90)", _f(p90, "%", 0)),
                            self._ev(ctx, "game.frametime", "Mikroprzycięcia", "Stutter", f"{fs.stutter_pct:.2f}%" if fs else "—")])]

    # --- taktowania i energia ---------------------------------------------------------------
    def r_clock_instability(self, ctx: Context) -> list[Diagnosis]:
        out = []
        for comp, clk, load, part_key in ((Component.cpu, "cpu.clock", "cpu.load", "cpu"), (Component.gpu, "gpu.clock", "gpu.load", "gpu")):
            if not ctx.measured(clk):
                continue
            rows = [(c, l) for c, l in ctx.paired(clk, load) if l >= 60]
            if len(rows) < 30:
                continue
            loads = [l for _, l in rows]
            if (stdev(loads) or 0) > 10:
                continue
            clocks = [c for c, _ in rows]
            m, s = mean(clocks) or 0, stdev(clocks) or 0
            if not m or s / m < 0.10:
                continue
            if any(f >= 0.5 for f in ctx.vals(f"{part_key}.throttle_thermal")):
                continue  # oscylacje tłumaczy już throttling termiczny
            out.append(self._diag(ctx, f"{part_key}_clock_instability", comp, "warning", "possible", 0.45, "clock_instability",
                                  dict(part=msg.part(part_key, ctx.lang), load=mean(loads), cv=100 * s / m, lo=min(clocks), hi=max(clocks)),
                                  [self._ev(ctx, clk, "Współczynnik zmienności", "Coefficient of variation", f"{100 * s / m:.1f}%"),
                                   self._ev(ctx, load, "Odchylenie obciążenia", "Load deviation", _f(stdev(loads), "%"))]))
        return out

    def r_idle_power(self, ctx: Context) -> list[Diagnosis]:
        out = []
        for comp, pm, lm, part_key in ((Component.cpu, "cpu.power", "cpu.load", "cpu"), (Component.gpu, "gpu.power", "gpu.load", "gpu")):
            base = ctx.idle_baseline.get(pm)
            if not base:
                continue
            idle = [p for p, l in ctx.paired(pm, lm) if l < 10]
            if len(idle) < 20:
                continue
            now = median(idle) or 0
            if now >= base * 1.5 and now - base >= 10:
                out.append(self._diag(ctx, f"{part_key}_idle_power", comp, "warning", "possible", 0.5, "idle_power",
                                      dict(part=msg.part(part_key, ctx.lang), now=now, base=base),
                                      [self._ev(ctx, pm, "Teraz (spoczynek, mediana)", "Now (idle, median)", _f(now, "W")),
                                       self._ev(ctx, pm, "Typowo (historia)", "Typical (history)", _f(base, "W"))]))
        return out

    # --- chłodzenie -------------------------------------------------------------------------
    def r_fan_stopped(self, ctx: Context) -> list[Diagnosis]:
        out = []
        present = {k for _, v in ctx.window for k in v}
        fans = [m for m in present if m.startswith("fan.") or m == "gpu.fan_rpm"]
        for fm in sorted(fans):
            temp_m = "gpu.temp" if fm.startswith("gpu") else "cpu.temp"
            rows = ctx.paired(fm, temp_m)
            if len(rows) < 10:
                continue
            stop_i = None
            for i in range(1, len(rows)):
                if rows[i][0] <= 50 and max(r[0] for r in rows[:i]) > 300:
                    stop_i = i
                    break
            if stop_i is None or len(rows) - stop_i < 5 or any(r[0] > 50 for r in rows[stop_i:]):
                continue
            before = max(r[0] for r in rows[:stop_i])
            t_stop, t_end = rows[stop_i][1], max(r[1] for r in rows[stop_i:])
            lim = cpu_limits(ctx.inventory.cpu_name) if temp_m == "cpu.temp" else gpu_limits(ctx.inventory.gpu_names[0] if ctx.inventory.gpu_names else None).core
            if t_end - t_stop < 5 or t_end < lim.warn - 15:
                continue
            sev = "critical" if t_end >= lim.warn else "warning"
            label = ctx.labels.get(fm, fm)
            out.append(self._diag(ctx, "fan_stopped", Component.fan, sev, "likely", 0.75, "fan_stopped",
                                  dict(fan=label, before=before, part=msg.part("gpu" if temp_m.startswith("gpu") else "cpu", ctx.lang), temp=t_end),
                                  [self._ev(ctx, fm, "Obroty przed / po", "RPM before / after", f"{before:.0f} / 0 RPM"),
                                   self._ev(ctx, temp_m, "Temperatura przy zatrzymaniu → teraz", "Temperature at stop → now", f"{t_stop:.1f} → {t_end:.1f} °C")],
                                  uid=f"fan_stopped:{fm}"))
        return out

    def r_cooling_saturation(self, ctx: Context) -> list[Diagnosis]:
        gl = gpu_limits(ctx.inventory.gpu_names[0] if ctx.inventory.gpu_names else None).core
        rows = ctx.paired("gpu.fan", "gpu.temp")
        if len(rows) < 20:
            return []
        sat = [(f, t) for f, t in rows if f >= 95 and t >= gl.warn]
        if len(sat) / len(rows) < 0.2:
            return []
        return [self._diag(ctx, "gpu_cooling_saturation", Component.gpu, "warning", "likely", 0.7, "cooling_saturation",
                           dict(part=msg.part("gpu", ctx.lang), fan=median([f for f, _ in sat]), temp=max(t for _, t in sat), warn=gl.warn),
                           [self._ev(ctx, "gpu.fan", "Czas z wentylatorem ≥95% i temp. ≥ progu", "Time with fan ≥95% and temp ≥ threshold", f"{100 * len(sat) / len(rows):.0f}%")])]

    def r_temp_jump(self, ctx: Context) -> list[Diagnosis]:
        out = []
        for tm, lm, comp in (("cpu.temp", "cpu.load", Component.cpu), ("gpu.temp", "gpu.load", Component.gpu)):
            rows = [(ts, v[tm], v.get(lm)) for ts, v in ctx.window if v.get(tm) is not None]
            for (t0, a, la), (t1, b, lb) in zip(rows, rows[1:]):
                if 0 < t1 - t0 <= 5 and abs(b - a) >= 15 and (la is None or lb is None or abs(lb - la) < 20):
                    out.append(self._diag(ctx, f"{comp.value}_temp_jump", comp, "info", "possible", 0.35, "temp_jump",
                                          dict(label=ctx.labels.get(tm, tm), delta=b - a, secs=t1 - t0),
                                          [self._ev(ctx, tm, "Zmiana", "Change", f"{a:.1f} → {b:.1f} °C"),
                                           self._ev(ctx, lm, "Obciążenie", "Load", f"{_f(la, '%', 0)} → {_f(lb, '%', 0)}")]))
                    break
        return out

    def r_cooling_trend(self, ctx: Context) -> list[Diagnosis]:
        out = []
        for tr in ctx.trends:
            if tr.get("slope_per_week", 0) >= 1.0 and tr.get("r2", 0) >= 0.5 and tr.get("days", 0) >= 7:
                part_key = "gpu" if tr["metric"].startswith("gpu") else "cpu"
                out.append(self._diag(ctx, f"{part_key}_cooling_degradation", Component(part_key), "warning", "possible", 0.4 + 0.3 * tr["r2"],
                                      "cooling_degradation", dict(part=msg.part(part_key, ctx.lang), bucket=tr["bucket"], slope=tr["slope_per_week"],
                                                                  days=tr["days"], r2=tr["r2"]),
                                      [self._ev(ctx, tr["metric"], "Trend", "Trend", f"{tr['slope_per_week']:+.1f} °C/tydz." if ctx.lang == "pl" else f"{tr['slope_per_week']:+.1f} °C/week")]))
        return out

    # --- SMART ------------------------------------------------------------------------------
    def r_smart(self, ctx: Context) -> list[Diagnosis]:
        out = []
        for d in ctx.smart:
            ev = [self._ev(ctx, f"storage.{d.key}.temp", "Model", "Model", d.model),
                  self._ev(ctx, None, "Czas pracy", "Power-on time", _f(d.power_on_hours, "h", 0))]
            if d.passed is False:
                out.append(self._diag(ctx, "smart_failed", Component.storage, "critical", "confirmed", 0.97, "smart_failed", dict(model=d.model), ev,
                                      uid=f"smart_failed:{d.key}"))
            sectors = [x or 0 for x in (d.reallocated, d.pending, d.uncorrectable)]
            if any(sectors):
                sev = "critical" if (d.pending or 0) + (d.uncorrectable or 0) > 0 or sum(sectors) > 100 else "warning"
                out.append(self._diag(ctx, "smart_sectors", Component.storage, sev, "likely", 0.8, "smart_sectors",
                                      dict(model=d.model, realloc=int(sectors[0]), pending=int(sectors[1]), unc=int(sectors[2])), ev, uid=f"smart_sectors:{d.key}"))
            if d.type == "nvme":
                details = []
                if d.critical_warning:
                    details.append(f"critical_warning = 0x{int(d.critical_warning):02x}")
                if (d.media_errors or 0) > 0:
                    details.append(("błędy nośnika: " if ctx.lang == "pl" else "media errors: ") + str(int(d.media_errors or 0)))
                if d.available_spare is not None and d.spare_threshold is not None and d.available_spare <= d.spare_threshold:
                    details.append(("zapas bloków: " if ctx.lang == "pl" else "available spare: ") + f"{d.available_spare:.0f}% ≤ {d.spare_threshold:.0f}%")
                if details:
                    sev = "critical" if d.critical_warning or (d.available_spare is not None and d.spare_threshold is not None and d.available_spare <= d.spare_threshold) else "warning"
                    out.append(self._diag(ctx, "smart_nvme", Component.storage, sev, "confirmed", 0.9, "smart_nvme", dict(model=d.model, detail="; ".join(details)),
                                          ev, uid=f"smart_nvme:{d.key}"))
            if d.percentage_used is not None and d.percentage_used >= 90:
                out.append(self._diag(ctx, "smart_wear", Component.storage, "warning", "likely", 0.8, "smart_wear", dict(model=d.model, used=d.percentage_used), ev,
                                      uid=f"smart_wear:{d.key}"))
            if (d.crc_errors or 0) > 0:
                out.append(self._diag(ctx, "smart_crc", Component.storage, "info", "possible", 0.5, "smart_crc", dict(model=d.model, crc=int(d.crc_errors or 0)), ev,
                                      uid=f"smart_crc:{d.key}"))
        return out

    # --- gry --------------------------------------------------------------------------------
    def r_frametime(self, ctx: Context) -> list[Diagnosis]:
        if len(ctx.frametimes) < 300:
            return []
        fs = compute_frame_stats(ctx.frametimes)
        per_min = fs.stutter_count / max(fs.duration_s / 60, 1e-6)
        if fs.stutter_pct < 0.5 and per_min < 2:
            return []
        vram = percentile(ctx.vals("gpu.vram_load"), 90) or 0
        core = percentile(ctx.vals("cpu.load_max_core"), 90) or 0
        pl = ctx.lang == "pl"
        if vram >= 95:
            cause = (f"Prawdopodobnie zapełniona pamięć VRAM ({vram:.0f}%) — dane są przenoszone przez PCIe." if pl
                     else f"Likely saturated VRAM ({vram:.0f}%) — data is swapped over PCIe.")
        elif core >= 95:
            cause = (f"Prawdopodobnie przeciążony wątek procesora ({core:.0f}%)." if pl else f"Likely an overloaded CPU thread ({core:.0f}%).")
        else:
            cause = ("Brak jednoznacznej korelacji z telemetrią — typowe przyczyny to kompilacja shaderów, doczytywanie danych lub procesy w tle."
                     if pl else "No clear telemetry correlation — common causes are shader compilation, asset streaming or background processes.")
        return [self._diag(ctx, "frametime_spikes", Component.game, "warning", "likely" if fs.frames >= 3000 else "possible",
                           0.8 if fs.frames >= 3000 else 0.55, "frametime_spikes",
                           dict(count=fs.stutter_count, pct=fs.stutter_pct, max=fs.max_frametime_ms or 0, p1=fs.p1_low_fps or 0, avg=fs.avg_fps or 0, extra="", cause=cause),
                           [self._ev(ctx, "game.frametime", "Klatki przeanalizowane", "Frames analysed", str(fs.frames)),
                            self._ev(ctx, "game.frametime", "Mikroprzycięcia / min", "Stutters / min", f"{per_min:.1f}"),
                            self._ev(ctx, "game.frametime", "P99 / P99.9 frametime", "P99 / P99.9 frametime", f"{fs.p99_frametime_ms:.1f} / {fs.p999_frametime_ms:.1f} ms"),
                            self._ev(ctx, "gpu.vram_load", "VRAM (P90)", "VRAM (P90)", _f(vram, "%", 0)),
                            self._ev(ctx, "cpu.load_max_core", "Najbardziej obciążony wątek (P90)", "Busiest thread (P90)", _f(core, "%", 0))])]

    def r_bottleneck(self, ctx: Context) -> list[Diagnosis]:
        gaming = [v for _, v in ctx.window if v.get("game.fps")]
        if len(gaming) < 20:
            return []
        gpu = median([v["gpu.load"] for v in gaming if v.get("gpu.load") is not None])
        core = percentile([v["cpu.load_max_core"] for v in gaming if v.get("cpu.load_max_core") is not None], 90)
        if gpu is None:
            return []
        if gpu >= 95:
            return [self._diag(ctx, "bottleneck_gpu", Component.gpu, "info", "likely", 0.8, "bottleneck_gpu", dict(gpu=gpu),
                               [self._ev(ctx, "gpu.load", "Obciążenie GPU (mediana)", "GPU load (median)", _f(gpu, "%", 0))])]
        if gpu < 80 and core is not None and core >= 90:
            return [self._diag(ctx, "bottleneck_cpu", Component.cpu, "info", "likely", 0.7, "bottleneck_cpu", dict(gpu=gpu, core=core),
                               [self._ev(ctx, "gpu.load", "Obciążenie GPU (mediana)", "GPU load (median)", _f(gpu, "%", 0)),
                                self._ev(ctx, "cpu.load_max_core", "Najbardziej obciążony wątek (P90)", "Busiest thread (P90)", _f(core, "%", 0))])]
        return []
