"""Adapter bazowy oparty o psutil (Windows/Linux/macOS).

Zapewnia obciążenie CPU, pamięć RAM, czas pracy i baterię na każdej platformie. Na Linuksie
dodatkowo temperatury i wentylatory z hwmon. Na Windows psutil NIE udostępnia temperatur —
te dostarcza adapter LibreHardwareMonitor. Taktowanie CPU z psutil na Windows to wartość
nominalna (oznaczana `quality="nominal"`), a nie bieżące taktowanie rdzeni.
"""
from __future__ import annotations

import platform
import sys
import time

import psutil

from ..models import Component as C, SensorKind as K
from .base import Inventory, ProbeResult, TelemetryAdapter, reading, slug

SRC = "psutil"


def _cpu_name() -> str | None:
    try:
        if sys.platform == "win32":
            import winreg  # type: ignore[import-not-found]

            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        if sys.platform.startswith("linux"):
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return platform.processor() or None


class PsutilAdapter(TelemetryAdapter):
    id = "psutil"
    name = "System (psutil)"
    priority = 10

    def __init__(self) -> None:
        self._cpu_name = _cpu_name()
        psutil.cpu_percent(interval=None)  # pierwsze wywołanie inicjalizuje licznik
        psutil.cpu_percent(interval=None, percpu=True)

    def probe(self) -> ProbeResult:
        temps = "z temperaturami (hwmon)" if hasattr(psutil, "sensors_temperatures") and sys.platform.startswith("linux") else "bez temperatur"
        return ProbeResult(True, f"psutil {psutil.__version__}, {platform.system()} — {temps}")

    def inventory(self) -> Inventory:
        vm = psutil.virtual_memory()
        return Inventory(
            cpu_name=self._cpu_name,
            ram_total_gb=round(vm.total / 1024**3, 1),
            os=f"{platform.system()} {platform.release()}",
        )

    def read(self) -> list:
        out = []
        cpu = self._cpu_name
        out.append(reading("cpu.load", C.cpu, K.load, "CPU — obciążenie", psutil.cpu_percent(interval=None), "%", SRC, cpu))
        per_core = psutil.cpu_percent(interval=None, percpu=True)
        if per_core:
            out.append(reading("cpu.load_max_core", C.cpu, K.load, "CPU — najbardziej obciążony wątek", max(per_core), "%", SRC, cpu))
        try:
            freq = psutil.cpu_freq()
        except Exception:
            freq = None
        if freq and freq.current:
            q = "nominal" if sys.platform == "win32" else "measured"
            out.append(reading("cpu.clock", C.cpu, K.clock, "CPU — taktowanie", freq.current, "MHz", SRC, cpu, q))

        vm = psutil.virtual_memory()
        out.append(reading("mem.used", C.memory, K.data, "RAM — użyte", (vm.total - vm.available) / 1024**3, "GB", SRC))
        out.append(reading("mem.total", C.memory, K.data, "RAM — całkowita", vm.total / 1024**3, "GB", SRC))
        out.append(reading("mem.load", C.memory, K.load, "RAM — wykorzystanie", vm.percent, "%", SRC))
        out.append(reading("system.uptime", C.system, K.time, "Czas pracy systemu", time.time() - psutil.boot_time(), "s", SRC))

        try:
            bat = psutil.sensors_battery()
        except Exception:
            bat = None
        if bat is not None:
            out.append(reading("battery.level", C.battery, K.level, "Bateria — poziom", bat.percent, "%", SRC))
            out.append(reading("battery.plugged", C.battery, K.flag, "Zasilanie sieciowe", 1.0 if bat.power_plugged else 0.0, "bool", SRC))

        out.extend(self._linux_sensors())
        return out

    def _linux_sensors(self) -> list:
        out: list = []
        if not hasattr(psutil, "sensors_temperatures"):
            return out
        try:
            temps = psutil.sensors_temperatures() or {}
        except Exception:
            temps = {}
        out.extend(map_hwmon_temperatures(temps, self._cpu_name))
        if hasattr(psutil, "sensors_fans"):
            try:
                fans = psutil.sensors_fans() or {}
            except Exception:
                fans = {}
            for chip, entries in fans.items():
                for i, f in enumerate(entries):
                    label = f.label or f"fan{i + 1}"
                    out.append(reading(f"fan.{slug(chip)}_{slug(label)}", C.fan, K.fan, f"Wentylator {label} ({chip})", f.current, "RPM", SRC, chip))
        return out


def map_hwmon_temperatures(temps: dict, cpu_name: str | None = None) -> list:
    """Mapuje wynik psutil.sensors_temperatures() (Linux hwmon) na kanoniczne identyfikatory."""
    out = []
    nvme_i = 0
    for chip, entries in temps.items():
        chip_l = chip.lower()
        if chip_l == "coretemp":
            pkg = next((e for e in entries if (e.label or "").lower().startswith("package")), None)
            if pkg:
                out.append(reading("cpu.temp", C.cpu, K.temperature, "CPU — temperatura (Package)", pkg.current, "°C", SRC, cpu_name))
        elif chip_l in ("k10temp", "zenpower"):
            by = {(e.label or "").lower(): e for e in entries}
            e = by.get("tdie") or by.get("tctl") or (entries[0] if entries else None)
            if e:
                out.append(reading("cpu.temp", C.cpu, K.temperature, f"CPU — temperatura ({e.label or 'Tctl'})", e.current, "°C", SRC, cpu_name))
        elif chip_l == "nvme":
            comp = next((e for e in entries if (e.label or "").lower() == "composite"), entries[0] if entries else None)
            if comp:
                out.append(reading(f"storage.nvme{nvme_i}.temp", C.storage, K.temperature, f"NVMe {nvme_i} — temperatura", comp.current, "°C", SRC, f"nvme{nvme_i}"))
                nvme_i += 1
        elif chip_l == "amdgpu":
            names = {"edge": ("gpu.temp", "GPU — temperatura"), "junction": ("gpu.hotspot", "GPU — Hot Spot"), "mem": ("gpu.vram_temp", "GPU — VRAM")}
            for e in entries:
                key = (e.label or "").lower()
                if key in names:
                    mid, lab = names[key]
                    out.append(reading(mid, C.gpu, K.temperature, lab, e.current, "°C", SRC, "amdgpu"))
        elif chip_l in ("drivetemp",):
            for i, e in enumerate(entries):
                out.append(reading(f"storage.sata{i}.temp", C.storage, K.temperature, f"Dysk SATA {i} — temperatura", e.current, "°C", SRC))
        else:
            for i, e in enumerate(entries):
                label = e.label or f"temp{i + 1}"
                out.append(reading(f"mb.{slug(chip)}_{slug(label)}.temp", C.motherboard, K.temperature, f"{chip} {label}", e.current, "°C", SRC, chip))
    return out
