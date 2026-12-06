"""Progi temperatur zależne od modelu sprzętu.

Źródła (stan wiedzy, do okresowej weryfikacji z kartami katalogowymi producentów):
  * Intel Core 12.–14. gen.: TjMax 100 °C; Core Ultra 200S: 105 °C.
  * AMD Ryzen 7000/9000 (desktop): Tjmax 95 °C — procesor celowo pracuje przy tej temperaturze pod pełnym
    obciążeniem (algorytm Precision Boost); modele X3D: 89 °C. Ryzen 5000: 90 °C (5600X: 95 °C). Ryzen 3000: 95 °C.
  * NVIDIA GPU Boost zaczyna obniżać taktowania typowo ok. 83 °C (zależnie od modelu), maks. ~90–93 °C.
  * AMD Radeon: Junction (Hot Spot) do 110 °C wg AMD. Pamięci GDDR6X: ograniczanie ok. 105–110 °C.
  * NVMe: typowe dławienie 70–80 °C; HDD: typowa maks. temperatura pracy 55–60 °C.
Gdy model jest nieznany, używane są progi ogólne, a diagnoza ma niższą pewność.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ThermalLimit:
    warn: float
    critical: float
    tjmax: float | None
    source: str  # "vendor" (tabela modeli) | "generic" (próg ogólny)
    note: str = ""
    #: procesor projektowo pracuje przy tjmax pod obciążeniem (np. Ryzen 7000)
    runs_at_limit_by_design: bool = False


def _cpu(tj: float, note: str, by_design: bool = False) -> ThermalLimit:
    return ThermalLimit(warn=tj - 8, critical=tj - 2, tjmax=tj, source="vendor", note=note, runs_at_limit_by_design=by_design)


def cpu_limits(name: str | None) -> ThermalLimit:
    n = (name or "").lower()
    if "ryzen" in n:
        if re.search(r"\b[79]\d{3}x3d\b", n):
            return _cpu(89, "AMD Ryzen 7000/9000 X3D — Tjmax 89 °C", by_design=True)
        if re.search(r"\b[79]\d{3}[a-z0-9]*\b", n) and not re.search(r"\b[79]\d{3}[hu]s?\b", n):
            return _cpu(95, "AMD Ryzen 7000/9000 — Tjmax 95 °C, praca przy limicie pod obciążeniem jest projektowa", by_design=True)
        if re.search(r"\b5600x?\b", n):
            return _cpu(95, "AMD Ryzen 5 5600/5600X — Tjmax 95 °C")
        if re.search(r"\b5\d{3}[a-z0-9]*\b", n) and not re.search(r"\b5\d{3}[hu]s?\b", n):
            return _cpu(90, "AMD Ryzen 5000 — Tjmax 90 °C")
        if re.search(r"\b3\d{3}[a-z0-9]*\b", n):
            return _cpu(95, "AMD Ryzen 3000 — Tjmax 95 °C")
        return ThermalLimit(85, 93, 95, "generic", "AMD Ryzen (model nierozpoznany) — próg ogólny")
    if "intel" in n or re.search(r"\bcore\b", n):
        if re.search(r"ultra [579] 2\d{2}", n):
            return _cpu(105, "Intel Core Ultra 200S — TjMax 105 °C")
        if re.search(r"i[3579]-1[234]\d{3}", n):
            return _cpu(100, "Intel Core 12.–14. gen. — TjMax 100 °C")
        return ThermalLimit(88, 97, 100, "generic", "Intel (model nierozpoznany) — przyjęto TjMax 100 °C")
    return ThermalLimit(85, 95, None, "generic", "Nieznany procesor — próg ogólny")


@dataclass(frozen=True)
class GpuLimits:
    core: ThermalLimit
    hotspot: ThermalLimit
    vram: ThermalLimit


def gpu_limits(name: str | None) -> GpuLimits:
    n = (name or "").lower()
    if "nvidia" in n or "geforce" in n or "rtx" in n or "gtx" in n:
        return GpuLimits(
            ThermalLimit(83, 90, 93, "vendor", "NVIDIA GPU Boost obniża taktowania od ok. 83 °C (zależnie od modelu)"),
            ThermalLimit(95, 105, None, "generic", "Hot Spot: typowo do ~15–20 °C powyżej temperatury rdzenia"),
            ThermalLimit(95, 104, 110, "vendor", "GDDR6X: ograniczanie ok. 105–110 °C"),
        )
    if "radeon" in n or n.startswith("amd"):
        return GpuLimits(
            ThermalLimit(85, 95, None, "generic", "AMD Radeon — temperatura krawędziowa (Edge)"),
            ThermalLimit(100, 108, 110, "vendor", "AMD: Junction (Hot Spot) do 110 °C"),
            ThermalLimit(95, 104, None, "generic", "Pamięć VRAM — próg ogólny"),
        )
    return GpuLimits(
        ThermalLimit(85, 95, None, "generic", "Nieznany GPU — próg ogólny"),
        ThermalLimit(100, 108, None, "generic", "Hot Spot — próg ogólny"),
        ThermalLimit(95, 104, None, "generic", "VRAM — próg ogólny"),
    )


def storage_limits(kind: str | None) -> ThermalLimit:
    if kind == "nvme":
        return ThermalLimit(70, 80, None, "generic", "NVMe: typowe dławienie 70–80 °C (zależnie od kontrolera)")
    if kind == "ssd":
        return ThermalLimit(60, 70, None, "generic", "SSD SATA: typowa maks. temperatura pracy 70 °C")
    if kind == "hdd":
        return ThermalLimit(50, 58, None, "generic", "HDD: typowa maks. temperatura pracy 55–60 °C")
    return ThermalLimit(60, 70, None, "generic", "Dysk nieznanego typu — próg ogólny")


def motherboard_limit(metric: str) -> ThermalLimit:
    if "vrm" in metric or "mos" in metric:
        return ThermalLimit(95, 110, None, "generic", "Sekcja zasilania (VRM) — próg ogólny")
    return ThermalLimit(75, 90, None, "generic", "Płyta główna — próg ogólny")
