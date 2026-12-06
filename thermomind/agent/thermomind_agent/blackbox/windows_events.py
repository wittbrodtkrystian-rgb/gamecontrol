"""Odczyt dziennika zdarzeń Windows (wevtutil) — nieoczekiwane wyłączenia, awarie aplikacji, błędy WHEA.

Działa tylko na Windows; na innych systemach `available` = False. Parser XML jest testowany na
przykładowych danych (tests/fixtures/wevtutil_*.xml).
"""
from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

NS = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}

SYSTEM_QUERY = ("*[System[(EventID=41 or EventID=6008 or EventID=1001 or Provider[@Name='Microsoft-Windows-WHEA-Logger'])"
                " and TimeCreated[@SystemTime>='{since}']]]")
APP_QUERY = "*[System[(EventID=1000 or EventID=1002) and TimeCreated[@SystemTime>='{since}']]]"

DESCRIPTIONS = {
    41: ("Kernel-Power 41: system uruchomił się ponownie bez poprawnego zamknięcia", "Kernel-Power 41: the system rebooted without cleanly shutting down"),
    6008: ("Poprzednie zamknięcie systemu było nieoczekiwane", "The previous system shutdown was unexpected"),
    1001: ("Raport błędu (BugCheck / Windows Error Reporting)", "Error report (BugCheck / Windows Error Reporting)"),
    1000: ("Awaria aplikacji: {app}", "Application crash: {app}"),
    1002: ("Aplikacja przestała odpowiadać: {app}", "Application hang: {app}"),
}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_system_time(raw: str) -> float:
    """SystemTime w formacie Windows, np. 2026-12-05T21:14:03.1234567Z (7 cyfr ułamka)."""
    s = raw.strip().rstrip("Z")
    if "." in s:
        main, frac = s.split(".", 1)
        s = f"{main}.{(frac + '000000')[:6]}"
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()


def parse_events_xml(xml_text: str, log: str, lang: str = "pl") -> list[dict]:
    text = xml_text.strip()
    if not text:
        return []
    if not text.startswith("<Events"):
        text = f"<Events>{text}</Events>"
    root = ET.fromstring(text)
    out = []
    for ev in root.findall("e:Event", NS):
        sysn = ev.find("e:System", NS)
        if sysn is None:
            continue
        eid = int((sysn.findtext("e:EventID", default="0", namespaces=NS) or "0").strip())
        prov = (sysn.find("e:Provider", NS).attrib.get("Name") if sysn.find("e:Provider", NS) is not None else "") or ""
        tc = sysn.find("e:TimeCreated", NS)
        ts_raw = tc.attrib.get("SystemTime") if tc is not None else None
        try:
            ts = parse_system_time(ts_raw or "")
        except ValueError:
            continue
        level = int(sysn.findtext("e:Level", default="0", namespaces=NS) or 0)
        data = [d.text or "" for d in ev.findall("e:EventData/e:Data", NS)]
        app = data[0] if data else "?"
        i = 0 if lang == "pl" else 1
        if "WHEA" in prov:
            summary = "Błąd sprzętowy WHEA (CPU/PCIe/pamięć)" if lang == "pl" else "WHEA hardware error (CPU/PCIe/memory)"
            kind = "whea"
        elif eid in DESCRIPTIONS:
            summary = DESCRIPTIONS[eid][i].format(app=app)
            kind = {41: "kernel_power", 6008: "unexpected_shutdown", 1001: "bugcheck", 1000: "app_crash", 1002: "app_hang"}[eid]
        else:
            summary = f"{prov} {eid}"
            kind = "other"
        out.append(dict(ts=ts, log=log, provider=prov, event_id=eid, level=level, kind=kind, app=app if eid in (1000, 1002) else None, summary=summary))
    out.sort(key=lambda e: e["ts"])
    return out


class WindowsEventSource:
    def __init__(self, runner=None) -> None:
        self._run = runner or self._wevtutil
        self.available = sys.platform == "win32" or runner is not None

    def _wevtutil(self, log: str, query: str) -> str:
        p = subprocess.run(["wevtutil", "qe", log, f"/q:{query}", "/f:xml", "/e:Events"], capture_output=True, text=True,
                           timeout=20, creationflags=0x08000000)
        return p.stdout

    def query(self, since: float, lang: str = "pl") -> list[dict]:
        if not self.available:
            return []
        out = []
        for log, q in (("System", SYSTEM_QUERY), ("Application", APP_QUERY)):
            try:
                out.extend(parse_events_xml(self._run(log, q.format(since=_iso(since))), log, lang))
            except Exception:
                continue
        out.sort(key=lambda e: e["ts"])
        return out
