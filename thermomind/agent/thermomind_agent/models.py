"""Współdzielone modele danych agenta (kontrakt API, lustrzane typy w web/src/lib/types.ts).

Zmiana tych modeli wymaga regeneracji `shared/telemetry.schema.json`
(`python -m thermomind_agent.export_schema`) — pilnuje tego test `test_schema_contract`.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

Mode = Literal["live", "demo"]
Severity = Literal["info", "warning", "critical"]
Certainty = Literal["confirmed", "likely", "possible"]


class Component(str, Enum):
    cpu = "cpu"
    gpu = "gpu"
    memory = "memory"
    storage = "storage"
    motherboard = "motherboard"
    fan = "fan"
    battery = "battery"
    system = "system"
    game = "game"
    agent = "agent"


class SensorKind(str, Enum):
    temperature = "temperature"
    load = "load"
    clock = "clock"
    voltage = "voltage"
    power = "power"
    fan = "fan"
    data = "data"
    fps = "fps"
    frametime = "frametime"
    time = "time"
    level = "level"
    flag = "flag"


class Reading(BaseModel):
    """Pojedynczy odczyt czujnika. `value=None` oznacza brak danych (nigdy wartości zmyślonej)."""

    id: str
    component: Component
    kind: SensorKind
    label: str
    value: float | None
    unit: str
    source: str
    hardware: str | None = None
    # measured = odczyt czujnika; nominal = wartość nominalna (np. bazowe taktowanie z OS);
    # derived = obliczona z innych odczytów
    quality: Literal["measured", "nominal", "derived"] = "measured"


class AdapterStatus(BaseModel):
    id: str
    name: str
    available: bool
    detail: str
    priority: int
    read_ms: float | None = None
    last_error: str | None = None


class MetricStats(BaseModel):
    cur: float | None
    min: float | None
    max: float | None
    avg: float | None
    n: int


class Snapshot(BaseModel):
    ts: float
    mode: Mode
    readings: list[Reading]
    stats: dict[str, MetricStats] = Field(default_factory=dict)
    adapters: list[AdapterStatus] = Field(default_factory=list)


class Evidence(BaseModel):
    label: str
    value: str
    metric: str | None = None
    detail: str | None = None


class Diagnosis(BaseModel):
    id: str
    rule: str
    component: Component
    severity: Severity
    certainty: Certainty
    confidence: float = Field(ge=0, le=1)
    evidence_quality: str
    title: str
    description: str
    probable_cause: str
    evidence: list[Evidence]
    recommendations: list[str]
    alternatives: list[str]
    detected_at: float


class DoctorReport(BaseModel):
    generated_at: float
    mode: Mode
    window_s: float
    samples: int
    status: Literal["ok", "info", "warning", "critical", "insufficient_data"]
    engine: str = "deterministic+statistical"
    missing_metrics: list[str] = Field(default_factory=list)
    diagnoses: list[Diagnosis]
    notes: list[str] = Field(default_factory=list)


class Event(BaseModel):
    id: int | None = None
    ts: float
    type: str
    severity: Severity
    component: Component
    title: str
    metric: str | None = None
    value: float | None = None
    data: dict = Field(default_factory=dict)


class FrameStats(BaseModel):
    frames: int
    duration_s: float
    avg_fps: float | None
    p1_low_fps: float | None
    p01_low_fps: float | None
    median_frametime_ms: float | None
    p99_frametime_ms: float | None
    p999_frametime_ms: float | None
    max_frametime_ms: float | None
    stutter_count: int
    stutter_pct: float
