"""Adapter NVIDIA NVML (pakiet `nvidia-ml-py`, import `pynvml`).

Dostarcza dane niedostępne w innych źródłach: przyczyny ograniczania taktowań (thermal/power),
limit mocy. Publiczne NVML nie udostępnia temperatury Hot Spot ani VRAM — te pochodzą z LHM.
"""
from __future__ import annotations

from ..models import Component as C, SensorKind as K
from .base import Inventory, ProbeResult, TelemetryAdapter, reading

SRC = "nvml"

# Stałe z nvml.h (clocksThrottleReasons / clocksEventReasons)
SW_POWER_CAP = 0x0000000000000004
HW_SLOWDOWN = 0x0000000000000008
SW_THERMAL = 0x0000000000000020
HW_THERMAL = 0x0000000000000040
HW_POWER_BRAKE = 0x0000000000000080


class NvmlAdapter(TelemetryAdapter):
    id = "nvml"
    name = "NVIDIA NVML"
    priority = 80

    def __init__(self, nvml_module=None) -> None:
        self._nv = nvml_module
        self._handles: list = []
        self._names: list[str] = []
        self._ok = False

    def probe(self) -> ProbeResult:
        try:
            if self._nv is None:
                import pynvml  # type: ignore[import-not-found]

                self._nv = pynvml
            nv = self._nv
            nv.nvmlInit()
            count = nv.nvmlDeviceGetCount()
            self._handles = [nv.nvmlDeviceGetHandleByIndex(i) for i in range(count)]
            self._names = []
            for h in self._handles:
                n = nv.nvmlDeviceGetName(h)
                self._names.append(n.decode() if isinstance(n, bytes) else str(n))
            self._ok = count > 0
            if not self._ok:
                return ProbeResult(False, "NVML działa, ale nie znaleziono kart NVIDIA")
            return ProbeResult(True, f"{count} GPU: {', '.join(self._names)}")
        except ImportError:
            return ProbeResult(False, "Brak pakietu nvidia-ml-py (pip install thermomind-agent[nvidia])")
        except Exception as e:  # brak sterownika / karty
            return ProbeResult(False, f"NVML niedostępny: {type(e).__name__}")

    def inventory(self) -> Inventory:
        return Inventory(gpu_names=list(self._names))

    def _safe(self, fn, *args):
        try:
            return fn(*args)
        except Exception:
            return None

    def read(self) -> list:
        if not self._ok:
            return []
        nv = self._nv
        out = []
        for i, h in enumerate(self._handles):
            px = "gpu" if i == 0 else f"gpu{i}"
            name = self._names[i]
            temp = self._safe(nv.nvmlDeviceGetTemperature, h, 0)  # NVML_TEMPERATURE_GPU
            out.append(reading(f"{px}.temp", C.gpu, K.temperature, "GPU — temperatura", temp, "°C", SRC, name))
            util = self._safe(nv.nvmlDeviceGetUtilizationRates, h)
            if util is not None:
                out.append(reading(f"{px}.load", C.gpu, K.load, "GPU — obciążenie", util.gpu, "%", SRC, name))
            mem = self._safe(nv.nvmlDeviceGetMemoryInfo, h)
            if mem is not None and mem.total:
                out.append(reading(f"{px}.vram_used", C.gpu, K.data, "VRAM — użyta", mem.used / 1024**3, "GB", SRC, name))
                out.append(reading(f"{px}.vram_total", C.gpu, K.data, "VRAM — całkowita", mem.total / 1024**3, "GB", SRC, name))
                out.append(reading(f"{px}.vram_load", C.gpu, K.load, "VRAM — wykorzystanie", 100 * mem.used / mem.total, "%", SRC, name, "derived"))
            pw = self._safe(nv.nvmlDeviceGetPowerUsage, h)
            if pw is not None:
                out.append(reading(f"{px}.power", C.gpu, K.power, "GPU — pobór mocy", pw / 1000, "W", SRC, name))
            lim = self._safe(nv.nvmlDeviceGetEnforcedPowerLimit, h)
            if lim is not None:
                out.append(reading(f"{px}.power_limit", C.gpu, K.power, "GPU — limit mocy", lim / 1000, "W", SRC, name))
            clk = self._safe(nv.nvmlDeviceGetClockInfo, h, 0)  # NVML_CLOCK_GRAPHICS
            if clk is not None:
                out.append(reading(f"{px}.clock", C.gpu, K.clock, "GPU — taktowanie rdzenia", clk, "MHz", SRC, name))
            mclk = self._safe(nv.nvmlDeviceGetClockInfo, h, 2)  # NVML_CLOCK_MEM
            if mclk is not None:
                out.append(reading(f"{px}.mem_clock", C.gpu, K.clock, "GPU — taktowanie pamięci", mclk, "MHz", SRC, name))
            fan = self._safe(nv.nvmlDeviceGetFanSpeed, h)
            if fan is not None:
                out.append(reading(f"{px}.fan", C.gpu, K.load, "GPU — wentylator", fan, "%", SRC, name))
            reasons = self._safe(nv.nvmlDeviceGetCurrentClocksThrottleReasons, h)
            if reasons is not None:
                thermal = bool(reasons & (SW_THERMAL | HW_THERMAL | HW_SLOWDOWN))
                power = bool(reasons & (SW_POWER_CAP | HW_POWER_BRAKE))
                out.append(reading(f"{px}.throttle_thermal", C.gpu, K.flag, "GPU — ograniczenie termiczne", float(thermal), "bool", SRC, name))
                out.append(reading(f"{px}.throttle_power", C.gpu, K.flag, "GPU — ograniczenie limitem mocy", float(power), "bool", SRC, name))
        return out

    def close(self) -> None:
        if self._ok and self._nv is not None:
            try:
                self._nv.nvmlShutdown()
            except Exception:
                pass
