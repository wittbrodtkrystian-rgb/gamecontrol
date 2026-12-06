"""Autodiagnostyka źródeł danych: `python -m thermomind_agent --check`.

Sprawdza każdy adapter, wykonuje kilka prawdziwych odczytów i zapisuje raport, który użytkownik może przesłać
przy zgłaszaniu problemu. Raport NIE zawiera nazwy komputera, nazwy użytkownika, ścieżek domowych, numerów seryjnych
ani tokenu — tylko nazwy modeli sprzętu, listę metryk i ich wartości.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import platform
import re
import shutil
import sys
import time
from pathlib import Path

from .. import __version__
from ..config import Settings
from ..gaming.presentmon import PresentMonRunner
from ..hardware import PLANNED_SOURCES, build_adapters
from ..hardware.engine import HardwareEngine

# Metryki, od których zależą widżety i reguły AI Doctor — raport pokazuje, których brakuje.
KEY_METRICS: list[tuple[str, str]] = [
    ("cpu.temp", "Temperatura CPU"), ("cpu.load", "Obciążenie CPU"), ("cpu.load_max_core", "Najbardziej obciążony wątek"),
    ("cpu.clock", "Taktowanie CPU"), ("cpu.power", "Moc CPU"), ("cpu.voltage", "Napięcie CPU"),
    ("gpu.temp", "Temperatura GPU"), ("gpu.hotspot", "Hot Spot GPU"), ("gpu.vram_temp", "Temperatura VRAM"),
    ("gpu.load", "Obciążenie GPU"), ("gpu.clock", "Taktowanie GPU"), ("gpu.power", "Moc GPU"),
    ("gpu.fan", "Wentylator GPU"), ("gpu.vram_used", "Zajęta VRAM"), ("gpu.throttle_thermal", "Flaga throttlingu termicznego GPU"),
    ("mem.used", "Zajęta RAM"), ("mem.load", "Zajętość RAM"), ("system.uptime", "Czas pracy systemu"),
]
KEY_PREFIXES: list[tuple[str, str]] = [
    ("storage.", "Czujniki dysków"), ("mb.", "Czujniki płyty głównej"), ("fan.", "Wentylatory obudowy/CPU"),
]


def _is_admin() -> bool | None:
    try:
        if sys.platform == "win32":
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
        return os.geteuid() == 0
    except Exception:
        return None


def _redactor():
    """Usuwa z tekstu ścieżkę domową i nazwę użytkownika (np. w komunikatach błędów)."""
    home = str(Path.home())
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    pats = [re.escape(home), re.escape(home.replace("\\", "/"))]
    if len(user) >= 3:
        pats.append(rf"\b{re.escape(user)}\b")
    rx = re.compile("|".join(pats), re.IGNORECASE)

    def red(o):
        if isinstance(o, str):
            return rx.sub("~", o)
        if isinstance(o, dict):
            return {k: red(v) for k, v in o.items()}
        if isinstance(o, list):
            return [red(v) for v in o]
        return o

    return red


def environment(settings: Settings) -> dict:
    pm = PresentMonRunner(settings.presentmon_path)
    return {
        "thermomind": __version__,
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "python": platform.python_version(),
        "arch": platform.machine(),
        "admin": _is_admin(),
        "modules": {m: importlib.util.find_spec(m) is not None for m in ("psutil", "pynvml", "wmi", "keyring")},
        "smartctl_on_path": shutil.which("smartctl") is not None,
        "wevtutil": sys.platform == "win32" and shutil.which("wevtutil") is not None,
        "presentmon": {"configured": bool(settings.presentmon_path), "available": pm.available, "reason": pm.reason()},
        "lhm_url": settings.lhm_http_url,
    }


async def run_check(settings: Settings, samples: int = 3, interval: float = 1.0, adapters=None) -> dict:
    engine = HardwareEngine(adapters if adapters is not None else build_adapters("live", settings))
    t0 = time.perf_counter()
    await engine.probe_all()
    probe_ms = (time.perf_counter() - t0) * 1000
    seen: dict[str, dict] = {}
    for i in range(samples):
        for r in await engine.sample():
            m = seen.setdefault(r.id, {"label": r.label, "unit": r.unit, "source": r.source, "quality": r.quality,
                                       "hardware": r.hardware, "values": []})
            m["values"].append(r.value)
        if i < samples - 1:
            await asyncio.sleep(interval)
    metrics = {}
    for mid, m in sorted(seen.items()):
        vals = [v for v in m.pop("values") if v is not None]
        metrics[mid] = {**m, "last": vals[-1] if vals else None, "valid": len(vals), "of": samples}
    have = {k for k, v in metrics.items() if v["last"] is not None}
    coverage = [{"id": k, "label": lab, "ok": k in have} for k, lab in KEY_METRICS]
    coverage += [{"id": p + "*", "label": lab, "ok": any(h.startswith(p) for h in have)} for p, lab in KEY_PREFIXES]
    red = _redactor()
    return {
        "generated_at": time.time(),
        "environment": red(environment(settings)),
        "probe_ms": round(probe_ms, 1),
        "adapters": [red(a.model_dump()) for a in engine.statuses()],
        "planned_sources": PLANNED_SOURCES,
        "inventory": engine.inventory.to_dict(),
        "coverage": coverage,
        "metrics": red(metrics),
    }


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


def render_text(rep: dict) -> str:
    env = rep["environment"]
    yn = {True: "tak", False: "NIE", None: "?"}
    out = [
        f"ThermoMind AI {env['thermomind']} — raport autodiagnostyki źródeł danych",
        f"Wygenerowano: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(rep['generated_at']))}",
        "Raport nie zawiera nazwy komputera, użytkownika, ścieżek domowych, numerów seryjnych ani tokenu.",
        "",
        "== Środowisko ==",
        f"System:          {env['os']} [{env['arch']}]",
        f"Python:          {env['python']}",
        f"Administrator:   {yn[env['admin']]}",
        "Moduły:          " + ", ".join(f"{k}={yn[v]}" for k, v in env["modules"].items()),
        f"smartctl w PATH: {yn[env['smartctl_on_path']]}",
        f"wevtutil:        {yn[env['wevtutil']]}",
        f"PresentMon:      {env['presentmon']['reason']}",
        f"Adres LHM:       {env['lhm_url']}",
        "",
        f"== Adaptery (wykrywanie: {rep['probe_ms']} ms) ==",
    ]
    for a in rep["adapters"]:
        state = "DZIAŁA " if a["available"] else "BRAK   "
        ms = f" · odczyt {a['read_ms']:.1f} ms" if a.get("read_ms") is not None else ""
        out.append(f"[{state}] {a['name']} (priorytet {a['priority']}){ms}")
        out.append(f"          {a['detail']}")
        if a.get("last_error"):
            out.append(f"          błąd: {a['last_error']}")
    for p in rep["planned_sources"]:
        out.append(f"[PLAN   ] {p['name']} — {p['note']}")
    inv = rep["inventory"]
    out += ["", "== Sprzęt ==", f"CPU: {inv.get('cpu_name') or '—'}", f"GPU: {', '.join(inv.get('gpu_names') or []) or '—'}",
            f"RAM: {_fmt(inv.get('ram_total_gb'))} GB", f"Dyski: {', '.join((inv.get('storage') or {}).values()) or '—'}"]
    ok = sum(c["ok"] for c in rep["coverage"])
    out += ["", f"== Kluczowe pomiary ({ok}/{len(rep['coverage'])} dostępnych) =="]
    out += [f"  {'OK  ' if c['ok'] else 'BRAK'}  {c['label']} ({c['id']})" for c in rep["coverage"]]
    out += ["", f"== Wszystkie metryki ({len(rep['metrics'])}) ==", f"{'metryka':34} {'wartość':>12} {'jedn.':6} {'źródło':10} jakość / ważne"]
    for mid, m in rep["metrics"].items():
        out.append(f"{mid[:34]:34} {_fmt(m['last']):>12} {m['unit'][:6]:6} {m['source'][:10]:10} {m['quality']} {m['valid']}/{m['of']}")
    out += ["", "Wskazówki:"]
    tips = []
    names = {a["id"]: a for a in rep["adapters"]}
    if not names.get("lhm", {}).get("available") and env["os"].startswith("Windows"):
        tips.append("- Uruchom LibreHardwareMonitor jako administrator i włącz Options → Remote Web Server → Run (temperatury CPU, płyty, wentylatory).")
    if not env["smartctl_on_path"]:
        tips.append("- Zainstaluj smartmontools (smartctl), aby czytać SMART dysków; agent musi działać jako administrator.")
    if env["admin"] is False:
        tips.append("- Agent nie działa jako administrator — część czujników i SMART może być niedostępna.")
    if not env["presentmon"]["available"] and env["os"].startswith("Windows"):
        tips.append("- Do pomiaru FPS pobierz Intel PresentMon i wskaż PresentMon.exe w Ustawieniach → Źródła danych.")
    out += tips or ["- Brak — wszystkie podstawowe źródła działają."]
    return "\n".join(out) + "\n"


def main_check(data_dir: Path, settings: Settings, out_dir: Path | None = None) -> int:
    rep = asyncio.run(run_check(settings))
    text = render_text(rep)
    print(text)
    target = out_dir or data_dir
    target.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    txt, js = target / f"thermomind-check-{stamp}.txt", target / f"thermomind-check-{stamp}.json"
    txt.write_text(text, encoding="utf-8")
    js.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Zapisano raport: {txt}\n                 {js}")
    return 0
