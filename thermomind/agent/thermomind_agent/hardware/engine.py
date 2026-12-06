"""Hardware Engine — asynchroniczny odczyt wszystkich adapterów i scalanie wyników."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from ..models import AdapterStatus, Reading
from .base import Inventory, TelemetryAdapter

log = logging.getLogger("thermomind.engine")


@dataclass
class _AdapterState:
    adapter: TelemetryAdapter
    available: bool = False
    detail: str = ""
    last_read: float = 0.0
    cached: list[Reading] = field(default_factory=list)
    read_ms: float | None = None
    last_error: str | None = None
    failures: int = 0


class HardwareEngine:
    def __init__(self, adapters: list[TelemetryAdapter], read_timeout: float = 3.0, reprobe_interval: float = 60.0) -> None:
        self._states = [_AdapterState(a) for a in adapters]
        self.read_timeout = read_timeout
        self.reprobe_interval = reprobe_interval
        self._last_probe = 0.0
        self.inventory = Inventory()

    @property
    def adapters(self) -> list[TelemetryAdapter]:
        return [s.adapter for s in self._states]

    def get(self, adapter_id: str) -> TelemetryAdapter | None:
        return next((s.adapter for s in self._states if s.adapter.id == adapter_id), None)

    async def probe_all(self) -> None:
        self._last_probe = time.monotonic()
        for st in self._states:
            try:
                res = await asyncio.wait_for(asyncio.to_thread(st.adapter.probe), timeout=15)
                st.available, st.detail = res.available, res.detail
            except Exception as e:
                st.available, st.detail = False, f"probe: {type(e).__name__}"
        self._refresh_inventory()

    def _refresh_inventory(self) -> None:
        inv = Inventory()
        for st in sorted(self._states, key=lambda s: -s.adapter.priority):
            if st.available:
                try:
                    inv.merge(st.adapter.inventory())
                except Exception:
                    pass
        self.inventory = inv

    async def _read_one(self, st: _AdapterState, now: float) -> None:
        a = st.adapter
        if a.min_interval and now - st.last_read < a.min_interval and st.last_read:
            return
        t0 = time.perf_counter()
        try:
            st.cached = await asyncio.wait_for(asyncio.to_thread(a.read), timeout=self.read_timeout if not a.min_interval else 60)
            st.last_read = now
            st.last_error = None
            st.failures = 0
        except Exception as e:
            st.failures += 1
            st.last_error = f"{type(e).__name__}: {e}"[:200]
            st.last_read = now
            if st.failures >= 3:
                st.cached = []  # nie pokazujemy nieaktualnych danych jako bieżących
                st.available = False
                st.detail = f"Wyłączony po błędach odczytu ({st.last_error})"
                log.warning("adapter %s disabled: %s", a.id, st.last_error)
        st.read_ms = round((time.perf_counter() - t0) * 1000, 2)

    async def sample(self) -> list[Reading]:
        now = time.monotonic()
        if now - self._last_probe > self.reprobe_interval and any(not s.available for s in self._states):
            await self._reprobe_unavailable()
        active = [s for s in self._states if s.available]
        await asyncio.gather(*(self._read_one(s, now) for s in active))
        merged: dict[str, tuple[int, Reading]] = {}
        for st in active:
            for r in st.cached:
                prev = merged.get(r.id)
                if prev is None or (prev[1].value is None and r.value is not None) or (
                    r.value is not None and st.adapter.priority > prev[0]
                ):
                    merged[r.id] = (st.adapter.priority, r)
        if any(s.cached for s in active):
            self._refresh_inventory()
        return [r for _, r in merged.values()]

    async def _reprobe_unavailable(self) -> None:
        self._last_probe = time.monotonic()
        for st in self._states:
            if st.available:
                continue
            try:
                res = await asyncio.wait_for(asyncio.to_thread(st.adapter.probe), timeout=15)
                st.available, st.detail = res.available, res.detail
                st.failures = 0
            except Exception:
                pass

    def statuses(self) -> list[AdapterStatus]:
        return [
            AdapterStatus(id=s.adapter.id, name=s.adapter.name, available=s.available, detail=s.detail,
                          priority=s.adapter.priority, read_ms=s.read_ms, last_error=s.last_error)
            for s in self._states
        ]

    def close(self) -> None:
        for s in self._states:
            try:
                s.adapter.close()
            except Exception:
                pass
