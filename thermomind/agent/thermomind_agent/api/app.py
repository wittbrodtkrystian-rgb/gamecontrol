"""REST + WebSocket API agenta ThermoMind."""
from __future__ import annotations

import asyncio
import json
import platform
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Body, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field, ValidationError

from .. import __version__
from ..blackbox.report import render_html, render_markdown
from ..core.features import features
from ..core.runtime import Client, Runtime
from ..doctor import llm
from ..hardware import PLANNED_SOURCES, SCENARIOS
from ..health.score import compute_health, periodic_report, render_periodic_markdown
from .security import SecurityMiddleware

METRIC_RE = re.compile(r"^[a-z0-9_.]{1,64}$")
Lang = Literal["pl", "en"]


class IncidentIn(BaseModel):
    note: str | None = Field(None, max_length=1000)


class ExplainIn(BaseModel):
    window_s: float = Field(300, ge=30, le=7200)
    lang: Lang = "pl"


class KeyIn(BaseModel):
    provider: Literal["openai", "anthropic", "gemini"]
    key: str | None = Field(None, max_length=500)


def create_app(runtime: Runtime, token: str, web_dist: Path | None = None, allowed_hosts: set[str] | None = None,
               manage_lifecycle: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app):
        if manage_lifecycle:
            await runtime.start()
        yield
        if manage_lifecycle:
            await runtime.stop()

    app = FastAPI(title="ThermoMind Agent", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json")
    hosts = allowed_hosts or {"127.0.0.1", "localhost", "[::1]"}
    app.add_middleware(SecurityMiddleware, token=token, allowed_hosts=hosts)
    rt = runtime

    def lang_of(lang: str | None) -> str:
        return lang if lang in ("pl", "en") else rt.settings.language

    # --- status i telemetria -------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/status")
    def status() -> dict:
        return {
            "version": __version__, "mode": rt.mode, "platform": f"{platform.system()} {platform.release()}",
            "adapters": [a.model_dump() for a in rt.engine.statuses()], "planned_sources": PLANNED_SOURCES,
            "inventory": rt.engine.inventory.to_dict(), "resources": rt.resources(), "blackbox": rt.blackbox.status(),
            "features": features(), "stats_since": rt.stats.since,
        }

    @app.get("/api/snapshot")
    def snapshot():
        if rt.last is None:
            raise HTTPException(503, "Brak pierwszej próbki — spróbuj za chwilę")
        return JSONResponse(json.loads(rt.last.model_dump_json()))

    @app.post("/api/stats/reset")
    def reset_stats() -> dict:
        rt.stats.reset(time.time())
        return {"ok": True}

    @app.get("/api/history")
    def history(metrics: str = Query(..., max_length=1500), minutes: int = Query(60, ge=1, le=60 * 24 * 365),
                points: int = Query(400, ge=10, le=2000)) -> dict:
        ms = [m for m in metrics.split(",") if m]
        if not ms or len(ms) > 24 or not all(METRIC_RE.match(m) for m in ms):
            raise HTTPException(422, "Nieprawidłowa lista metryk")
        rt.writer.flush_sync()
        end = time.time()
        series = rt.db.series(ms, end - minutes * 60, end, rt.settings.raw_retention_hours * 3600, points)
        return {"metrics": ms, "from": end - minutes * 60, "to": end, "series": series, "labels": {m: rt.labels.get(m, m) for m in ms}}

    @app.get("/api/events")
    async def events(hours: float = Query(24, ge=0.1, le=24 * 90), limit: int = Query(300, ge=1, le=5000)) -> dict:
        await rt.writer.flush()
        end = time.time()
        return {"events": rt.db.events(end - hours * 3600, end, limit)}

    @app.websocket("/ws/telemetry")
    async def ws_telemetry(ws: WebSocket):
        await ws.accept()
        client = Client()
        rt.clients.add(client)
        if rt.last is not None:
            await ws.send_text(rt.last.model_dump_json())

        async def reader():
            while True:
                msg = await ws.receive_text()
                try:
                    data = json.loads(msg)
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("type") == "visibility":
                    client.visible = not bool(data.get("hidden"))

        rtask = asyncio.create_task(reader())
        try:
            while True:
                get = asyncio.create_task(client.queue.get())
                done, _ = await asyncio.wait({get, rtask}, return_when=asyncio.FIRST_COMPLETED)
                if rtask in done:
                    get.cancel()
                    break
                await ws.send_text(get.result())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            rtask.cancel()
            rt.clients.discard(client)

    # --- AI Doctor -----------------------------------------------------------------------
    @app.get("/api/doctor")
    def doctor(window_s: float = Query(300, ge=30, le=7200), lang: str | None = None):
        return rt.doctor_report(window_s, lang_of(lang))

    @app.get("/api/doctor/explain/preview")
    def explain_preview(window_s: float = Query(300, ge=30, le=7200), lang: str | None = None) -> dict:
        rep = rt.doctor_report(window_s, lang_of(lang))
        cfg = rt.settings.llm
        return {"provider": cfg.provider, "model": cfg.model, "enabled": cfg.enabled, "cloud": cfg.provider != "ollama",
                "consent": cfg.cloud_consent, "payload": llm.build_payload(rep, rt.engine.inventory.to_dict())}

    @app.post("/api/doctor/explain")
    async def explain(body: ExplainIn) -> dict:
        rep = rt.doctor_report(body.window_s, body.lang)
        try:
            return await llm.explain(rep, rt.settings.llm, body.lang, rt.engine.inventory.to_dict())
        except llm.LlmError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/llm/status")
    def llm_status() -> dict:
        return {"keys": {p: llm.get_api_key(p) is not None for p in llm.ENV_KEYS}, "defaults": llm.DEFAULT_MODELS}

    @app.put("/api/llm/key")
    def llm_key(body: KeyIn) -> dict:
        try:
            llm.set_api_key(body.provider, body.key)
        except llm.LlmError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True, "has_key": llm.get_api_key(body.provider) is not None}

    # --- Black Box -----------------------------------------------------------------------
    @app.get("/api/blackbox/status")
    def bb_status() -> dict:
        return rt.blackbox.status()

    @app.get("/api/blackbox/timeline")
    async def bb_timeline(minutes: int = Query(60, ge=5, le=60 * 24 * 7)) -> dict:
        await rt.writer.flush()
        end = time.time()
        start = end - minutes * 60
        ms = ["cpu.temp", "gpu.temp", "cpu.load", "gpu.load", "game.fps", "mem.load"]
        return {"from": start, "to": end, "series": rt.db.series(ms, start, end, rt.settings.raw_retention_hours * 3600, 500),
                "events": rt.db.events(start, end, 500), "incidents": [i for i in rt.db.incidents(200) if i["ts"] >= start]}

    @app.get("/api/blackbox/incidents")
    def bb_incidents() -> dict:
        return {"incidents": rt.db.incidents(200)}

    @app.post("/api/blackbox/incidents")
    async def bb_mark(body: IncidentIn = Body(default=IncidentIn())) -> dict:
        iid = await rt.mark_incident(body.note)
        return rt.db.incident(iid) or {}

    @app.get("/api/blackbox/incidents/{incident_id}")
    def bb_incident(incident_id: int) -> dict:
        inc = rt.db.incident(incident_id)
        if not inc:
            raise HTTPException(404, "Nie znaleziono incydentu")
        return inc

    @app.get("/api/blackbox/incidents/{incident_id}/export")
    def bb_export(incident_id: int, format: Literal["json", "md", "html"] = "json", lang: str | None = None):
        inc = rt.db.incident(incident_id)
        if not inc or not inc.get("report"):
            raise HTTPException(404, "Brak raportu dla incydentu")
        name = f"thermomind-incident-{incident_id}"
        lg = lang_of(lang)
        if format == "md":
            return PlainTextResponse(render_markdown(inc["report"], lg), media_type="text/markdown; charset=utf-8",
                                     headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
        if format == "html":
            return HTMLResponse(render_html(inc["report"], lg), headers={"Content-Disposition": f'attachment; filename="{name}.html"'})
        return Response(json.dumps(inc, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}.json"'})

    # --- Gaming --------------------------------------------------------------------------
    @app.get("/api/gaming/live")
    def gaming_live(lang: str | None = None) -> dict:
        return rt.gaming.live(lang_of(lang))

    @app.get("/api/gaming/sessions")
    def gaming_sessions() -> dict:
        return {"sessions": rt.db.game_sessions(200)}

    @app.get("/api/gaming/sessions/{sid}")
    def gaming_session(sid: int) -> dict:
        s = rt.db.game_session(sid)
        if not s:
            raise HTTPException(404, "Nie znaleziono sesji")
        return s

    @app.get("/api/gaming/compare")
    def gaming_compare(a: int, b: int) -> dict:
        sa, sb = rt.db.game_session(a), rt.db.game_session(b)
        if not sa or not sb:
            raise HTTPException(404, "Nie znaleziono sesji")
        return rt.gaming.compare(sa, sb)

    @app.post("/api/gaming/sessions/end")
    async def gaming_end() -> dict:
        sid = await asyncio.to_thread(rt.gaming.end_session)
        return {"saved_session_id": sid}

    @app.get("/api/gaming/scenarios")
    def scenarios(lang: str | None = None) -> dict:
        lg = lang_of(lang)
        return {"demo": rt.demo is not None, "active": rt.demo.scenario.id if rt.demo else None,
                "scenarios": [{"id": s.id, "title": s.title_pl if lg == "pl" else s.title_en,
                               "description": s.description_pl if lg == "pl" else s.description_en, "game": s.game,
                               "expected": list(s.expected)} for s in SCENARIOS.values()]}

    @app.post("/api/gaming/scenarios/{scenario_id}")
    async def start_scenario(scenario_id: str) -> dict:
        if rt.demo is None:
            raise HTTPException(409, "Scenariusze demonstracyjne są dostępne tylko w trybie DEMO")
        if scenario_id not in SCENARIOS:
            raise HTTPException(404, "Nieznany scenariusz")
        await asyncio.to_thread(rt.gaming.end_session)
        sc = rt.demo.set_scenario(scenario_id)
        rt.stats.reset(time.time())
        return {"active": sc.id}

    # --- Hardware Health i raporty --------------------------------------------------------
    @app.get("/api/health-report")
    async def health_report(lang: str | None = None) -> dict:
        await rt.writer.flush()
        return await asyncio.to_thread(compute_health, rt.db, rt.engine.inventory, rt.smart_devices, lang_of(lang))

    @app.get("/api/smart")
    def smart() -> dict:
        return {"devices": [d.to_dict() for d in rt.smart_devices],
                "available": bool(rt.smart_devices),
                "adapter": next((a.model_dump() for a in rt.engine.statuses() if a.id in ("smart", "demo")), None)}

    @app.get("/api/reports/periodic")
    async def periodic(days: int = Query(7, ge=1, le=365), format: Literal["json", "md"] = "json", lang: str | None = None):
        await rt.writer.flush()
        lg = lang_of(lang)
        r = await asyncio.to_thread(periodic_report, rt.db, rt.engine.inventory, rt.smart_devices, days, lg, rt.mode)
        if format == "md":
            return PlainTextResponse(render_periodic_markdown(r, lg), media_type="text/markdown; charset=utf-8",
                                     headers={"Content-Disposition": f'attachment; filename="thermomind-report-{days}d.md"'})
        return r

    # --- ustawienia ----------------------------------------------------------------------
    @app.get("/api/settings")
    def get_settings() -> dict:
        return rt.settings.model_dump()

    @app.put("/api/settings")
    def put_settings(patch: dict = Body(...)) -> dict:
        try:
            return rt.update_settings(patch).model_dump()
        except ValidationError as e:
            raise HTTPException(422, json.loads(e.json(include_url=False))) from e

    @app.get("/api/features")
    def get_features() -> dict:
        return features()

    # --- interfejs WWW (zbudowany web/dist) ----------------------------------------------
    if web_dist and (web_dist / "index.html").is_file():
        index_html = (web_dist / "index.html").read_text(encoding="utf-8")
        injected = index_html.replace('<meta name="tm-token" content="" />', f'<meta name="tm-token" content="{token}" />')
        root = web_dist.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith(("api/", "ws/")):
                raise HTTPException(404)
            if path:
                f = (root / path).resolve()
                if f.is_file() and root in f.parents:
                    return FileResponse(f, headers={"Cache-Control": "public, max-age=31536000, immutable"} if "/assets/" in f.as_posix() else None)
            return HTMLResponse(injected, headers={"Cache-Control": "no-store"})
    else:
        @app.get("/", include_in_schema=False)
        def no_ui():
            # bez skryptów i bez tokenu — tylko informacja, jak zbudować interfejs
            return HTMLResponse(NO_UI_HTML, status_code=503, headers={"Cache-Control": "no-store"})

    return app


NO_UI_HTML = """<!doctype html><html lang="pl"><meta charset="utf-8"><title>ThermoMind AI — brak interfejsu</title>
<body style="font-family:system-ui,sans-serif;background:#071321;color:#F1F5F9;max-width:640px;margin:10vh auto;padding:0 24px;line-height:1.6">
<h1 style="font-weight:600">ThermoMind AI — agent działa</h1>
<p>Interfejs graficzny nie został jeszcze zbudowany (brak katalogu <code>thermomind/web/dist</code>).</p>
<ol><li>Zainstaluj Node.js LTS (nodejs.org).</li>
<li>W katalogu <code>thermomind/web</code> uruchom: <code>npm install</code>, a potem <code>npm run build</code>.</li>
<li>Uruchom agenta ponownie i odśwież tę stronę.</li></ol>
<p style="color:#94A3B8">Na Windows skrypt <code>start-windows.bat</code> robi to automatycznie, jeśli Node.js jest zainstalowany.</p>
</body></html>"""
