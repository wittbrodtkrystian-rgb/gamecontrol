"""Statystyki bieżącej sesji, bufor cykliczny i funkcje statystyczne (bez zależności od numpy)."""
from __future__ import annotations

import math
import threading
from collections import deque
from typing import Iterable

from ..models import MetricStats


class StatsTracker:
    """Min/max/średnia per metryka od startu sesji (lub ostatniego resetu)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._s: dict[str, list] = {}  # metric -> [cur, min, max, sum, n]
        self.since: float | None = None

    def reset(self, ts: float | None = None) -> None:
        with self._lock:
            self._s.clear()
            self.since = ts

    def update(self, ts: float, values: dict[str, float], present: Iterable[str] = ()) -> None:
        with self._lock:
            if self.since is None:
                self.since = ts
            for k in present:
                if k not in values and k in self._s:
                    self._s[k][0] = None  # czujnik zniknął — brak bieżącej wartości
            for k, v in values.items():
                s = self._s.get(k)
                if s is None:
                    self._s[k] = [v, v, v, v, 1]
                else:
                    s[0] = v
                    s[1] = v if s[1] is None else min(s[1], v)
                    s[2] = v if s[2] is None else max(s[2], v)
                    s[3] += v
                    s[4] += 1

    def snapshot(self) -> dict[str, MetricStats]:
        with self._lock:
            return {k: MetricStats(cur=s[0], min=s[1], max=s[2], avg=round(s[3] / s[4], 3) if s[4] else None, n=s[4]) for k, s in self._s.items()}


class RingBuffer:
    """Bufor cykliczny próbek (ts, {metryka: wartość}) — pamięć Black Box i okno AI Doctor."""

    def __init__(self, capacity: int) -> None:
        self._d: deque = deque(maxlen=max(10, capacity))
        self._lock = threading.Lock()

    @property
    def capacity(self) -> int:
        return self._d.maxlen or 0

    def resize(self, capacity: int) -> None:
        with self._lock:
            self._d = deque(self._d, maxlen=max(10, capacity))

    def append(self, ts: float, values: dict[str, float]) -> None:
        with self._lock:
            self._d.append((ts, values))

    def __len__(self) -> int:
        return len(self._d)

    def window(self, seconds: float, now: float | None = None) -> list[tuple[float, dict]]:
        with self._lock:
            items = list(self._d)
        if not items:
            return []
        end = now if now is not None else items[-1][0]
        return [it for it in items if it[0] >= end - seconds]

    def all(self) -> list[tuple[float, dict]]:
        with self._lock:
            return list(self._d)


# --- funkcje statystyczne ------------------------------------------------------------------

def mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def percentile(xs: list[float], p: float) -> float | None:
    """Percentyl metodą interpolacji liniowej (jak numpy 'linear')."""
    if not xs:
        return None
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * p / 100
    f = math.floor(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def median(xs: list[float]) -> float | None:
    return percentile(xs, 50)


def stdev(xs: list[float]) -> float | None:
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def mad(xs: list[float]) -> float | None:
    """Mediana odchyleń bezwzględnych — odporna miara rozrzutu."""
    m = median(xs)
    if m is None:
        return None
    return median([abs(x - m) for x in xs])


def robust_z(x: float, xs: list[float]) -> float | None:
    m, d = median(xs), mad(xs)
    if m is None or not d:
        return None
    return 0.6745 * (x - m) / d


def linreg(points: list[tuple[float, float]]) -> tuple[float, float, float] | None:
    """Regresja liniowa: (nachylenie, wyraz wolny, R²)."""
    n = len(points)
    if n < 3:
        return None
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    sxx = sum((p[0] - mx) ** 2 for p in points)
    if sxx == 0:
        return None
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points)
    slope = sxy / sxx
    icpt = my - slope * mx
    ss_tot = sum((p[1] - my) ** 2 for p in points)
    ss_res = sum((p[1] - (slope * p[0] + icpt)) ** 2 for p in points)
    r2 = 1 - ss_res / ss_tot if ss_tot else 1.0
    return slope, icpt, r2


def series_of(window: list[tuple[float, dict]], metric: str) -> list[tuple[float, float]]:
    return [(ts, v[metric]) for ts, v in window if v.get(metric) is not None]


def values_of(window: list[tuple[float, dict]], metric: str) -> list[float]:
    return [v[metric] for _, v in window if v.get(metric) is not None]
