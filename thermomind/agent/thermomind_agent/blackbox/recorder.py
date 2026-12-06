"""Black Box — czarna skrzynka komputera.

* bufor cykliczny w pamięci (ostatnie N minut) + trwały zapis partiami do SQLite,
* sesje agenta z heartbeatem: po ponownym uruchomieniu wykrywa nieczyste zamknięcie poprzedniej
  sesji (restart/zanik zasilania/awaria) i automatycznie tworzy incydent z analizą AI Doctor,
* incydenty ręczne („gra się zawiesiła — zapisz, co się działo”),
* świadomość utraty danych: maksymalnie `flush_interval` s pomiarów może nie trafić na dysk.
"""
from __future__ import annotations

import logging
import time
from typing import Callable

from ..core.stats import RingBuffer
from ..storage.db import Database
from ..storage.writer import BatchWriter
from .report import KIND_TITLES
from .windows_events import WindowsEventSource

log = logging.getLogger("thermomind.blackbox")

PRE_WINDOW_S = 300.0


class BlackBox:
    def __init__(self, db: Database, writer: BatchWriter, ring: RingBuffer, *, boot_time: float, version: str,
                 report_builder: Callable[..., dict], lang: Callable[[], str], flush_interval: Callable[[], float],
                 events_source: WindowsEventSource | None = None) -> None:
        self.db = db
        self.writer = writer
        self.ring = ring
        self.boot_time = boot_time
        self.version = version
        self._build = report_builder
        self._lang = lang
        self._flush_interval = flush_interval
        self.events_source = events_source or WindowsEventSource()
        self.session_id: int | None = None
        self.started_at: float | None = None
        self.recovered_incidents: list[int] = []

    def start(self) -> list[int]:
        self.session_id = self.db.start_session(self.boot_time, self.version)
        self.started_at = time.time()
        self.recovered_incidents = self.check_previous_sessions()
        return self.recovered_incidents

    def check_previous_sessions(self) -> list[int]:
        """Analiza po ponownym uruchomieniu: każda niezamknięta poprawnie sesja → incydent z raportem."""
        assert self.session_id is not None
        created = []
        for s in self.db.unchecked_unclean_sessions(self.session_id):
            last = s["last_heartbeat"]
            rebooted = self.boot_time > last + 1
            kind = "unexpected_shutdown" if rebooted else "agent_crash"
            sys_events = self.events_source.query(last - 600, self._lang()) if self.events_source.available else []
            lang = self._lang()
            if rebooted:
                confirmed = any(e["kind"] in ("kernel_power", "unexpected_shutdown", "bugcheck") for e in sys_events)
                note = (("Dziennik Windows potwierdza nieoczekiwane wyłączenie." if confirmed else
                         "Agent nie zamknął się poprawnie, a system uruchomił się ponownie. Przyczyną może być nagły restart, zanik zasilania, "
                         "błąd krytyczny systemu — lub zamknięcie systemu, które przerwało agenta. Brak potwierdzenia w dzienniku systemu.")
                        if lang == "pl" else
                        ("Windows event log confirms an unexpected shutdown." if confirmed else
                         "The agent did not exit cleanly and the system rebooted. Causes may include a sudden restart, power loss, a system crash "
                         "— or an OS shutdown that terminated the agent. Not confirmed by the system log."))
            else:
                note = ("Proces agenta zakończył się bez poprawnego zamknięcia (system nie był restartowany)." if lang == "pl"
                        else "The agent process ended without a clean exit (the system was not restarted).")
            title = KIND_TITLES.get(lang, KIND_TITLES["pl"])[kind]
            try:
                report = self._build(kind=kind, ts=last, window_start=last - PRE_WINDOW_S, window_end=last, note=note, system_events=sys_events)
            except Exception as e:
                log.error("raport incydentu nie powstał: %s", e)
                report = None
            created.append(self.db.insert_incident(last, kind, title, note, last - PRE_WINDOW_S, last, report))
            self.db.mark_session_checked(s["id"])
        return created

    def heartbeat(self) -> None:
        if self.session_id is not None:
            self.db.heartbeat(self.session_id)

    async def mark_incident(self, note: str | None = None, kind: str = "manual", ts: float | None = None) -> int:
        await self.writer.flush()
        now = ts or time.time()
        lang = self._lang()
        title = KIND_TITLES.get(lang, KIND_TITLES["pl"]).get(kind, kind)
        report = self._build(kind=kind, ts=now, window_start=now - PRE_WINDOW_S, window_end=now, note=note, system_events=[])
        return self.db.insert_incident(now, kind, title, note, now - PRE_WINDOW_S, now, report)

    def stop(self) -> None:
        if self.session_id is not None:
            self.writer.flush_sync(final=True)
            self.db.end_session(self.session_id)

    def status(self) -> dict:
        fi = self._flush_interval()
        return {
            "recording": self.session_id is not None, "session_id": self.session_id, "started_at": self.started_at,
            "ring_capacity": self.ring.capacity, "ring_fill": len(self.ring), "pending_samples": self.writer.pending,
            "last_flush": self.writer.last_flush, "last_flush_ms": self.writer.last_flush_ms, "flush_interval_s": fi,
            "max_data_loss_s": fi, "write_errors": self.writer.errors, "recovered_incidents": self.recovered_incidents,
            "system_log": self.events_source.available, "db": self.db.stats(),
        }
