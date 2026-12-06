from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from thermomind_agent.api.app import create_app
from thermomind_agent.config import Settings
from thermomind_agent.core.runtime import Runtime
from thermomind_agent.core.selfcheck import main_check, render_text, run_check
from thermomind_agent.hardware.base import Inventory, ProbeResult, TelemetryAdapter, reading
from thermomind_agent.models import Component as C
from thermomind_agent.models import SensorKind as K


class FakeAdapter(TelemetryAdapter):
    id, name, priority = "fake", "Fake", 50

    def __init__(self, detail: str = "ok") -> None:
        self.detail = detail

    def probe(self) -> ProbeResult:
        return ProbeResult(True, self.detail)

    def inventory(self) -> Inventory:
        return Inventory(cpu_name="Test CPU 9000")

    def read(self):
        return [reading("cpu.temp", C.cpu, K.temperature, "CPU", 55.5, "°C", "fake"),
                reading("cpu.power", C.cpu, K.power, "CPU power", None, "W", "fake"),
                reading("fan.cpu", C.fan, K.fan, "Fan CPU", 1200, "RPM", "fake")]


class BrokenAdapter(FakeAdapter):
    id, name = "broken", "Broken"

    def probe(self) -> ProbeResult:
        return ProbeResult(False, "źródło niedostępne")


async def test_report_lists_coverage_and_missing_values():
    rep = await run_check(Settings(), samples=2, interval=0, adapters=[FakeAdapter(), BrokenAdapter()])
    cov = {c["id"]: c["ok"] for c in rep["coverage"]}
    assert cov["cpu.temp"] and cov["fan.*"]
    assert not cov["cpu.power"] and not cov["gpu.temp"]  # None to brak danych, nie zero
    assert rep["metrics"]["cpu.power"]["last"] is None and rep["metrics"]["cpu.power"]["valid"] == 0
    assert rep["metrics"]["cpu.temp"] == {**rep["metrics"]["cpu.temp"], "last": 55.5, "valid": 2, "of": 2}
    assert rep["inventory"]["cpu_name"] == "Test CPU 9000"
    states = {a["id"]: a["available"] for a in rep["adapters"]}
    assert states == {"fake": True, "broken": False}
    text = render_text(rep)
    assert "[DZIAŁA ] Fake" in text and "[BRAK   ] Broken" in text and "BRAK  Moc CPU (cpu.power)" in text


async def test_report_redacts_home_and_username(monkeypatch):
    home = str(Path.home())
    monkeypatch.setenv("USERNAME", "jankowalski")
    rep = await run_check(Settings(), samples=1, interval=0,
                          adapters=[FakeAdapter(detail=f"plik {home}/lhm/x.json, konto jankowalski")])
    blob = json.dumps(rep, ensure_ascii=False)
    assert home not in blob and "jankowalski" not in blob
    assert "plik ~/lhm/x.json" in blob


def test_main_check_writes_reports(tmp_path, monkeypatch):
    async def fake_run(settings, **kw):
        return await run_check(settings, samples=1, interval=0, adapters=[FakeAdapter()])

    monkeypatch.setattr("thermomind_agent.core.selfcheck.run_check", fake_run)
    assert main_check(tmp_path, Settings()) == 0
    assert len(list(tmp_path.glob("thermomind-check-*.txt"))) == 1
    js = next(tmp_path.glob("thermomind-check-*.json"))
    assert json.loads(js.read_text(encoding="utf-8"))["metrics"]["cpu.temp"]["last"] == 55.5


def test_root_without_built_ui_explains_how_to_build(tmp_path):
    rt = Runtime("demo", tmp_path)
    c = TestClient(create_app(rt, "t" * 43, None, {"127.0.0.1"}, manage_lifecycle=False), base_url="http://127.0.0.1:8765")
    r = c.get("/")
    assert r.status_code == 503 and "npm run build" in r.text
    assert "t" * 43 not in r.text and "<script" not in r.text
