from __future__ import annotations

from collections import namedtuple
from types import SimpleNamespace

import pytest

from thermomind_agent.hardware import build_adapters
from thermomind_agent.hardware.base import ProbeResult, TelemetryAdapter, reading
from thermomind_agent.hardware.demo_adapter import DemoAdapter
from thermomind_agent.hardware.engine import HardwareEngine
from thermomind_agent.hardware.lhm_adapter import map_lhm, parse_data_json, parse_value
from thermomind_agent.hardware.nvml_adapter import HW_THERMAL, SW_POWER_CAP, NvmlAdapter
from thermomind_agent.hardware.psutil_adapter import map_hwmon_temperatures
from thermomind_agent.hardware.smart_adapter import SmartAdapter, parse_smartctl
from thermomind_agent.config import Settings
from thermomind_agent.models import Component, SensorKind

from .conftest import fixture_json


@pytest.mark.parametrize("raw,expected", [("45,0 °C", 45.0), ("1 234 RPM", 1234.0), ("1,234.5 MHz", 1234.5), ("12.096 V", 12.096),
                                          ("", None), (None, None), (7, 7.0), ("-", None)])
def test_parse_value_locales(raw, expected):
    assert parse_value(raw) == expected


def test_lhm_mapping_from_data_json():
    readings, inv = map_lhm(parse_data_json(fixture_json("lhm_data.json")))
    r = {x.id: x for x in readings}
    assert r["cpu.temp"].value == 71.3
    assert r["cpu.load"].value == 35.2 and r["cpu.load_max_core"].value == 88.0
    assert r["cpu.clock"].value == pytest.approx(4900.0) and r["cpu.clock"].quality == "derived"
    assert r["cpu.power"].value == 64.7 and r["cpu.voltage"].value == 1.1
    assert r["gpu.temp"].value == 66.0 and r["gpu.hotspot"].value == 78.5 and r["gpu.vram_temp"].value == 72.0
    assert r["gpu.vram_used"].value == pytest.approx(7.2, abs=0.01) and r["gpu.vram_total"].value == 12.0
    assert r["gpu.vram_load"].value == pytest.approx(60.0, abs=0.1)
    assert r["mem.used"].value == 15.8 and r["mem.total"].value == pytest.approx(32.0)
    assert r["fan.cpu_fan"].value == 1234.0
    assert r["mb.vrm_mos.temp"].value == 52.0 and r["mb.12v.voltage"].value == 12.096
    assert "mb.voltage_7.voltage" not in r  # nieopisane napięcia SuperIO są pomijane
    key = next(k for k in inv.storage)
    assert r[f"storage.{key}.temp"].value == 44.0 and inv.storage_types[key] == "nvme"
    assert inv.cpu_name == "AMD Ryzen 7 7800X3D" and inv.gpu_names == ["NVIDIA GeForce RTX 4070"]
    assert all(x.source == "lhm" for x in readings)


def test_hwmon_mapping():
    T = namedtuple("T", "label current high critical")
    temps = {"coretemp": [T("Package id 0", 55.0, 80, 100), T("Core 0", 50.0, 80, 100)],
             "nvme": [T("Composite", 39.9, 80, 85)], "amdgpu": [T("edge", 60, None, None), T("junction", 70, None, None)],
             "acpitz": [T("", 27.8, None, None)]}
    r = {x.id: x.value for x in map_hwmon_temperatures(temps, "cpu")}
    assert r == {"cpu.temp": 55.0, "storage.nvme0.temp": 39.9, "gpu.temp": 60, "gpu.hotspot": 70, "mb.acpitz_temp1.temp": 27.8}


class FakeNvml:
    def __init__(self, reasons=HW_THERMAL | SW_POWER_CAP):
        self.reasons = reasons

    def nvmlInit(self): pass
    def nvmlShutdown(self): pass
    def nvmlDeviceGetCount(self): return 1
    def nvmlDeviceGetHandleByIndex(self, i): return "h0"
    def nvmlDeviceGetName(self, h): return b"NVIDIA GeForce RTX 4080"
    def nvmlDeviceGetTemperature(self, h, s): return 74
    def nvmlDeviceGetUtilizationRates(self, h): return SimpleNamespace(gpu=98, memory=40)
    def nvmlDeviceGetMemoryInfo(self, h): return SimpleNamespace(total=16 * 1024**3, used=8 * 1024**3, free=8 * 1024**3)
    def nvmlDeviceGetPowerUsage(self, h): return 280_000
    def nvmlDeviceGetEnforcedPowerLimit(self, h): return 320_000
    def nvmlDeviceGetClockInfo(self, h, t): return 2610 if t == 0 else 11200
    def nvmlDeviceGetFanSpeed(self, h): raise RuntimeError("not supported")
    def nvmlDeviceGetCurrentClocksThrottleReasons(self, h): return self.reasons


def test_nvml_adapter_reads_and_flags():
    a = NvmlAdapter(FakeNvml())
    assert a.probe().available
    r = {x.id: x.value for x in a.read()}
    assert r["gpu.temp"] == 74 and r["gpu.load"] == 98 and r["gpu.power"] == 280 and r["gpu.power_limit"] == 320
    assert r["gpu.vram_load"] == 50 and r["gpu.throttle_thermal"] == 1.0 and r["gpu.throttle_power"] == 1.0
    assert "gpu.fan" not in r  # niewspierany odczyt = brak, a nie zero
    assert a.inventory().gpu_names == ["NVIDIA GeForce RTX 4080"]


def test_nvml_missing_module_is_unavailable():
    class Broken:
        def nvmlInit(self):
            raise OSError("no driver")
    assert NvmlAdapter(Broken()).probe().available is False


def test_smart_parse_nvme_and_ata():
    n = parse_smartctl(fixture_json("smart_nvme.json"))
    assert (n.type, n.passed, n.temperature, n.percentage_used, n.media_errors, n.power_on_hours) == ("nvme", True, 44, 3, 0, 2210)
    assert "serial" not in str(n.to_dict()).lower()
    a = parse_smartctl(fixture_json("smart_ata_bad.json"))
    assert (a.type, a.reallocated, a.pending, a.uncorrectable, a.crc_errors, a.temperature) == ("hdd", 24, 2, 0, 3, 34)


def test_smart_adapter_with_runner():
    calls = []

    def runner(args):
        calls.append(args)
        if args[0] == "--scan-open":
            return {"devices": [{"name": "/dev/nvme0", "type": "nvme"}, {"name": "/dev/sda", "type": "sat"}]}
        return fixture_json("smart_nvme.json") if "/dev/nvme0" in args else fixture_json("smart_ata_bad.json")

    a = SmartAdapter(binary="smartctl", runner=runner)
    assert a.probe().available
    ids = {x.id for x in a.read()}
    assert "storage.samsung_ssd_990_pro_2tb.temp" in ids and len(a.devices) == 2
    assert ["-a", "--json", "-d", "nvme", "/dev/nvme0"] in calls


class Fixed(TelemetryAdapter):
    def __init__(self, id_, prio, values, fail=False, min_interval=0.0):
        self.id, self.name, self.priority, self._v, self.fail, self.min_interval, self.calls = id_, id_, prio, values, fail, min_interval, 0

    def probe(self):
        return ProbeResult(True, "ok")

    def read(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return [reading(k, Component.cpu, SensorKind.temperature, k, v, "°C", self.id) for k, v in self._v.items()]


async def test_engine_merges_by_priority_and_keeps_values_over_none():
    low = Fixed("low", 10, {"cpu.temp": 50.0, "cpu.load": 10.0, "x": 1.0})
    high = Fixed("high", 90, {"cpu.temp": 60.0, "cpu.load": None})
    e = HardwareEngine([low, high])
    await e.probe_all()
    r = {x.id: (x.value, x.source) for x in await e.sample()}
    assert r["cpu.temp"] == (60.0, "high") and r["cpu.load"] == (10.0, "low") and r["x"] == (1.0, "low")


async def test_engine_disables_failing_adapter_and_caches_slow():
    bad = Fixed("bad", 50, {}, fail=True)
    slow = Fixed("slow", 50, {"s": 1.0}, min_interval=600)
    e = HardwareEngine([bad, slow])
    await e.probe_all()
    for _ in range(3):
        out = await e.sample()
    st = {s.id: s for s in e.statuses()}
    assert st["bad"].available is False and "boom" in (st["bad"].last_error or "")
    assert slow.calls == 1 and [x.id for x in out] == ["s"]


def test_live_mode_never_contains_demo_adapter():
    s = Settings(smart_enabled=False)
    live = build_adapters("live", s)
    assert not any(isinstance(a, DemoAdapter) for a in live)
    demo = build_adapters("demo", s)
    assert len(demo) == 1 and isinstance(demo[0], DemoAdapter)


def test_demo_readings_are_marked_demo():
    d = DemoAdapter()
    assert all(r.source == "demo" for r in d.read())
