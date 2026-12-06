from __future__ import annotations

import time

from thermomind_agent.blackbox.events import EventDetector
from thermomind_agent.blackbox.recorder import BlackBox
from thermomind_agent.blackbox.report import build_report, correlations, render_html, render_markdown
from thermomind_agent.blackbox.windows_events import WindowsEventSource, parse_events_xml, parse_system_time
from thermomind_agent.core.stats import RingBuffer, StatsTracker
from thermomind_agent.doctor.engine import Doctor
from thermomind_agent.hardware.base import Inventory
from thermomind_agent.storage.writer import BatchWriter, MinuteAggregator

from .conftest import fixture_text


def test_minute_aggregator_and_db_merge(tmp_db):
    w = BatchWriter(tmp_db)
    base = 60 * 1000
    for i in range(130):  # 2 pełne minuty + 10 s
        w.add_sample(base + i, {"cpu.temp": 50 + (i % 60)})
    w.flush_sync()
    rows = tmp_db.minute_rows(["cpu.temp"], base, base + 200)
    assert [(r[0], r[2], r[3], r[5]) for r in rows] == [(1000, 50, 109, 60), (1001, 50, 109, 60)]
    w.flush_sync(final=True)
    rows = tmp_db.minute_rows(["cpu.temp"], base, base + 200)
    assert len(rows) == 3 and rows[2][5] == 10
    agg = MinuteAggregator()
    assert agg.add(0, {"a": 1}) == [] and agg.add(61, {"a": 3}) == [(0, "a", 1, 1, 1.0, 1)]


def test_series_raw_and_aggregated(tmp_db):
    now = time.time()
    w = BatchWriter(tmp_db)
    for i in range(600):
        w.add_sample(now - 600 + i, {"x": float(i)})
    w.flush_sync(final=True)
    s = tmp_db.series(["x"], now - 600, now, raw_retention_s=3600, max_points=60)
    assert 55 <= len(s["x"]) <= 61 and s["x"][0][1] < s["x"][-1][1]
    s2 = tmp_db.series(["x"], now - 600, now, raw_retention_s=60, max_points=60)  # starsze niż retencja → agregaty
    assert 9 <= len(s2["x"]) <= 12


def test_retention_removes_old_rows(tmp_db):
    old = time.time() - 10 * 86400
    tmp_db.write_batch([(old, {"a": 1})], [(int(old // 60), "a", 1, 1, 1, 1)], [dict(ts=old, type="t", severity="info", component="cpu", title="x")])
    res = tmp_db.apply_retention(raw_hours=24, aggregate_days=5)
    assert res == {"raw": 1, "aggregates": 1, "events": 1}


def test_failed_flush_keeps_data_for_retry(tmp_db, monkeypatch):
    w = BatchWriter(tmp_db)
    w.add_sample(1.0, {"a": 1})
    monkeypatch.setattr(tmp_db, "write_batch", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    assert w.flush_sync() == 0 and w.errors == 1 and w.pending == 1


def test_stats_tracker_and_ring():
    st = StatsTracker()
    st.update(1, {"a": 10})
    st.update(2, {"a": 20})
    st.update(3, {}, present=["a"])
    s = st.snapshot()["a"]
    assert (s.cur, s.min, s.max, s.avg, s.n) == (None, 10, 20, 15, 2)
    rb = RingBuffer(10)
    for i in range(25):
        rb.append(float(i), {"a": i})
    assert len(rb) == 10 and rb.window(3)[0][0] == 21


def _bb(db, boot_time, events_source=None):
    w = BatchWriter(db)
    doctor = Doctor()

    def builder(**kw):
        return build_report(db, doctor, lang="pl", mode="live", inventory=Inventory(cpu_name="Intel(R) Core(TM) i7-13700K"),
                            labels={"cpu.temp": "CPU — temperatura"}, flush_interval=5, **kw)

    return BlackBox(db, w, RingBuffer(100), boot_time=boot_time, version="t", report_builder=builder, lang=lambda: "pl",
                    flush_interval=lambda: 5.0, events_source=events_source or WindowsEventSource(runner=lambda *a: ""))


def test_unclean_shutdown_detected_after_restart(tmp_db):
    t = time.time()
    tmp_db.write_batch([(t - 400 + i, {"cpu.temp": 60 + i * 0.1, "cpu.load": 50}) for i in range(390)], [], [])
    sid = tmp_db.start_session(boot_time=t - 10000, version="t")
    tmp_db.heartbeat(sid, t - 10)
    # system uruchomił się ponownie po ostatnim heartbeacie → nieoczekiwane wyłączenie
    bb = _bb(tmp_db, boot_time=t - 5)
    created = bb.start()
    assert len(created) == 1
    inc = tmp_db.incident(created[0])
    assert inc["kind"] == "unexpected_shutdown" and inc["report"]["samples"] > 200
    assert "Brak potwierdzenia" in inc["note"]
    bb.stop()
    # ponowny start nie tworzy duplikatu (sesja 1 sprawdzona, sesja 2 zamknięta poprawnie)
    assert _bb(tmp_db, boot_time=t - 5).start() == []


def test_agent_crash_without_reboot_and_clean_session(tmp_db):
    t = time.time()
    sid = tmp_db.start_session(boot_time=t - 10000, version="t")
    tmp_db.heartbeat(sid, t - 100)
    bb = _bb(tmp_db, boot_time=t - 10000)
    created = bb.start()
    assert tmp_db.incident(created[0])["kind"] == "agent_crash"
    bb.stop()
    assert _bb(tmp_db, boot_time=t - 10000).start() == []  # czyste zamknięcie → brak incydentu


def test_windows_log_confirms_shutdown(tmp_db):
    t = time.time()
    sid = tmp_db.start_session(boot_time=t - 10000, version="t")
    tmp_db.heartbeat(sid, t - 10)
    src = WindowsEventSource(runner=lambda log, q: fixture_text("wevtutil_system.xml") if log == "System" else "")
    inc = tmp_db.incident(_bb(tmp_db, boot_time=t - 5, events_source=src).start()[0])
    assert "potwierdza" in inc["note"] and inc["report"]["system_events"]


async def test_manual_incident_and_exports(tmp_db):
    bb = _bb(tmp_db, boot_time=0)
    bb.start()
    t = time.time()
    for i in range(200):
        bb.writer.add_sample(t - 200 + i, {"cpu.temp": 50 if i < 180 else 90, "cpu.load": 30})
    iid = await bb.mark_incident(note="<script>alert(1)</script> gra się zawiesiła")
    inc = tmp_db.incident(iid)
    rep = inc["report"]
    assert rep["samples"] == 200 and rep["correlations"][0]["metric"] == "cpu.temp"
    md = render_markdown(rep, "pl")
    assert "Raport Black Box" in md and "CPU — temperatura" in md
    html = render_html(rep, "en")
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_report_flags_data_loss(tmp_db):
    t = time.time()
    tmp_db.write_batch([(t - 300 + i, {"cpu.temp": 50}) for i in range(200)], [], [])
    rep = build_report(tmp_db, Doctor(), kind="manual", ts=t, window_start=t - 300, window_end=t, lang="pl", mode="live",
                       inventory=Inventory(), labels={}, flush_interval=5)
    assert rep["data_loss_note"] and "101 s" in rep["data_loss_note"]


def test_correlations_find_change():
    samples = [(float(i), {"a": 10.0, "b": 5.0 if i < 90 else 50.0}) for i in range(100)]
    c = correlations(samples, end=99)
    assert c[0]["metric"] == "b" and c[0]["z"] > 2 and all(x["metric"] != "a" for x in c)


def test_event_detector_edges():
    d = EventDetector()
    inv = Inventory(gpu_names=["NVIDIA GeForce RTX 4070"])
    seq = [{"gpu.temp": 70}, {"gpu.temp": 85}, {"gpu.temp": 85}, {"gpu.temp": 91}, {"gpu.temp": 70}]
    types = [e["type"] for i, v in enumerate(seq) for e in d.process(float(i), v, inv, {})]
    assert types == ["temp_warning", "temp_critical", "temp_normal"]
    ev = []
    for i in range(20):
        ev += d.process(100.0 + i, {"game.fps": 140.0}, inv, {})
    ev += d.process(200, {"game.fps": 40.0}, inv, {}) + d.process(201, {"game.fps": 35.0}, inv, {}) + d.process(202, {"game.fps": 30.0}, inv, {})
    assert [e["type"] for e in ev] == ["fps_drop"]
    f = d.process(300, {"fan.cpu": 1200}, inv, {}) + d.process(301, {"fan.cpu": 0}, inv, {}) + d.process(302, {"fan.cpu": 0}, inv, {})
    assert [e["type"] for e in f] == ["fan_stop"]


def test_windows_event_parsing():
    assert parse_system_time("2026-12-05T21:14:03.1234567Z") == parse_system_time("2026-12-05T21:14:03.123456Z")
    sys_ev = parse_events_xml(fixture_text("wevtutil_system.xml"), "System", "pl")
    assert [e["kind"] for e in sys_ev] == ["whea", "kernel_power"]
    app = parse_events_xml(fixture_text("wevtutil_app.xml"), "Application", "en")
    assert app[0]["kind"] == "app_crash" and app[0]["app"] == "cs2.exe" and "cs2.exe" in app[0]["summary"]
    assert parse_events_xml("", "System") == []
