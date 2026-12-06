"""Grupowanie zapisów: próbki trafiają do bufora i są zapisywane partiami co `flush_interval`.

Konsekwencja (udokumentowana w UI Black Box): przy nagłym zaniku zasilania można utracić
pomiary z ostatnich `flush_interval` sekund (plus to, czego system nie zdążył zapisać na dysk).
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time

from .db import Database

log = logging.getLogger("thermomind.writer")


class MinuteAggregator:
    def __init__(self) -> None:
        self._minute: int | None = None
        self._acc: dict[str, list[float]] = {}  # metric -> [min, max, sum, n]

    def add(self, ts: float, values: dict[str, float]) -> list[tuple]:
        minute = int(ts // 60)
        done: list[tuple] = []
        if self._minute is not None and minute != self._minute:
            done = self.flush()
        self._minute = minute
        for k, v in values.items():
            a = self._acc.get(k)
            if a is None:
                self._acc[k] = [v, v, v, 1]
            else:
                a[0] = min(a[0], v)
                a[1] = max(a[1], v)
                a[2] += v
                a[3] += 1
        return done

    def flush(self) -> list[tuple]:
        if self._minute is None:
            return []
        rows = [(self._minute, k, a[0], a[1], a[2] / a[3], int(a[3])) for k, a in self._acc.items()]
        self._acc = {}
        return rows


class BatchWriter:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._lock = threading.Lock()
        self._samples: list[tuple[float, dict]] = []
        self._aggs: list[tuple] = []
        self._events: list[dict] = []
        self._agg = MinuteAggregator()
        self.last_flush: float | None = None
        self.last_flush_ms: float | None = None
        self.total_written = 0
        self.errors = 0

    def add_sample(self, ts: float, values: dict[str, float]) -> None:
        with self._lock:
            self._samples.append((ts, values))
            self._aggs.extend(self._agg.add(ts, values))

    def add_event(self, event: dict) -> None:
        with self._lock:
            self._events.append(event)

    @property
    def pending(self) -> int:
        return len(self._samples)

    def flush_sync(self, final: bool = False) -> int:
        with self._lock:
            samples, aggs, events = self._samples, self._aggs, self._events
            self._samples, self._aggs, self._events = [], [], []
            if final:
                aggs.extend(self._agg.flush())
        if not (samples or aggs or events):
            return 0
        t0 = time.perf_counter()
        try:
            self.db.write_batch(samples, aggs, events)
        except Exception as e:
            self.errors += 1
            log.error("zapis partii nie powiódł się: %s", e)
            with self._lock:  # przywróć do kolejnej próby (ograniczone, by nie rosło w nieskończoność)
                self._samples = (samples + self._samples)[-5000:]
                self._aggs = aggs + self._aggs
                self._events = events + self._events
            return 0
        self.last_flush = time.time()
        self.last_flush_ms = round((time.perf_counter() - t0) * 1000, 2)
        self.total_written += len(samples)
        return len(samples)

    async def flush(self, final: bool = False) -> int:
        return await asyncio.to_thread(self.flush_sync, final)
