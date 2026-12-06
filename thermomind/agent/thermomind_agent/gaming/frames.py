"""Analiza czasów klatek (frametime) — metryki zgodne z praktyką narzędzi benchmarkowych.

Definicje (udokumentowane w docs/GAMING.md):
  * Średnie FPS     = liczba klatek / łączny czas (średnia ważona czasem, nie średnia z FPS),
  * 1% Low FPS      = 1000 / 99. percentyl frametime (metoda percentylowa),
  * 0.1% Low FPS    = 1000 / 99.9. percentyl frametime,
  * mikroprzycięcie = klatka dłuższa niż max(2 × mediana lokalna, mediana lokalna + 8 ms),
                      odniesienie = maks. z median sąsiednich bloków po 30 klatek (odporne na zmianę sceny).
"""
from __future__ import annotations

from ..core.stats import median, percentile
from ..models import FrameStats

BLOCK = 30


def detect_stutters(ft: list[float]) -> list[int]:
    """Indeksy klatek-przycięć. Odniesieniem jest maksimum median sąsiednich bloków (po 30 klatek),
    dzięki czemu trwała zmiana poziomu FPS (np. nowa scena) nie jest liczona jako seria przycięć."""
    if not ft:
        return []
    last = max(0, len(ft) - BLOCK)  # niepełny ostatni blok liczony z ostatnich 30 klatek
    meds = [median(ft[min(i, last):min(i, last) + BLOCK]) or 0 for i in range(0, len(ft), BLOCK)]
    out: list[int] = []
    for b, m in enumerate(meds):
        ref = max(meds[max(0, b - 1):b + 2])
        thr = max(2 * ref, ref + 8)
        start = b * BLOCK
        out.extend(start + i for i, v in enumerate(ft[start:start + BLOCK]) if v > thr)
    return out


def compute_frame_stats(ft: list[float]) -> FrameStats:
    ft = [x for x in ft if x and x > 0]
    n = len(ft)
    if n == 0:
        return FrameStats(frames=0, duration_s=0, avg_fps=None, p1_low_fps=None, p01_low_fps=None, median_frametime_ms=None,
                          p99_frametime_ms=None, p999_frametime_ms=None, max_frametime_ms=None, stutter_count=0, stutter_pct=0)
    total = sum(ft)
    p99 = percentile(ft, 99)
    p999 = percentile(ft, 99.9)
    st = detect_stutters(ft)
    return FrameStats(
        frames=n, duration_s=round(total / 1000, 3), avg_fps=round(1000 * n / total, 2),
        p1_low_fps=round(1000 / p99, 2) if p99 else None, p01_low_fps=round(1000 / p999, 2) if p999 else None,
        median_frametime_ms=round(median(ft) or 0, 3), p99_frametime_ms=round(p99 or 0, 3), p999_frametime_ms=round(p999 or 0, 3),
        max_frametime_ms=round(max(ft), 3), stutter_count=len(st), stutter_pct=round(100 * len(st) / n, 3),
    )


def fps_series(ft: list[float], bucket_s: float = 1.0) -> list[list[float]]:
    """FPS w kolejnych przedziałach czasu (do wykresów sesji)."""
    out: list[list[float]] = []
    t = 0.0
    acc_t = 0.0
    acc_n = 0
    for x in ft:
        acc_t += x / 1000
        acc_n += 1
        if acc_t >= bucket_s:
            t += acc_t
            out.append([round(t, 2), round(acc_n / acc_t, 1)])
            acc_t, acc_n = 0.0, 0
    return out


def histogram(ft: list[float], edges: tuple[float, ...] = (4, 8, 12, 16.7, 20, 25, 33.3, 50, 100)) -> list[dict]:
    counts = [0] * (len(edges) + 1)
    for x in ft:
        i = 0
        while i < len(edges) and x > edges[i]:
            i += 1
        counts[i] += 1
    labels = [f"≤{edges[0]}"] + [f"{edges[i - 1]}–{edges[i]}" for i in range(1, len(edges))] + [f">{edges[-1]}"]
    return [{"bucket": lab, "count": c} for lab, c in zip(labels, counts)]
