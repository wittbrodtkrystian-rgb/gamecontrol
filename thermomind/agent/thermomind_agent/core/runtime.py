"""Runtime agenta: składa moduły i prowadzi pętle (próbkowanie, zapis partii, konserwacja)."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from pathlib import Path

import psutil

from .. import __version__
from ..blackbox.events import EventDetector
from ..blackbox.recorder import BlackBox
from ..blackbox.report import build_report
from ..blackbox.windows_events import WindowsEventSource
from ..config import Settings, SettingsStore
from ..doctor.engine import Context, Doctor
from ..gaming.tracker import GamingTracker
from ..hardware import HardwareEngine, build_adapters
from ..hardware.base import reading
from ..hardware.demo_adapter import DemoAdapter
from ..hardware.smart_adapter import SmartAdapter, SmartDevice
from ..health.score import cooling_trends, idle_baseline
from ..models import Component as C, DoctorReport, SensorKind as K, Snapshot
from ..storage.db import Database
from ..storage.writer import BatchWriter
from .stats import RingBuffer, StatsTracker

log = logging.getLogger("thermomind.runtime")


class Client:
    def __init__(self) -> None:
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=3)
        self.visible = True


class Runtime:
    def __init__(self, mode: str, data_dir: Path, events_source: WindowsEventSource | None = None, adapters=None) -> None:
        self.mode = mode
        self.data_dir = data_dir
        self.version = __version__
        self.store = SettingsStore(data_dir / "settings.json")
        self.db = Database(data_dir / ("thermomind-demo.db" if mode == "demo" else "thermomind.db"))
        self.engine = HardwareEngine(adapters if adapters is not None else build_adapters(mode, self.settings))
        demo = self.engine.get("demo")
        self.demo: DemoAdapter | None = demo if isinstance(demo, DemoAdapter) else None
        self.stats = StatsTracker()
        self.ring = RingBuffer(self._ring_capacity())
        self.writer = BatchWriter(self.db)
        self.detector = EventDetector()
        self.doctor = Doctor()
        self.gaming = GamingTracker(mode, lambda: self.settings, self.db, self.demo)
        self.gaming.on_event = self._push_event
        self.events_source = events_source or WindowsEventSource()
        self.blackbox = BlackBox(self.db, self.writer, self.ring, boot_time=psutil.boot_time(), version=self.version,
                                 report_builder=self._build_report, lang=lambda: self.settings.language,
                                 flush_interval=lambda: self.settings.flush_interval_s, events_source=self.events_source)
        self.last: Snapshot | None = None
        self.labels: dict[str, str] = {}
        self.qualities: dict[str, str] = {}
        self.clients: set[Client] = set()
        self.live_events: deque = deque(maxlen=100)
        self._proc = psutil.Process()
        self._proc.cpu_percent(None)
        self._tasks: list[asyncio.Task] = []
        self._running = False
        self._trends: list[dict] = []
        self._baseline: dict[str, float] = {}
        self._last_sys_poll = time.time()
        self.loop_ms: float | None = None

    # --- właściwości --------------------------------------------------------------------
    @property
    def settings(self) -> Settings:
        return self.store.settings

    def _ring_capacity(self) -> int:
        return int(self.settings.ring_minutes * 60 / self.settings.sample_interval_s)

    @property
    def smart_devices(self) -> list[SmartDevice]:
        if self.demo is not None:
            return self.demo.smart_devices
        a = self.engine.get("smart")
        return a.devices if isinstance(a, SmartAdapter) else []

    def update_settings(self, patch: dict) -> Settings:
        s = self.store.update(patch)
        self.ring.resize(self._ring_capacity())
        return s

    # --- cykl życia ---------------------------------------------------------------------
    async def start(self) -> None:
        await self.engine.probe_all()
        await asyncio.to_thread(self.blackbox.start)
        self._running = True
        self._tasks = [asyncio.create_task(self._sampler(), name="sampler"), asyncio.create_task(self._flusher(), name="flusher"),
                       asyncio.create_task(self._maintenance(), name="maintenance")]

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await asyncio.to_thread(self.gaming.stop)
        await asyncio.to_thread(self.blackbox.stop)
        self.engine.close()
        self.db.close()

    # --- pętle --------------------------------------------------------------------------
    def _interval(self) -> float:
        visible = any(c.visible for c in self.clients)
        return self.settings.sample_interval_s if visible else max(self.settings.sample_interval_s, self.settings.background_interval_s)

    async def _sampler(self) -> None:
        while self._running:
            t0 = time.perf_counter()
            try:
                await self.tick()
            except Exception:
                log.exception("błąd w pętli próbkowania")
            self.loop_ms = round((time.perf_counter() - t0) * 1000, 2)
            await asyncio.sleep(max(0.05, self._interval() - (time.perf_counter() - t0)))

    async def tick(self) -> Snapshot:
        ts = time.time()
        readings = await self.engine.sample()
        pre_values = {r.id: r.value for r in readings if r.value is not None}
        readings.extend(self.gaming.tick(ts, pre_values))
        cpu_share = self._proc.cpu_percent(None) / (psutil.cpu_count() or 1)
        readings.append(reading("agent.cpu", C.agent, K.load, "ThermoMind — CPU", cpu_share, "%", "self"))
        readings.append(reading("agent.rss", C.agent, K.data, "ThermoMind — RAM", self._proc.memory_info().rss / 1024**2, "MB", "self"))
        values = {r.id: round(r.value, 3) for r in readings if r.value is not None}
        for r in readings:
            self.labels[r.id] = r.label
            self.qualities[r.id] = r.quality
        self.stats.update(ts, values, present=[r.id for r in readings])
        self.ring.append(ts, values)
        self.writer.add_sample(ts, values)
        for e in self.detector.process(ts, values, self.engine.inventory, self.labels, self.settings.language):
            self._push_event(e)
        snap = Snapshot(ts=ts, mode=self.mode, readings=readings, stats=self.stats.snapshot(), adapters=self.engine.statuses())  # type: ignore[arg-type]
        self.last = snap
        if self.clients:
            payload = snap.model_dump_json()
            for c in list(self.clients):
                if c.queue.full():
                    try:
                        c.queue.get_nowait()  # wolny klient — pomijamy starą próbkę
                    except asyncio.QueueEmpty:
                        pass
                c.queue.put_nowait(payload)
        return snap

    def _push_event(self, e: dict) -> None:
        self.writer.add_event(e)
        self.live_events.appendleft(e)

    async def _flusher(self) -> None:
        while self._running:
            await asyncio.sleep(self.settings.flush_interval_s)
            await self.writer.flush()
            await asyncio.to_thread(self.blackbox.heartbeat)

    async def _maintenance(self) -> None:
        last = {"retention": 0.0, "trends": 0.0, "smart": 0.0, "detect": 0.0, "syslog": 0.0}
        while self._running:
            now = time.time()
            try:
                if now - last["detect"] >= 5:
                    last["detect"] = now
                    await asyncio.to_thread(self.gaming.poll_detection)
                if now - last["syslog"] >= 60 and self.events_source.available:
                    last["syslog"] = now
                    await self._poll_system_log()
                if now - last["smart"] >= 600 and self.smart_devices:
                    last["smart"] = now
                    await asyncio.to_thread(self.db.insert_smart, now, [d.to_dict() for d in self.smart_devices])
                if now - last["trends"] >= 1800:
                    last["trends"] = now
                    self._trends = await asyncio.to_thread(cooling_trends, self.db)
                    self._baseline = await asyncio.to_thread(idle_baseline, self.db)
                if now - last["retention"] >= 3600:
                    last["retention"] = now
                    s = self.settings
                    await asyncio.to_thread(self.db.apply_retention, s.raw_retention_hours, s.aggregate_retention_days)
            except Exception:
                log.exception("błąd zadania konserwacji")
            await asyncio.sleep(1)

    async def _poll_system_log(self) -> None:
        since = self._last_sys_poll
        self._last_sys_poll = time.time()
        evs = await asyncio.to_thread(self.events_source.query, since, self.settings.language)
        game_exe = (self.gaming.session.exe or "") if self.gaming.session else ""
        for e in evs:
            if e["kind"] in ("app_crash", "app_hang", "whea"):
                sev = "critical" if e["kind"] == "whea" else "warning"
                self._push_event({"ts": e["ts"], "type": e["kind"], "severity": sev, "component": "system", "title": e["summary"],
                                  "data": {"provider": e["provider"], "event_id": e["event_id"], "app": e.get("app")}})
                if e["kind"] == "app_crash" and e.get("app") and game_exe and e["app"].lower() == game_exe:
                    await self.blackbox.mark_incident(note=e["summary"], kind="game_crash", ts=e["ts"])

    # --- usługi dla API -----------------------------------------------------------------
    def _build_report(self, **kw) -> dict:
        return build_report(self.db, self.doctor, lang=self.settings.language, mode=self.mode, inventory=self.engine.inventory,
                            labels=dict(self.labels), flush_interval=self.settings.flush_interval_s, smart=self.smart_devices,
                            frametimes=self.gaming.recent_frames(300) if kw.get("kind") == "manual" else None, **kw)

    def doctor_report(self, window_s: float, lang: str) -> DoctorReport:
        ctx = Context(window=self.ring.window(window_s), inventory=self.engine.inventory, lang=lang, mode=self.mode,
                      qualities=dict(self.qualities), labels=dict(self.labels), smart=self.smart_devices,
                      frametimes=self.gaming.recent_frames(window_s), idle_baseline=self._baseline, trends=self._trends)
        return self.doctor.analyze(ctx)

    def resources(self) -> dict:
        with self._proc.oneshot():
            mem = self._proc.memory_info().rss
            threads = self._proc.num_threads()
        agent = (self.last.stats.get("agent.cpu") if self.last else None)
        return {"rss_mb": round(mem / 1024**2, 1), "threads": threads, "cpu_pct_avg": agent.avg if agent else None,
                "cpu_pct_max": agent.max if agent else None, "loop_ms": self.loop_ms, "interval_s": self._interval(),
                "clients": len(self.clients), "visible_clients": sum(1 for c in self.clients if c.visible)}

    async def mark_incident(self, note: str | None) -> int:
        return await self.blackbox.mark_incident(note=note)
