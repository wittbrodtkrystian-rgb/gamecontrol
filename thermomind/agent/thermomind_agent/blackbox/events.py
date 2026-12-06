"""Wykrywanie zdarzeń w strumieniu próbek (oś czasu Black Box). Detektor jest stanowy i tani obliczeniowo."""
from __future__ import annotations

import re
from collections import deque

from ..core.stats import median
from ..hardware.base import Inventory
from ..doctor.thresholds import cpu_limits, gpu_limits, storage_limits

T = {
    "pl": {"warn": "{label}: przekroczono próg ostrzegawczy ({v:.0f} °C ≥ {thr:.0f} °C)",
           "crit": "{label}: przekroczono próg krytyczny ({v:.0f} °C ≥ {thr:.0f} °C)",
           "normal": "{label}: temperatura wróciła do normy ({v:.0f} °C)",
           "thr_start": "GPU: rozpoczęto ograniczanie termiczne (flaga sterownika)",
           "thr_end": "GPU: zakończono ograniczanie termiczne",
           "fps_drop": "Spadek FPS: {v:.0f} FPS (wcześniej ~{ref:.0f} FPS)",
           "ram": "RAM: wykorzystanie {v:.0f}%",
           "fan": "{label}: wentylator zatrzymał się (wcześniej {ref:.0f} RPM)"},
    "en": {"warn": "{label}: warning threshold exceeded ({v:.0f} °C ≥ {thr:.0f} °C)",
           "crit": "{label}: critical threshold exceeded ({v:.0f} °C ≥ {thr:.0f} °C)",
           "normal": "{label}: temperature back to normal ({v:.0f} °C)",
           "thr_start": "GPU: thermal throttling started (driver flag)",
           "thr_end": "GPU: thermal throttling ended",
           "fps_drop": "FPS drop: {v:.0f} FPS (previously ~{ref:.0f} FPS)",
           "ram": "RAM: usage {v:.0f}%",
           "fan": "{label}: fan stopped (previously {ref:.0f} RPM)"},
}


class EventDetector:
    def __init__(self) -> None:
        self._temp_level: dict[str, int] = {}
        self._flag: dict[str, tuple[int, int]] = {}  # metric -> (state, consecutive)
        self._fps: deque = deque(maxlen=30)
        self._fps_low = 0
        self._fps_alerted = False
        self._ram_alert = False
        self._fan_max: dict[str, float] = {}
        self._fan_stopped: set[str] = set()

    def _limits(self, metric: str, inv: Inventory):
        if metric == "cpu.temp":
            return cpu_limits(inv.cpu_name)
        gl = gpu_limits(inv.gpu_names[0] if inv.gpu_names else None)
        if metric == "gpu.temp":
            return gl.core
        if metric == "gpu.hotspot":
            return gl.hotspot
        if metric == "gpu.vram_temp":
            return gl.vram
        m = re.match(r"^storage\.(.+)\.temp$", metric)
        if m:
            return storage_limits(inv.storage_types.get(m.group(1)))
        return None

    def process(self, ts: float, values: dict[str, float], inv: Inventory, labels: dict[str, str], lang: str = "pl") -> list[dict]:
        tr = T.get(lang, T["pl"])
        ev: list[dict] = []

        def add(type_: str, sev: str, comp: str, title: str, metric: str | None = None, value: float | None = None, **data) -> None:
            ev.append(dict(ts=ts, type=type_, severity=sev, component=comp, title=title, metric=metric, value=value, data=data))

        for metric, v in values.items():
            if not metric.endswith("temp") and metric != "gpu.hotspot":
                continue
            lim = self._limits(metric, inv)
            if lim is None:
                continue
            lvl = 2 if v >= lim.critical else 1 if v >= lim.warn else 0
            prev = self._temp_level.get(metric, 0)
            label = labels.get(metric, metric)
            comp = metric.split(".")[0].replace("storage", "storage")
            if lvl > prev:
                key, thr = ("crit", lim.critical) if lvl == 2 else ("warn", lim.warn)
                add("temp_critical" if lvl == 2 else "temp_warning", "critical" if lvl == 2 else "warning", comp,
                    tr[key].format(label=label, v=v, thr=thr), metric, v)
                self._temp_level[metric] = lvl
            elif lvl < prev and v < (lim.warn if prev == 1 else lim.critical) - 3:
                if lvl == 0:
                    add("temp_normal", "info", comp, tr["normal"].format(label=label, v=v), metric, v)
                self._temp_level[metric] = lvl

        for metric in ("gpu.throttle_thermal",):
            if metric not in values:
                continue
            cur = 1 if values[metric] >= 0.5 else 0
            state, cnt = self._flag.get(metric, (0, 0))
            if cur != state:
                cnt += 1
                if cnt >= 2:
                    add("throttle_start" if cur else "throttle_end", "warning" if cur else "info", "gpu",
                        tr["thr_start"] if cur else tr["thr_end"], metric, float(cur))
                    state, cnt = cur, 0
            else:
                cnt = 0
            self._flag[metric] = (state, cnt)

        fps = values.get("game.fps")
        if fps is not None:
            ref = median(list(self._fps)) if len(self._fps) >= 10 else None
            if ref and fps < 0.5 * ref:
                self._fps_low += 1
                if self._fps_low >= 2 and not self._fps_alerted:
                    add("fps_drop", "warning", "game", tr["fps_drop"].format(v=fps, ref=ref), "game.fps", fps, reference=ref)
                    self._fps_alerted = True
            else:
                self._fps_low = 0
                if ref and fps >= 0.8 * ref:
                    self._fps_alerted = False
                self._fps.append(fps)
        else:
            self._fps.clear()
            self._fps_low = 0
            self._fps_alerted = False

        ram = values.get("mem.load")
        if ram is not None:
            if ram >= 95 and not self._ram_alert:
                add("ram_critical", "warning", "memory", tr["ram"].format(v=ram), "mem.load", ram)
                self._ram_alert = True
            elif ram < 90:
                self._ram_alert = False

        for metric, v in values.items():
            if not (metric.startswith("fan.") or metric == "gpu.fan_rpm"):
                continue
            mx = max(self._fan_max.get(metric, 0.0), v)
            self._fan_max[metric] = mx
            if v <= 50 and mx > 300 and metric not in self._fan_stopped:
                add("fan_stop", "warning", "fan", tr["fan"].format(label=labels.get(metric, metric), ref=mx), metric, v)
                self._fan_stopped.add(metric)
            elif v > 300 and metric in self._fan_stopped:
                self._fan_stopped.discard(metric)
        return ev
