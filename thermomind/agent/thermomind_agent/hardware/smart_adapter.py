"""Adapter SMART oparty o smartmontools (`smartctl --json`).

Wymaga zainstalowanego smartctl i uprawnień administratora/roota. Odczyt jest wolny,
dlatego wykonywany rzadko (`min_interval`, domyślnie 10 min). Numery seryjne nie są
przechowywane ani wysyłane (prywatność).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass

from ..models import Component as C, SensorKind as K
from .base import Inventory, ProbeResult, TelemetryAdapter, reading, slug

SRC = "smart"


@dataclass
class SmartDevice:
    key: str
    model: str
    type: str  # nvme|ssd|hdd
    passed: bool | None
    temperature: float | None = None
    power_on_hours: float | None = None
    percentage_used: float | None = None
    available_spare: float | None = None
    spare_threshold: float | None = None
    media_errors: float | None = None
    critical_warning: int | None = None
    reallocated: float | None = None
    pending: float | None = None
    uncorrectable: float | None = None
    crc_errors: float | None = None
    unsafe_shutdowns: float | None = None
    error_log_entries: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def parse_smartctl(data: dict) -> SmartDevice:
    model = data.get("model_name") or data.get("model_family") or (data.get("device") or {}).get("name", "dysk")
    dev_type = (data.get("device") or {}).get("type", "")
    nv = data.get("nvme_smart_health_information_log")
    if nv is not None or dev_type == "nvme":
        kind = "nvme"
    elif data.get("rotation_rate") == 0 or "ssd" in str(model).lower():
        kind = "ssd"
    else:
        kind = "hdd"
    status = data.get("smart_status") or {}
    dev = SmartDevice(
        key=slug(str(model))[:24], model=str(model), type=kind,
        passed=status.get("passed") if "passed" in status else None,
        temperature=(data.get("temperature") or {}).get("current"),
        power_on_hours=(data.get("power_on_time") or {}).get("hours"),
    )
    if nv is not None:
        dev.percentage_used = nv.get("percentage_used")
        dev.available_spare = nv.get("available_spare")
        dev.spare_threshold = nv.get("available_spare_threshold")
        dev.media_errors = nv.get("media_errors")
        dev.critical_warning = nv.get("critical_warning")
        dev.unsafe_shutdowns = nv.get("unsafe_shutdowns")
        dev.error_log_entries = nv.get("num_err_log_entries")
        if dev.temperature is None:
            dev.temperature = nv.get("temperature")
    table = ((data.get("ata_smart_attributes") or {}).get("table")) or []
    raw = {a.get("id"): (a.get("raw") or {}).get("value") for a in table}
    if table:
        dev.reallocated = raw.get(5)
        dev.pending = raw.get(197)
        dev.uncorrectable = raw.get(198) if raw.get(198) is not None else raw.get(187)
        dev.crc_errors = raw.get(199)
        if dev.power_on_hours is None:
            dev.power_on_hours = raw.get(9)
        if dev.temperature is None and raw.get(194) is not None:
            dev.temperature = float(raw[194]) % 256  # dolny bajt = temperatura bieżąca
        ssd_life = next((a for a in table if a.get("id") in (231, 233, 202) and "life" in str(a.get("name", "")).lower()), None)
        if ssd_life is not None and ssd_life.get("value") is not None:
            dev.percentage_used = max(0, 100 - ssd_life["value"])
    return dev


class SmartAdapter(TelemetryAdapter):
    id = "smart"
    name = "SMART (smartmontools)"
    priority = 40
    min_interval = 600.0

    def __init__(self, binary: str | None = None, runner=None) -> None:
        self.binary = binary or shutil.which("smartctl")
        self._run = runner or self._subprocess
        self.devices: list[SmartDevice] = []

    def _subprocess(self, args: list[str]) -> dict:
        flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
        p = subprocess.run([self.binary, *args], capture_output=True, text=True, timeout=20, creationflags=flags)
        return json.loads(p.stdout or "{}")

    def probe(self) -> ProbeResult:
        if not self.binary and self._run == self._subprocess:
            return ProbeResult(False, "Nie znaleziono smartctl (zainstaluj smartmontools)")
        try:
            scan = self._run(["--scan-open", "--json"])
            devs = scan.get("devices") or []
            if not devs:
                return ProbeResult(False, "smartctl nie zwrócił dysków — uruchom agenta z uprawnieniami administratora")
            return ProbeResult(True, f"{len(devs)} dysk(i)")
        except Exception as e:
            return ProbeResult(False, f"Błąd smartctl: {type(e).__name__}")

    def inventory(self) -> Inventory:
        inv = Inventory()
        for d in self.devices:
            inv.storage[d.key] = d.model
            inv.storage_types[d.key] = d.type
        return inv

    def read(self) -> list:
        scan = self._run(["--scan-open", "--json"])
        devices = []
        for d in scan.get("devices") or []:
            args = ["-a", "--json", d["name"]]
            if d.get("type"):
                args[2:2] = ["-d", d["type"]]
            try:
                data = self._run(args)
            except Exception:
                continue
            if (data.get("smartctl") or {}).get("exit_status", 0) & 0b11:
                continue  # błąd otwarcia urządzenia / brak uprawnień
            devices.append(parse_smartctl(data))
        self.devices = devices
        out = []
        for d in devices:
            out.append(reading(f"storage.{d.key}.temp", C.storage, K.temperature, f"{d.model} — temperatura", d.temperature, "°C", SRC, d.model))
            if d.percentage_used is not None:
                out.append(reading(f"storage.{d.key}.life", C.storage, K.level, f"{d.model} — pozostała żywotność (wg dysku)", 100 - float(d.percentage_used), "%", SRC, d.model))
        return out
