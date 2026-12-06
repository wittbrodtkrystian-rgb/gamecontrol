from __future__ import annotations

import time

import pytest

from thermomind_agent.config import Settings
from thermomind_agent.gaming.advisor import suggest
from thermomind_agent.gaming.frames import compute_frame_stats, detect_stutters, fps_series, histogram
from thermomind_agent.gaming.presentmon import parse_csv_text
from thermomind_agent.gaming.tracker import GamingTracker
from thermomind_agent.hardware.base import Inventory
from thermomind_agent.hardware.demo_adapter import DemoAdapter
from thermomind_agent.hardware.smart_adapter import SmartDevice
from thermomind_agent.health.score import compute_health, cooling_trends, periodic_report, render_periodic_markdown

from .conftest import fixture_text


def test_frame_stats_definitions():
    ft = [10.0] * 490 + [50.0] * 10 + [10.0] * 490 + [50.0] * 10  # 2% klatek po 50 ms
    s = compute_frame_stats(ft)
    assert s.frames == 1000 and s.avg_fps == pytest.approx(1000 * 1000 / (980 * 10 + 1000), rel=1e-3)
    assert s.p1_low_fps == pytest.approx(20.0, rel=0.01) and s.median_frametime_ms == 10
    assert s.stutter_count == 20 and s.stutter_pct == 2.0
    assert compute_frame_stats([]).avg_fps is None


def test_stutter_detection_is_local():
    # stabilne 7 ms z jedną klatką 20 ms → przycięcie; płynne przejście 7→16 ms nie jest przycięciem
    ft = [7.0] * 200 + [20.0] + [7.0] * 100 + [16.0] * 300
    idx = detect_stutters(ft)
    assert idx == [200]


def test_fps_series_and_histogram():
    assert fps_series([10.0] * 250, 1.0) == [[1.0, 100.0], [2.0, 100.0]]
    h = {b["bucket"]: b["count"] for b in histogram([5, 7, 30, 200])}
    assert h["4–8"] == 2 and h[">100"] == 1


def test_presentmon_csv_v1_and_v2():
    v1 = parse_csv_text(fixture_text("presentmon_v1.csv"))
    assert v1 == [("game.exe", 6.94), ("game.exe", 7.10), ("game.exe", 48.5)]  # NA pominięte
    v2 = parse_csv_text(fixture_text("presentmon_v2.csv"))
    assert v2 == [("cs2.exe", 3.5), ("cs2.exe", 3.6)]


def test_advisor_suggestions():
    tel = {"gpu.load": {"avg": 62}, "cpu.load_max_core": {"p90": 98}, "gpu.vram_load": {"p90": 97}, "gpu.temp": {"max": 85}}
    ids = [s["id"] for s in suggest({"stutter_pct": 1.2, "p1_low_fps": 60, "avg_fps": 200}, tel, "pl", target_fps=120)]
    assert ids == ["vram", "cpu_bound", "stutter", "above_target", "hot"]
    assert all(s["heuristic"] for s in suggest(None, {"gpu.load": {"avg": 99}}, "en"))


def test_demo_gaming_session_saved(tmp_db, monkeypatch):
    clk = [0.0]
    demo = DemoAdapter(clock=lambda: clk[0])
    s = Settings()
    tr = GamingTracker("demo", lambda: s, tmp_db, demo)
    demo.set_scenario("gaming_stable")
    import thermomind_agent.gaming.tracker as trk
    monkeypatch.setattr(trk, "MIN_SESSION_S", 0)
    out = []
    for i in range(40):
        clk[0] += 1
        demo.read()
        out = tr.tick(1000 + i, {"gpu.load": 97, "cpu.temp": 70})
    assert {r.id for r in out} == {"game.fps", "game.frametime", "game.frametime_max"}
    live = tr.live("pl")
    assert live["active"] and live["stats"]["avg_fps"] > 100
    demo.set_scenario("idle")
    clk[0] += 1
    demo.read()
    tr.tick(2000, {})
    sessions = tmp_db.game_sessions()
    assert len(sessions) == 1 and sessions[0]["source"] == "demo"
    full = tmp_db.game_session(sessions[0]["id"])
    assert full["series"]["fps"] and full["telemetry"]["gpu.load"]["avg"] == 97
    cmp = GamingTracker.compare(full, full)
    assert cmp["diff"]["avg_fps"]["delta"] == 0


def test_health_without_data_is_not_faked(tmp_db):
    h = compute_health(tmp_db, Inventory(), [], "pl")
    assert h["score"] is None and h["coverage"] == 0 and h["confidence"] == "low"
    assert all(c["score"] is None for c in h["categories"])


def test_health_with_partial_data(tmp_db):
    now = time.time()
    rows = [(int((now - 3600 * 24 * 2) // 60) + i, m, 40, 60 if m == "cpu.temp" else 50, 50, 60) for i in range(600) for m in ("cpu.temp", "mem.load")]
    tmp_db.write_batch([], rows, [])
    smart = [SmartDevice("d", "Disk", "hdd", True, reallocated=10)]
    h = compute_health(tmp_db, Inventory(cpu_name="Intel(R) Core(TM) i5-12400"), smart, "en", now)
    cats = {c["id"]: c["score"] for c in h["categories"]}
    assert cats["thermal"] == 100 and cats["storage"] == 80 and cats["memory"] == 100 and cats["cooling_trend"] is None
    assert h["coverage"] == 0.65 and h["score"] == round((30 * 100 + 25 * 80 + 10 * 100) / 65)
    assert any("Incomplete" in n for n in h["notes"]) and any("not a component lifetime" in n for n in h["notes"])


def test_cooling_trend_detects_rising_temperature(tmp_db):
    now = time.time()
    rows = []
    for day in range(10):
        base_min = int((now - (10 - day) * 86400) // 60)
        for i in range(40):
            rows.append((base_min + i, "cpu.temp", 0, 0, 60 + day * 0.5, 60))
            rows.append((base_min + i, "cpu.load", 0, 0, 90, 60))
    tmp_db.write_batch([], rows, [])
    tr = cooling_trends(tmp_db, now)
    t = next(x for x in tr if x["bucket"] == "80–100%")
    assert t["days"] == 10 and t["slope_per_week"] == pytest.approx(3.5, abs=0.2) and t["r2"] > 0.95


def test_periodic_report_markdown(tmp_db):
    r = periodic_report(tmp_db, Inventory(), [], 7, "pl", "demo")
    md = render_periodic_markdown(r, "pl")
    assert "TRYB DEMO" in md and "Kondycja systemu: —" in md
