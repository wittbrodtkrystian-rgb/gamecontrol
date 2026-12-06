from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from thermomind_agent.api.app import create_app
from thermomind_agent.config import LlmSettings
from thermomind_agent.core.runtime import Runtime
from thermomind_agent.doctor import llm
from thermomind_agent.doctor.engine import Context, Doctor
from thermomind_agent.export_schema import SCHEMA_PATH, build_schema
from thermomind_agent.hardware.base import Inventory
from thermomind_agent.hardware.psutil_adapter import PsutilAdapter

from .conftest import make_window

TOKEN = "t" * 43
H = {"X-ThermoMind-Token": TOKEN, "Host": "127.0.0.1:8765"}


def make_client(tmp_path, mode="demo", web_dist=None, adapters=None):
    rt = Runtime(mode, tmp_path, adapters=adapters)
    app = create_app(rt, TOKEN, web_dist, {"127.0.0.1", "localhost", "testserver"})
    return rt, TestClient(app, base_url="http://127.0.0.1:8765")


def test_security_host_origin_and_token(tmp_path):
    rt, c = make_client(tmp_path)
    with c:
        assert c.get("/api/health", headers={"Host": "127.0.0.1"}).status_code == 200
        assert c.get("/api/status", headers={"Host": "127.0.0.1"}).status_code == 401
        assert c.get("/api/status", headers={**H, "X-ThermoMind-Token": "wrong"}).status_code == 401
        assert c.get("/api/health", headers={"Host": "attacker.example"}).status_code == 403  # DNS rebinding
        assert c.get("/api/status", headers={**H, "Origin": "https://evil.example"}).status_code == 403
        r = c.get("/api/status", headers={**H, "Origin": "http://localhost:5173"})
        assert r.status_code == 200 and r.json()["mode"] == "demo"
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
        assert "access-control-allow-origin" not in r.headers


def test_snapshot_history_and_stats(tmp_path):
    rt, c = make_client(tmp_path)
    with c:
        for _ in range(3):
            c.portal.call(rt.tick)
            time.sleep(0.002)  # samples_raw: klucz = ts w ms; w pracy próbki dzieli ≥ 250 ms
        snap = c.get("/api/snapshot", headers=H).json()
        assert snap["mode"] == "demo" and any(r["id"] == "cpu.temp" for r in snap["readings"])
        assert snap["stats"]["cpu.temp"]["n"] >= 3
        h = c.get("/api/history?metrics=cpu.temp,gpu.temp&minutes=5", headers=H).json()
        assert h["series"]["cpu.temp"]
        assert c.get("/api/history?metrics=cpu.temp;drop table&minutes=5", headers=H).status_code == 422
        assert c.get("/api/history?metrics=cpu.temp&minutes=0", headers=H).status_code == 422
        assert c.post("/api/stats/reset", headers=H).json()["ok"]


def test_settings_validation_and_persistence(tmp_path):
    rt, c = make_client(tmp_path)
    with c:
        assert c.put("/api/settings", headers=H, json={"sample_interval_s": 0.01}).status_code == 422
        assert c.put("/api/settings", headers=H, json={"lhm_http_url": "http://10.0.0.5:8085/data.json"}).status_code == 422
        assert c.put("/api/settings", headers=H, json={"llm": {"base_url": "file:///etc/passwd"}}).status_code == 422
        r = c.put("/api/settings", headers=H, json={"sample_interval_s": 2, "language": "en", "llm": {"provider": "anthropic"}})
        assert r.status_code == 200 and r.json()["llm"]["provider"] == "anthropic" and r.json()["llm"]["enabled"] is False
    saved = json.loads((tmp_path / "settings.json").read_text())
    assert saved["sample_interval_s"] == 2 and saved["language"] == "en"


def test_demo_scenarios_only_in_demo(tmp_path):
    rt, c = make_client(tmp_path)
    with c:
        assert c.post("/api/gaming/scenarios/gpu_thermal", headers=H).json() == {"active": "gpu_thermal"}
        assert c.post("/api/gaming/scenarios/nope", headers=H).status_code == 404
        assert len(c.get("/api/gaming/scenarios", headers=H).json()["scenarios"]) >= 6
    rt2, c2 = make_client(tmp_path / "live", mode="live", adapters=[PsutilAdapter()])
    with c2:
        assert c2.post("/api/gaming/scenarios/gpu_thermal", headers=H).status_code == 409
        c2.portal.call(rt2.tick)
        snap = c2.get("/api/snapshot", headers=H).json()
        assert snap["mode"] == "live" and all(r["source"] != "demo" for r in snap["readings"])


def test_doctor_blackbox_and_exports(tmp_path):
    rt, c = make_client(tmp_path)
    with c:
        for _ in range(12):
            c.portal.call(rt.tick)
            time.sleep(0.002)  # samples_raw: klucz = ts w ms; w pracy próbki dzieli ≥ 250 ms
        d = c.get("/api/doctor?window_s=60&lang=en", headers=H).json()
        assert d["mode"] == "demo" and d["samples"] >= 12
        inc = c.post("/api/blackbox/incidents", headers=H, json={"note": "gra się zawiesiła"}).json()
        assert inc["kind"] == "manual" and inc["report"]["samples"] >= 12
        for fmt, ctype in (("md", "text/markdown"), ("html", "text/html"), ("json", "application/json")):
            r = c.get(f"/api/blackbox/incidents/{inc['id']}/export?format={fmt}", headers=H)
            assert r.status_code == 200 and r.headers["content-type"].startswith(ctype) and "attachment" in r.headers["content-disposition"]
        assert c.get("/api/blackbox/incidents/999/export", headers=H).status_code == 404
        tl = c.get("/api/blackbox/timeline?minutes=10", headers=H).json()
        assert tl["incidents"] and tl["series"]["cpu.temp"]
        st = c.get("/api/blackbox/status", headers=H).json()
        assert st["recording"] and st["max_data_loss_s"] == 5
        hr = c.get("/api/health-report", headers=H).json()
        assert "categories" in hr and hr["methodology_version"]
        assert c.get("/api/reports/periodic?days=7&format=md", headers=H).text.startswith("# Raport okresowy")


def test_websocket_requires_token_and_streams(tmp_path):
    rt, c = make_client(tmp_path)
    with c:
        c.portal.call(rt.tick)
        with pytest.raises(Exception):
            with c.websocket_connect("/ws/telemetry", headers={"Host": "127.0.0.1"}) as ws:
                ws.receive_text()
        with c.websocket_connect(f"/ws/telemetry?token={TOKEN}", headers={"Host": "127.0.0.1"}) as ws:
            first = json.loads(ws.receive_text())
            assert first["mode"] == "demo"
            ws.send_text(json.dumps({"type": "visibility", "hidden": True}))
            c.portal.call(rt.tick)
            assert json.loads(ws.receive_text())["ts"] > first["ts"]


def test_spa_token_injection_and_traversal(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<html><head><meta name="tm-token" content="" /></head></html>')
    (dist / "assets" / "a.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    rt, c = make_client(tmp_path / "data", web_dist=dist)
    with c:
        assert TOKEN in c.get("/", headers={"Host": "127.0.0.1"}).text
        assert c.get("/assets/a.js", headers={"Host": "127.0.0.1"}).text == "console.log(1)"
        assert "nope" not in c.get("/../secret.txt", headers={"Host": "127.0.0.1"}).text
        assert "nope" not in c.get("/%2e%2e/secret.txt", headers={"Host": "127.0.0.1"}).text
        assert c.get("/", headers={"Host": "evil.example"}).status_code == 403


def _report():
    w = make_window(60, cpu__temp=99, cpu__load=90)
    return Doctor().analyze(Context(window=w, inventory=Inventory(cpu_name="Intel(R) Core(TM) i7-13700K")))


async def test_llm_disabled_and_consent():
    with pytest.raises(llm.LlmError, match="wyłączona"):
        await llm.explain(_report(), LlmSettings(), "pl")
    with pytest.raises(llm.LlmError, match="zgody"):
        await llm.explain(_report(), LlmSettings(enabled=True, provider="openai", model="m"), "pl")


@pytest.mark.parametrize("provider,body", [
    ("ollama", {"message": {"content": "OK ollama"}}),
    ("openai", {"choices": [{"message": {"content": "OK openai"}}]}),
    ("anthropic", {"content": [{"type": "text", "text": "OK anthropic"}]}),
    ("gemini", {"candidates": [{"content": {"parts": [{"text": "OK gemini"}]}}]}),
])
async def test_llm_providers(provider, body, monkeypatch):
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["headers"], seen["json"] = str(req.url), req.headers, json.loads(req.content)
        return httpx.Response(200, json=body)

    if provider != "ollama":
        monkeypatch.setenv(llm.ENV_KEYS[provider], "sk-test")
    cfg = LlmSettings(enabled=True, provider=provider, model="m", cloud_consent=True)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        res = await llm.explain(_report(), cfg, "pl", {"cpu_name": "X", "hostname": "SECRET-PC"}, client=client)
    assert res["text"] == f"OK {provider}"
    assert "SECRET-PC" not in json.dumps(seen["json"])
    if provider == "anthropic":
        assert seen["headers"]["x-api-key"] == "sk-test" and seen["headers"]["anthropic-version"] == "2023-06-01"
        assert seen["url"].endswith("/v1/messages")
    if provider == "gemini":
        assert seen["headers"]["x-goog-api-key"] == "sk-test" and ":generateContent" in seen["url"]


async def test_llm_http_error_is_wrapped(monkeypatch):
    monkeypatch.setenv(llm.ENV_KEYS["openai"], "sk-test")
    cfg = LlmSettings(enabled=True, provider="openai", model="m", cloud_consent=True)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={}))) as client:
        with pytest.raises(llm.LlmError, match="HTTP 401"):
            await llm.explain(_report(), cfg, "pl", client=client)


def test_schema_contract_is_up_to_date():
    assert SCHEMA_PATH.is_file(), "uruchom: python -m thermomind_agent.export_schema"
    assert json.loads(SCHEMA_PATH.read_text(encoding="utf-8")) == build_schema(), "kontrakt zmieniony — wygeneruj schemat i zaktualizuj web/src/lib/types.ts"
