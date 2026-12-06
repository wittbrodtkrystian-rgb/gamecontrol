from __future__ import annotations

import random

import pytest

from thermomind_agent.doctor.engine import Context, Doctor
from thermomind_agent.doctor.thresholds import cpu_limits, gpu_limits
from thermomind_agent.hardware.base import Inventory
from thermomind_agent.hardware.demo_adapter import SCENARIOS, DemoAdapter
from thermomind_agent.hardware.smart_adapter import SmartDevice

from .conftest import make_window

INTEL = Inventory(cpu_name="Intel(R) Core(TM) i7-13700K", gpu_names=["NVIDIA GeForce RTX 4070"])
RYZEN7K = Inventory(cpu_name="AMD Ryzen 9 7950X 16-Core Processor", gpu_names=["NVIDIA GeForce RTX 4090"])


def rules(report):
    return {d.rule for d in report.diagnoses}


def run(window, inv=INTEL, **kw):
    return Doctor().analyze(Context(window=window, inventory=inv, **kw))


@pytest.mark.parametrize("name,tj,src,design", [
    ("AMD Ryzen 7 7800X3D 8-Core Processor", 89, "vendor", True), ("AMD Ryzen 9 7950X", 95, "vendor", True),
    ("AMD Ryzen 7 5800X 8-Core Processor", 90, "vendor", False), ("AMD Ryzen 5 5600X", 95, "vendor", False),
    ("Intel(R) Core(TM) i9-14900K", 100, "vendor", False), ("Intel(R) Core(TM) Ultra 9 285K", 105, "vendor", False),
    ("Some Unknown CPU", None, "generic", False), (None, None, "generic", False),
])
def test_cpu_limits_by_model(name, tj, src, design):
    lim = cpu_limits(name)
    assert (lim.tjmax, lim.source, lim.runs_at_limit_by_design) == (tj, src, design)


def test_gpu_limits_by_vendor():
    assert gpu_limits("NVIDIA GeForce RTX 3080").core.warn == 83
    assert gpu_limits("AMD Radeon RX 7900 XTX").hotspot.tjmax == 110
    assert gpu_limits(None).core.source == "generic"


def test_insufficient_data():
    r = run(make_window(5, cpu__temp=50))
    assert r.status == "insufficient_data"


def test_healthy_system_is_ok_and_reports_missing_metrics():
    w = make_window(120, cpu__temp=55, cpu__load=30, cpu__clock=4800, mem__load=40)
    r = run(w)
    assert r.status == "ok" and r.diagnoses == []
    assert "gpu.temp" in r.missing_metrics and "gpu.load" in r.missing_metrics


def test_cpu_overheat_vendor_limit_is_likely():
    w = make_window(120, cpu__temp=lambda i: 99 if i > 30 else 70, cpu__load=90, cpu__clock=5300)
    r = run(w)
    d = next(d for d in r.diagnoses if d.rule == "cpu_overheat")
    assert d.severity == "critical" and d.certainty == "likely"
    assert "producenta" in d.evidence_quality and len(d.recommendations) >= 2 and d.alternatives


def test_unknown_cpu_uses_generic_threshold_with_lower_certainty():
    w = make_window(120, cpu__temp=90, cpu__load=90)
    d = next(d for d in run(w, inv=Inventory(cpu_name="Mystery CPU")).diagnoses if d.rule == "cpu_overheat")
    assert d.certainty == "possible" and d.confidence < 0.7


def test_ryzen7000_at_tjmax_under_load_is_info_by_design():
    w = make_window(120, cpu__temp=95, cpu__load=100, cpu__clock=5100)
    r = run(w, inv=RYZEN7K)
    assert "cpu_at_limit_by_design" in rules(r) and "cpu_overheat" not in rules(r)
    assert r.status == "info"


def test_gpu_thermal_throttle_confirmed_by_flag():
    w = make_window(100, gpu__temp=88, gpu__load=99, gpu__clock=lambda i: 2300 if i % 2 else 2700, gpu__throttle_thermal=lambda i: 1 if i > 50 else 0)
    d = next(d for d in run(w).diagnoses if d.rule == "gpu_thermal_throttle")
    assert d.certainty == "confirmed" and d.confidence >= 0.9


def test_cpu_throttle_inferred_from_clock_drop():
    w = make_window(120, cpu__temp=lambda i: 99 if i >= 60 else 75, cpu__load=95, cpu__clock=lambda i: 4300 if i >= 60 else 5400)
    d = next(d for d in run(w).diagnoses if d.rule == "cpu_thermal_throttle")
    assert d.certainty == "likely"


def test_nominal_clock_is_not_used_for_inference():
    w = make_window(120, cpu__temp=lambda i: 99 if i >= 60 else 75, cpu__load=95, cpu__clock=lambda i: 4300 if i >= 60 else 5400)
    r = run(w, qualities={"cpu.clock": "nominal"})
    assert "cpu_thermal_throttle" not in rules(r) and "cpu.clock" in r.missing_metrics


def test_ram_pressure_and_leak():
    w = make_window(300, mem__load=lambda i: 85 + i * 0.04, mem__used=lambda i: 20 + i * 0.01, mem__total=32)
    r = run(w)
    assert {"ram_pressure", "memory_leak"} <= rules(r)
    leak = next(d for d in r.diagnoses if d.rule == "memory_leak")
    assert leak.certainty == "possible"


def test_vram_pressure_more_confident_with_stutter():
    rng = random.Random(1)
    frames = [16.0 if rng.random() > 0.02 else 80.0 for _ in range(4000)]
    w = make_window(100, gpu__vram_load=98, gpu__vram_used=11.8, gpu__vram_total=12)
    with_spikes = next(d for d in run(w, frametimes=frames).diagnoses if d.rule == "vram_pressure")
    without = next(d for d in run(w).diagnoses if d.rule == "vram_pressure")
    assert with_spikes.confidence > without.confidence and with_spikes.certainty == "likely"


def test_fan_stopped_with_rising_temperature():
    w = make_window(120, fan__cpu_fan=lambda i: 1200 if i < 30 else 0, cpu__temp=lambda i: 60 + max(0, i - 30) * 0.3)
    d = next(d for d in run(w).diagnoses if d.rule == "fan_stopped")
    assert d.severity in ("warning", "critical")


def test_semi_passive_gpu_fan_at_low_temp_is_not_failure():
    w = make_window(120, gpu__fan_rpm=lambda i: 1000 if i < 30 else 0, gpu__temp=45)
    assert "fan_stopped" not in rules(run(w))


def test_smart_rules():
    devs = [SmartDevice("a", "Disk A", "hdd", True, reallocated=5, pending=1, uncorrectable=0, crc_errors=2),
            SmartDevice("b", "Disk B", "nvme", False, critical_warning=4, media_errors=3, available_spare=5, spare_threshold=10, percentage_used=95)]
    r = run(make_window(20, cpu__temp=40), smart=devs)
    got = {(d.rule, d.severity, d.certainty) for d in r.diagnoses}
    assert ("smart_failed", "critical", "confirmed") in got
    assert ("smart_sectors", "critical", "likely") in got
    assert ("smart_nvme", "critical", "confirmed") in got
    assert ("smart_wear", "warning", "likely") in got
    assert ("smart_crc", "info", "possible") in got


def test_frametime_spikes_and_bottleneck_cpu():
    rng = random.Random(3)
    frames = [10 + rng.gauss(0, 0.3) if rng.random() > 0.015 else 60 for _ in range(6000)]
    w = make_window(120, game__fps=95, gpu__load=60, cpu__load_max_core=98, gpu__vram_load=50)
    r = run(w, frametimes=frames)
    fs = next(d for d in r.diagnoses if d.rule == "frametime_spikes")
    assert "wątek" in fs.probable_cause
    assert "bottleneck_cpu" in rules(r)


def test_ryzen7000_hot_at_moderate_load_is_overheat_not_by_design():
    w = make_window(120, cpu__temp=95, cpu__load=45)
    assert "cpu_overheat" in rules(run(w, inv=RYZEN7K))


def test_english_output():
    w = make_window(120, cpu__temp=96, cpu__load=90)
    d = run(w, lang="en").diagnoses[0]
    assert d.title.startswith("High") and "Samples" in d.evidence_quality


def test_rule_exception_does_not_break_analysis():
    doc = Doctor()
    doc.rules.insert(0, lambda ctx: 1 / 0)
    r = doc.analyze(Context(window=make_window(30, cpu__temp=40)))
    assert r.status == "ok" and r.notes


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.mark.parametrize("sid", [s for s in SCENARIOS if SCENARIOS[s].expected])
def test_demo_scenarios_trigger_expected_rules(sid):
    """Integracja: generator DEMO → okno próbek → AI Doctor wykrywa zamierzone zjawiska."""
    clk = FakeClock()
    demo = DemoAdapter(seed=11, clock=clk)
    demo.set_scenario(sid)
    window, frames = [], []
    for i in range(240):
        clk.t += 1.0
        vals = {r.id: r.value for r in demo.read() if r.value is not None}
        f = demo.drain_frames()
        frames.extend(f)
        if f:
            vals["game.fps"] = len(f) / (sum(f) / 1000)
        window.append((1_000_000.0 + i, vals))
    r = Doctor().analyze(Context(window=window, inventory=demo.inventory(), frametimes=frames[-30000:], smart=demo.smart_devices))
    missing = set(SCENARIOS[sid].expected) - rules(r)
    assert not missing, f"{sid}: brak {missing}; wykryto {rules(r)}"
