"""Kontrakt adaptera telemetrii.

Każde źródło danych (LibreHardwareMonitor, NVML, psutil, SMART, PresentMon, demo) implementuje
`TelemetryAdapter`. Silnik (`HardwareEngine`) nie zna szczegółów źródeł — dodanie nowego źródła
polega na napisaniu klasy i zarejestrowaniu jej w `hardware/__init__.py`.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..models import Component, Reading, SensorKind


@dataclass
class ProbeResult:
    available: bool
    detail: str


@dataclass
class Inventory:
    """Opis sprzętu wykryty przez adaptery — wykorzystywany do doboru progów."""

    cpu_name: str | None = None
    gpu_names: list[str] = field(default_factory=list)
    ram_total_gb: float | None = None
    os: str | None = None
    storage: dict[str, str] = field(default_factory=dict)  # klucz metryki -> model dysku
    storage_types: dict[str, str] = field(default_factory=dict)  # klucz -> nvme|ssd|hdd

    def merge(self, other: "Inventory") -> None:
        self.cpu_name = self.cpu_name or other.cpu_name
        for g in other.gpu_names:
            if g not in self.gpu_names:
                self.gpu_names.append(g)
        self.ram_total_gb = self.ram_total_gb or other.ram_total_gb
        self.os = self.os or other.os
        for k, v in other.storage.items():
            self.storage.setdefault(k, v)
        for k, v in other.storage_types.items():
            self.storage_types.setdefault(k, v)

    def to_dict(self) -> dict:
        return {
            "cpu_name": self.cpu_name,
            "gpu_names": self.gpu_names,
            "ram_total_gb": self.ram_total_gb,
            "os": self.os,
            "storage": self.storage,
            "storage_types": self.storage_types,
        }


class TelemetryAdapter(ABC):
    id: str = "base"
    name: str = "Base"
    #: wyższy priorytet wygrywa, gdy kilka adapterów raportuje ten sam identyfikator
    priority: int = 50
    #: minimalny odstęp między odczytami (s) — wolne źródła (SMART) czytane rzadziej
    min_interval: float = 0.0

    @abstractmethod
    def probe(self) -> ProbeResult:
        """Sprawdza dostępność źródła. Nie może rzucać wyjątków."""

    @abstractmethod
    def read(self) -> list[Reading]:
        """Odczyt blokujący — silnik wywołuje go w puli wątków z limitem czasu."""

    def inventory(self) -> Inventory:
        return Inventory()

    def close(self) -> None:  # pragma: no cover - domyślnie nic
        return None


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s or "x"


def reading(
    id: str,
    component: Component,
    kind: SensorKind,
    label: str,
    value: float | None,
    unit: str,
    source: str,
    hardware: str | None = None,
    quality: str = "measured",
) -> Reading:
    v = None if value is None else float(value)
    if v is not None and (v != v or v in (float("inf"), float("-inf"))):  # NaN/inf -> brak danych
        v = None
    return Reading(
        id=id, component=component, kind=kind, label=label, value=v, unit=unit,
        source=source, hardware=hardware, quality=quality,  # type: ignore[arg-type]
    )
