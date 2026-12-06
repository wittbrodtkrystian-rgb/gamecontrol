"""Adapter LibreHardwareMonitor (Windows) — główne źródło temperatur, napięć i wentylatorów.

ThermoMind nie dołącza LHM (licencja MPL-2.0) — korzysta z jego interfejsów, gdy działa:
  1. WMI `root\\LibreHardwareMonitor` (LHM uruchomiony jako administrator),
  2. wbudowany serwer HTTP LHM (`Options → Remote Web Server`), plik `/data.json`.
Mapowanie nazw czujników LHM na identyfikatory kanoniczne jest wspólne dla obu ścieżek.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

import httpx

from ..models import Component as C, SensorKind as K
from .base import Inventory, ProbeResult, TelemetryAdapter, reading, slug

SRC = "lhm"

GROUP_TYPES = {
    "temperatures": "Temperature", "load": "Load", "clocks": "Clock", "powers": "Power",
    "voltages": "Voltage", "fans": "Fan", "controls": "Control", "data": "Data",
    "smalldata": "SmallData", "throughput": "Throughput", "levels": "Level", "currents": "Current",
}

IMAGE_KINDS = {
    "cpu.png": "cpu", "nvidia.png": "gpu", "ati.png": "gpu", "amd.png": "gpu", "intel.png": "gpu",
    "ram.png": "memory", "mainboard.png": "motherboard", "chip.png": "motherboard",
    "hdd.png": "storage", "battery.png": "battery",
}


@dataclass
class LhmSensor:
    hw_id: str
    hw_name: str
    hw_kind: str  # cpu|gpu|memory|motherboard|storage|battery|other
    sensor_type: str
    name: str
    value: float | None


def kind_from_identifier(identifier: str) -> str:
    i = identifier.lower()
    if re.match(r"^/(intelcpu|amdcpu|cpu)\b", i):
        return "cpu"
    if re.match(r"^/(gpu-|nvidiagpu|atigpu|amdgpu|intelgpu)", i):
        return "gpu"
    if i.startswith("/ram") or i.startswith("/memory"):
        return "memory"
    if i.startswith("/lpc") or i.startswith("/mainboard") or i.startswith("/motherboard") or i.startswith("/superio"):
        return "motherboard"
    if re.match(r"^/(nvme|hdd|ssd|storage)", i):
        return "storage"
    if i.startswith("/battery"):
        return "battery"
    return "other"


def storage_type(identifier: str, name: str) -> str:
    i, n = identifier.lower(), name.lower()
    if "nvme" in i or "nvme" in n:
        return "nvme"
    if "ssd" in i or "ssd" in n:
        return "ssd"
    return "hdd"


def parse_value(raw) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    m = re.search(r"-?[\d\s .,]+", str(raw))
    if not m:
        return None
    s = m.group(0).replace(" ", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_data_json(tree: dict) -> list[LhmSensor]:
    """Spłaszcza drzewo `data.json` z serwera HTTP LibreHardwareMonitor."""
    out: list[LhmSensor] = []

    def hw_kind_of(node: dict) -> str | None:
        img = str(node.get("ImageURL", "")).rsplit("/", 1)[-1].lower()
        if img in IMAGE_KINDS:
            return IMAGE_KINDS[img]
        hid = node.get("HardwareId") or ""
        return kind_from_identifier(hid) if hid else None

    def walk(node: dict, hw: tuple[str, str, str] | None, group: str | None) -> None:
        children = node.get("Children") or []
        text = str(node.get("Text", ""))
        if "Value" in node and not children and hw and (group or node.get("Type")):
            stype = node.get("Type") or group or ""
            out.append(LhmSensor(hw[0], hw[1], hw[2], str(stype), text, parse_value(node.get("Value"))))
            return
        kind = hw_kind_of(node)
        if kind is not None and text:
            hid = node.get("HardwareId") or f"/{kind}/{slug(text)}"
            hw_next = (hid, text, kind)
            # chip SuperIO pod płytą główną dziedziczy rodzaj "motherboard"
            for ch in children:
                walk(ch, hw_next, None)
            return
        g = GROUP_TYPES.get(text.lower().replace(" ", ""))
        for ch in children:
            walk(ch, hw, g or group)

    walk(tree, None, None)
    return out


def _pick(sensors: list[LhmSensor], stype: str, *names: str) -> LhmSensor | None:
    for n in names:
        for s in sensors:
            if s.sensor_type.lower() == stype.lower() and s.name.lower() == n and s.value is not None:
                return s
    return None


def map_lhm(sensors: list[LhmSensor]) -> tuple[list, Inventory]:
    """Zamienia czujniki LHM na odczyty kanoniczne + inwentarz sprzętu."""
    inv = Inventory()
    out = []
    by_hw: dict[str, list[LhmSensor]] = {}
    hw_meta: dict[str, tuple[str, str]] = {}
    for s in sensors:
        by_hw.setdefault(s.hw_id, []).append(s)
        hw_meta[s.hw_id] = (s.hw_name, s.hw_kind)

    gpu_index = 0
    storage_seen: set[str] = set()
    for hw_id, ss in by_hw.items():
        name, kind = hw_meta[hw_id]
        if kind == "cpu":
            inv.cpu_name = inv.cpu_name or name
            t = _pick(ss, "Temperature", "cpu package", "core (tctl/tdie)", "tdie", "tctl", "core max", "core average")
            if t:
                out.append(reading("cpu.temp", C.cpu, K.temperature, f"CPU — temperatura ({t.name})", t.value, "°C", SRC, name))
            l = _pick(ss, "Load", "cpu total")
            if l:
                out.append(reading("cpu.load", C.cpu, K.load, "CPU — obciążenie", l.value, "%", SRC, name))
            lm = _pick(ss, "Load", "cpu core max")
            if lm:
                out.append(reading("cpu.load_max_core", C.cpu, K.load, "CPU — najbardziej obciążony wątek", lm.value, "%", SRC, name))
            clocks = [s.value for s in ss if s.sensor_type.lower() == "clock" and re.match(r"(cpu )?core #\d+$", s.name.lower()) and s.value]
            avg = _pick(ss, "Clock", "cores (average)")
            if avg:
                out.append(reading("cpu.clock", C.cpu, K.clock, "CPU — taktowanie (średnie)", avg.value, "MHz", SRC, name))
            elif clocks:
                out.append(reading("cpu.clock", C.cpu, K.clock, "CPU — taktowanie (średnie)", sum(clocks) / len(clocks), "MHz", SRC, name, "derived"))
            p = _pick(ss, "Power", "cpu package", "package")
            if p:
                out.append(reading("cpu.power", C.cpu, K.power, "CPU — pobór mocy", p.value, "W", SRC, name))
            v = _pick(ss, "Voltage", "cpu core", "core (svi2 tfn)", "core (svi3 tfn)", "core vid", "vcore")
            if v:
                out.append(reading("cpu.voltage", C.cpu, K.voltage, "CPU — napięcie rdzenia", v.value, "V", SRC, name))
        elif kind == "gpu":
            if name not in inv.gpu_names:
                inv.gpu_names.append(name)
            px = "gpu" if gpu_index == 0 else f"gpu{gpu_index}"
            gpu_index += 1
            for stype, names, suffix, label, unit, k in (
                ("Temperature", ("gpu core", "gpu temperature"), "temp", "GPU — temperatura", "°C", K.temperature),
                ("Temperature", ("gpu hot spot", "gpu hotspot"), "hotspot", "GPU — Hot Spot", "°C", K.temperature),
                ("Temperature", ("gpu memory junction", "gpu memory"), "vram_temp", "GPU — temperatura VRAM", "°C", K.temperature),
                ("Load", ("gpu core",), "load", "GPU — obciążenie", "%", K.load),
                ("Clock", ("gpu core",), "clock", "GPU — taktowanie rdzenia", "MHz", K.clock),
                ("Clock", ("gpu memory",), "mem_clock", "GPU — taktowanie pamięci", "MHz", K.clock),
                ("Power", ("gpu package", "gpu power", "gpu core"), "power", "GPU — pobór mocy", "W", K.power),
                ("Voltage", ("gpu core",), "voltage", "GPU — napięcie", "V", K.voltage),
                ("Fan", ("gpu fan", "gpu fan 1"), "fan_rpm", "GPU — wentylator", "RPM", K.fan),
                ("Control", ("gpu fan", "gpu fan 1"), "fan", "GPU — wentylator (sterowanie)", "%", K.load),
            ):
                s = _pick(ss, stype, *names)
                if s:
                    out.append(reading(f"{px}.{suffix}", C.gpu, k, label, s.value, unit, SRC, name))
            used = _pick(ss, "SmallData", "gpu memory used", "d3d dedicated memory used")
            total = _pick(ss, "SmallData", "gpu memory total")
            if used:
                out.append(reading(f"{px}.vram_used", C.gpu, K.data, "VRAM — użyta", used.value / 1024, "GB", SRC, name))
            if total:
                out.append(reading(f"{px}.vram_total", C.gpu, K.data, "VRAM — całkowita", total.value / 1024, "GB", SRC, name))
            if used and total and total.value:
                out.append(reading(f"{px}.vram_load", C.gpu, K.load, "VRAM — wykorzystanie", 100 * used.value / total.value, "%", SRC, name, "derived"))
        elif kind == "memory":
            l = _pick(ss, "Load", "memory", "physical memory")
            if l:
                out.append(reading("mem.load", C.memory, K.load, "RAM — wykorzystanie", l.value, "%", SRC, name))
            u = _pick(ss, "Data", "memory used", "physical memory used")
            a = _pick(ss, "Data", "memory available", "physical memory available")
            if u:
                out.append(reading("mem.used", C.memory, K.data, "RAM — użyte", u.value, "GB", SRC, name))
            if u and a:
                total = u.value + a.value
                inv.ram_total_gb = round(total, 1)
                out.append(reading("mem.total", C.memory, K.data, "RAM — całkowita", total, "GB", SRC, name, "derived"))
        elif kind == "storage":
            key = slug(name)[:24]
            base = key
            i = 2
            while key in storage_seen:
                key = f"{base}_{i}"
                i += 1
            storage_seen.add(key)
            inv.storage[key] = name
            inv.storage_types[key] = storage_type(hw_id, name)
            t = next((s for s in ss if s.sensor_type.lower() == "temperature" and s.value is not None), None)
            if t:
                out.append(reading(f"storage.{key}.temp", C.storage, K.temperature, f"{name} — temperatura", t.value, "°C", SRC, name))
            life = _pick(ss, "Level", "remaining life", "available spare")
            if life:
                out.append(reading(f"storage.{key}.life", C.storage, K.level, f"{name} — pozostała żywotność (wg dysku)", life.value, "%", SRC, name))
        elif kind == "motherboard":
            for s in ss:
                st = s.sensor_type.lower()
                if s.value is None:
                    continue
                key = slug(s.name)
                if st == "temperature":
                    out.append(reading(f"mb.{key}.temp", C.motherboard, K.temperature, f"Płyta — {s.name}", s.value, "°C", SRC, name))
                elif st == "fan":
                    out.append(reading(f"fan.{key}", C.fan, K.fan, f"Wentylator — {s.name}", s.value, "RPM", SRC, name))
                elif st == "voltage" and re.search(r"\+12|\+5|\+3\.?3|vcore|12v|5v|3\.3v", s.name.lower()):
                    out.append(reading(f"mb.{key}.voltage", C.motherboard, K.voltage, f"Napięcie — {s.name}", s.value, "V", SRC, name))
        elif kind == "battery":
            lv = _pick(ss, "Level", "charge level")
            if lv:
                out.append(reading("battery.level", C.battery, K.level, "Bateria — poziom", lv.value, "%", SRC, name))
            dg = _pick(ss, "Level", "degradation level")
            if dg:
                out.append(reading("battery.wear", C.battery, K.level, "Bateria — zużycie", dg.value, "%", SRC, name))
    return out, inv


class LhmAdapter(TelemetryAdapter):
    id = "lhm"
    name = "LibreHardwareMonitor"
    priority = 60

    def __init__(self, http_url: str = "http://127.0.0.1:8085/data.json", timeout: float = 1.5) -> None:
        self.http_url = http_url
        self.timeout = timeout
        self._mode: str | None = None
        self._inv = Inventory()

    def _wmi_sensors(self) -> list[LhmSensor]:
        import pythoncom  # type: ignore[import-not-found]
        import wmi  # type: ignore[import-not-found]

        pythoncom.CoInitialize()
        try:
            c = wmi.WMI(namespace=r"root\LibreHardwareMonitor")
            hw = {h.Identifier: (h.Name, kind_from_identifier(h.Identifier)) for h in c.Hardware()}
            out = []
            for s in c.Sensor():
                hname, hkind = hw.get(s.Parent, (s.Parent, kind_from_identifier(s.Parent)))
                out.append(LhmSensor(s.Parent, hname, hkind, s.SensorType, s.Name, parse_value(s.Value)))
            return out
        finally:
            pythoncom.CoUninitialize()

    def _http_sensors(self) -> list[LhmSensor]:
        r = httpx.get(self.http_url, timeout=self.timeout)
        r.raise_for_status()
        return parse_data_json(r.json())

    def _sensors(self) -> list[LhmSensor]:
        if self._mode == "wmi":
            return self._wmi_sensors()
        if self._mode == "http":
            return self._http_sensors()
        raise RuntimeError("LibreHardwareMonitor niedostępny")

    def probe(self) -> ProbeResult:
        if sys.platform == "win32":
            try:
                if self._wmi_sensors():
                    self._mode = "wmi"
                    return ProbeResult(True, "WMI root\\LibreHardwareMonitor")
            except Exception:
                pass
        try:
            if self._http_sensors():
                self._mode = "http"
                return ProbeResult(True, f"HTTP {self.http_url}")
        except Exception:
            pass
        self._mode = None
        return ProbeResult(False, "Nie wykryto LibreHardwareMonitor (WMI ani serwer HTTP :8085). Uruchom LHM jako administrator.")

    def inventory(self) -> Inventory:
        return self._inv

    def read(self) -> list:
        readings, inv = map_lhm(self._sensors())
        self._inv = inv
        return readings
