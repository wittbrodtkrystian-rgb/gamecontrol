"""Adapter DEMONSTRACYJNY — syntetyczne dane wyłącznie w trybie `--demo`.

Ten adapter NIGDY nie jest rejestrowany w trybie rzeczywistego monitorowania (patrz
`hardware.build_adapters`). Każdy odczyt ma `source="demo"`, a interfejs pokazuje stały
znacznik DEMO. Dane trafiają do osobnej bazy (`thermomind-demo.db`).
"""
from __future__ import annotations

import math
import random
import threading
import time
from dataclasses import dataclass

from ..models import Component as C, SensorKind as K
from .base import Inventory, ProbeResult, TelemetryAdapter, reading
from .smart_adapter import SmartDevice

SRC = "demo"
CPU = "AMD Ryzen 7 7800X3D (DEMO)"
GPU = "NVIDIA GeForce RTX 4070 (DEMO)"


@dataclass(frozen=True)
class Scenario:
    id: str
    title_pl: str
    title_en: str
    description_pl: str
    description_en: str
    game: str | None
    expected: tuple[str, ...]  # reguły AI Doctor, które scenariusz ma wywołać


SCENARIOS: dict[str, Scenario] = {s.id: s for s in (
    Scenario("idle", "Spoczynek", "Idle", "Pulpit, brak obciążenia.", "Desktop, no load.", None, ()),
    Scenario("gaming_stable", "Stabilna rozgrywka", "Stable gameplay",
             "Gra ograniczona przez GPU, równy frametime.", "GPU-bound game with even frametimes.",
             "Demo: Scena testowa", ("bottleneck_gpu",)),
    Scenario("gaming_stutter", "Mikroprzycięcia + brak VRAM", "Stutter + VRAM shortage",
             "Okresowe skoki frametime przy zapełnionej pamięci VRAM.", "Periodic frametime spikes with saturated VRAM.",
             "Demo: Otwarty świat", ("frametime_spikes", "vram_pressure")),
    Scenario("cpu_bottleneck", "Wąskie gardło CPU", "CPU bottleneck",
             "Jeden wątek CPU na 100%, GPU niedociążone.", "One CPU thread pegged, GPU underutilised.",
             "Demo: Strategia RTS", ("bottleneck_cpu",)),
    Scenario("gpu_thermal", "Przegrzewanie GPU", "GPU overheating",
             "Rosnąca temperatura GPU, flaga thermal throttling, spadek taktowań.",
             "Rising GPU temperature, thermal throttle flag, clock drop.",
             "Demo: Benchmark RT", ("gpu_overheat", "gpu_thermal_throttle", "hotspot_delta")),
    Scenario("cooling_failure", "Awaria wentylatora CPU", "CPU fan failure",
             "Wentylator CPU zatrzymuje się, temperatura rośnie do granicy.",
             "CPU fan stops, temperature climbs to the limit.",
             None, ("fan_stopped", "cpu_overheat", "cpu_thermal_throttle")),
    Scenario("ram_pressure", "Brak pamięci RAM", "RAM shortage",
             "Zużycie RAM stale rośnie (podejrzenie wycieku).", "RAM usage keeps climbing (suspected leak).",
             None, ("ram_pressure", "memory_leak")),
)}


class DemoAdapter(TelemetryAdapter):
    id = "demo"
    name = "Dane demonstracyjne"
    priority = 100

    def __init__(self, seed: int = 7, clock=time.monotonic) -> None:
        self._rng = random.Random(seed)
        self._clock = clock
        self._lock = threading.Lock()
        self._scenario = SCENARIOS["idle"]
        self._t0 = clock()
        self._last = clock()
        self._frames: list[float] = []
        self._frame_debt = 0.0
        self._boot = time.time() - 3 * 3600
        self.smart_devices = [
            SmartDevice("demo_nvme", "Demo NVMe 1TB", "nvme", True, 41, 5210, 4, 100, 10, 0, 0, unsafe_shutdowns=12, error_log_entries=0),
            SmartDevice("demo_hdd", "Demo HDD 2TB", "hdd", True, 36, 31877, reallocated=8, pending=0, uncorrectable=0, crc_errors=0),
        ]

    # --- sterowanie scenariuszem -------------------------------------------------------
    @property
    def scenario(self) -> Scenario:
        return self._scenario

    def set_scenario(self, scenario_id: str) -> Scenario:
        if scenario_id not in SCENARIOS:
            raise KeyError(scenario_id)
        with self._lock:
            self._scenario = SCENARIOS[scenario_id]
            self._t0 = self._clock()
            self._frames.clear()
            self._frame_debt = 0.0
        return self._scenario

    def drain_frames(self) -> list[float]:
        with self._lock:
            f, self._frames = self._frames, []
        return f

    # --- kontrakt adaptera -------------------------------------------------------------
    def probe(self) -> ProbeResult:
        return ProbeResult(True, "TRYB DEMO — dane syntetyczne")

    def inventory(self) -> Inventory:
        return Inventory(cpu_name=CPU, gpu_names=[GPU], ram_total_gb=32.0, os="DEMO",
                         storage={"demo_nvme": "Demo NVMe 1TB", "demo_hdd": "Demo HDD 2TB"},
                         storage_types={"demo_nvme": "nvme", "demo_hdd": "hdd"})

    def _n(self, sigma: float) -> float:
        return self._rng.gauss(0, sigma)

    def read(self) -> list:
        with self._lock:
            now = self._clock()
            dt = max(0.05, min(5.0, now - self._last))
            self._last = now
            t = now - self._t0
            v = self._values(self._scenario.id, t)
            if v.get("fps"):
                self._gen_frames(self._scenario.id, v["fps"], dt, t)
        r = []
        add = r.append
        add(reading("cpu.temp", C.cpu, K.temperature, "CPU — temperatura", v["cpu_t"], "°C", SRC, CPU))
        add(reading("cpu.load", C.cpu, K.load, "CPU — obciążenie", v["cpu_l"], "%", SRC, CPU))
        add(reading("cpu.load_max_core", C.cpu, K.load, "CPU — najbardziej obciążony wątek", v["cpu_lmax"], "%", SRC, CPU))
        add(reading("cpu.clock", C.cpu, K.clock, "CPU — taktowanie (średnie)", v["cpu_clk"], "MHz", SRC, CPU))
        add(reading("cpu.power", C.cpu, K.power, "CPU — pobór mocy", v["cpu_p"], "W", SRC, CPU))
        add(reading("cpu.voltage", C.cpu, K.voltage, "CPU — napięcie rdzenia", 0.95 + v["cpu_l"] / 400 + self._n(0.005), "V", SRC, CPU))
        add(reading("gpu.temp", C.gpu, K.temperature, "GPU — temperatura", v["gpu_t"], "°C", SRC, GPU))
        add(reading("gpu.hotspot", C.gpu, K.temperature, "GPU — Hot Spot", v["gpu_hs"], "°C", SRC, GPU))
        add(reading("gpu.vram_temp", C.gpu, K.temperature, "GPU — temperatura VRAM", v["gpu_t"] + 6 + self._n(0.4), "°C", SRC, GPU))
        add(reading("gpu.load", C.gpu, K.load, "GPU — obciążenie", v["gpu_l"], "%", SRC, GPU))
        add(reading("gpu.clock", C.gpu, K.clock, "GPU — taktowanie rdzenia", v["gpu_clk"], "MHz", SRC, GPU))
        add(reading("gpu.mem_clock", C.gpu, K.clock, "GPU — taktowanie pamięci", 10501 if v["gpu_l"] > 20 else 405, "MHz", SRC, GPU))
        add(reading("gpu.power", C.gpu, K.power, "GPU — pobór mocy", v["gpu_p"], "W", SRC, GPU))
        add(reading("gpu.power_limit", C.gpu, K.power, "GPU — limit mocy", 200, "W", SRC, GPU))
        add(reading("gpu.voltage", C.gpu, K.voltage, "GPU — napięcie", 0.75 + v["gpu_l"] / 400, "V", SRC, GPU))
        add(reading("gpu.fan", C.gpu, K.load, "GPU — wentylator", v["gpu_fan"], "%", SRC, GPU))
        add(reading("gpu.vram_used", C.gpu, K.data, "VRAM — użyta", v["vram"], "GB", SRC, GPU))
        add(reading("gpu.vram_total", C.gpu, K.data, "VRAM — całkowita", 12.0, "GB", SRC, GPU))
        add(reading("gpu.vram_load", C.gpu, K.load, "VRAM — wykorzystanie", 100 * v["vram"] / 12.0, "%", SRC, GPU, "derived"))
        add(reading("gpu.throttle_thermal", C.gpu, K.flag, "GPU — ograniczenie termiczne", v["thr_t"], "bool", SRC, GPU))
        add(reading("gpu.throttle_power", C.gpu, K.flag, "GPU — ograniczenie limitem mocy", v["thr_p"], "bool", SRC, GPU))
        add(reading("mem.used", C.memory, K.data, "RAM — użyte", v["ram"], "GB", SRC))
        add(reading("mem.total", C.memory, K.data, "RAM — całkowita", 32.0, "GB", SRC))
        add(reading("mem.load", C.memory, K.load, "RAM — wykorzystanie", 100 * v["ram"] / 32.0, "%", SRC))
        add(reading("storage.demo_nvme.temp", C.storage, K.temperature, "Demo NVMe 1TB — temperatura", 41 + v["cpu_l"] / 10 + self._n(0.3), "°C", SRC, "Demo NVMe 1TB"))
        add(reading("storage.demo_hdd.temp", C.storage, K.temperature, "Demo HDD 2TB — temperatura", 36 + self._n(0.2), "°C", SRC, "Demo HDD 2TB"))
        add(reading("mb.system.temp", C.motherboard, K.temperature, "Płyta — System", 34 + v["cpu_l"] / 12 + self._n(0.3), "°C", SRC, "Demo B650"))
        add(reading("mb.vrm.temp", C.motherboard, K.temperature, "Płyta — VRM MOS", 40 + v["cpu_p"] / 5 + self._n(0.4), "°C", SRC, "Demo B650"))
        add(reading("mb.chipset.temp", C.motherboard, K.temperature, "Płyta — Chipset", 48 + self._n(0.3), "°C", SRC, "Demo B650"))
        add(reading("mb.12v.voltage", C.motherboard, K.voltage, "Napięcie — +12V", 12.096 + self._n(0.01), "V", SRC, "Demo B650"))
        add(reading("fan.cpu_fan", C.fan, K.fan, "Wentylator — CPU", v["cpu_fan"], "RPM", SRC, "Demo B650"))
        add(reading("fan.system_fan_1", C.fan, K.fan, "Wentylator — Przód", 820 + v["cpu_l"] * 4 + self._n(8), "RPM", SRC, "Demo B650"))
        add(reading("fan.system_fan_2", C.fan, K.fan, "Wentylator — Tył", 760 + v["cpu_l"] * 4 + self._n(8), "RPM", SRC, "Demo B650"))
        add(reading("system.uptime", C.system, K.time, "Czas pracy systemu", time.time() - self._boot, "s", SRC))
        return r

    # --- generatory ------------------------------------------------------------------
    def _values(self, sid: str, t: float) -> dict:
        n = self._n
        wobble = math.sin(t / 7)
        v = dict(cpu_l=5 + abs(n(2)), cpu_lmax=18 + abs(n(6)), cpu_t=44 + wobble + n(0.3), cpu_clk=4950 + n(40), cpu_p=28 + n(1.5),
                 cpu_fan=640 + n(10), gpu_l=3 + abs(n(1)), gpu_t=39 + n(0.3), gpu_hs=48 + n(0.4), gpu_clk=210 + n(5),
                 gpu_p=14 + n(0.8), gpu_fan=0.0, vram=1.4 + n(0.02), ram=11.2 + n(0.05), thr_t=0.0, thr_p=0.0, fps=None)
        if sid in ("gaming_stable", "gaming_stutter", "cpu_bottleneck", "gpu_thermal"):
            v.update(cpu_l=34 + n(3), cpu_lmax=72 + n(5), cpu_t=68 + 2 * wobble + n(0.4), cpu_clk=4850 + n(30), cpu_p=72 + n(3),
                     cpu_fan=1250 + n(15), gpu_l=97 + n(1), gpu_t=69 + wobble + n(0.3), gpu_hs=81 + n(0.5), gpu_clk=2715 + n(12),
                     gpu_p=196 + n(3), gpu_fan=52 + n(1), vram=7.2 + n(0.05), ram=15.8 + n(0.05), thr_p=1.0 if self._rng.random() < 0.6 else 0.0,
                     fps=142 + 4 * wobble + n(1.5))
        if sid == "gaming_stutter":
            v.update(vram=11.7 + n(0.03), fps=96 + 6 * wobble + n(2), ram=21.4 + n(0.1))
        if sid == "cpu_bottleneck":
            v.update(cpu_l=58 + n(3), cpu_lmax=99 + min(0, n(1)), gpu_l=61 + n(4), gpu_p=120 + n(5), gpu_clk=2600 + n(30),
                     thr_p=0.0, fps=88 + 9 * wobble + n(3), cpu_t=78 + n(0.5), cpu_p=88 + n(3))
        if sid == "gpu_thermal":
            ramp = min(1.0, t / 90)
            gt = 70 + 18 * ramp + n(0.3)
            throttling = gt > 86
            v.update(gpu_t=gt, gpu_hs=gt + 22 + 8 * ramp + n(0.4), gpu_fan=55 + 45 * ramp, thr_t=1.0 if throttling else 0.0,
                     gpu_clk=2715 - (480 if throttling else 0) - 60 * ramp + n(15), gpu_p=196 - (40 if throttling else 0) + n(3),
                     fps=142 - (30 if throttling else 0) + n(2), thr_p=0.0 if throttling else v["thr_p"])
        if sid == "cooling_failure":
            stopped = t > 15
            heat = min(1.0, max(0.0, (t - 15) / 60))
            ct = 64 + 25 * heat + n(0.4)
            v.update(cpu_l=72 + n(4), cpu_lmax=96 + min(0, n(2)), cpu_fan=0.0 if stopped else 1380 + n(15), cpu_t=ct,
                     cpu_clk=4800 - (650 * (ct - 85) / 4 if ct > 85 else 0) + n(30), cpu_p=95 + n(3) - (20 if ct > 87 else 0))
        if sid == "ram_pressure":
            v.update(ram=min(31.6, 28 + t * 0.006) + n(0.02), cpu_l=22 + n(3), cpu_lmax=55 + n(6))
        for k in ("cpu_l", "cpu_lmax", "gpu_l"):
            v[k] = max(0.0, min(100.0, v[k]))
        return v

    def _gen_frames(self, sid: str, fps: float, dt: float, t: float) -> None:
        base = 1000.0 / max(1.0, fps)
        self._frame_debt += dt * 1000.0
        while self._frame_debt > 0:
            ft = base * (1 + self._rng.gauss(0, 0.04))
            if sid == "gaming_stutter" and self._rng.random() < 0.012:
                ft = self._rng.uniform(45, 120)
            elif sid == "cpu_bottleneck" and self._rng.random() < 0.02:
                ft = base * self._rng.uniform(1.6, 2.4)
            ft = max(1.0, ft)
            self._frames.append(ft)
            self._frame_debt -= ft
        if len(self._frames) > 20000:
            del self._frames[:-20000]
