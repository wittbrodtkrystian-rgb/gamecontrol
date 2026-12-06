"""Rejestr adapterów telemetrii.

Tryb `live` NIGDY nie zawiera adaptera demonstracyjnego; tryb `demo` zawiera WYŁĄCZNIE adapter demo
(plus pomiar zasobów samego agenta). Dzięki temu dane syntetyczne nie mieszają się z rzeczywistymi.
"""
from __future__ import annotations

from .base import Inventory, ProbeResult, TelemetryAdapter
from .demo_adapter import SCENARIOS, DemoAdapter
from .engine import HardwareEngine
from .lhm_adapter import LhmAdapter
from .nvml_adapter import NvmlAdapter
from .psutil_adapter import PsutilAdapter
from .smart_adapter import SmartAdapter

#: Źródła planowane — pokazywane w UI jako "planowane", bez udawania działania.
PLANNED_SOURCES = [
    {"id": "adlx", "name": "AMD ADLX", "note": "Wymaga natywnego mostka C++/Rust; dane AMD GPU obecnie przez LibreHardwareMonitor."},
    {"id": "perfcounters", "name": "Windows Performance Counters", "note": "Obciążenie silników GPU per proces (wykrywanie gier)."},
    {"id": "wmi_thermal", "name": "WMI MSAcpi_ThermalZone", "note": "Awaryjne odczyty ACPI — często niedokładne, tylko jako fallback."},
]


def build_adapters(mode: str, settings) -> list[TelemetryAdapter]:
    if mode == "demo":
        return [DemoAdapter()]
    adapters: list[TelemetryAdapter] = [PsutilAdapter(), LhmAdapter(settings.lhm_http_url), NvmlAdapter()]
    if settings.smart_enabled:
        s = SmartAdapter()
        s.min_interval = float(settings.smart_interval_s)
        adapters.append(s)
    return adapters


__all__ = [
    "DemoAdapter", "HardwareEngine", "Inventory", "LhmAdapter", "NvmlAdapter", "PLANNED_SOURCES", "ProbeResult",
    "PsutilAdapter", "SCENARIOS", "SmartAdapter", "TelemetryAdapter", "build_adapters",
]
