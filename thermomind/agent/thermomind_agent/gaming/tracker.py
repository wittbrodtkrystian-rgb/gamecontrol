"""Gaming Center: wykrywanie gier, sesje gamingowe, metryki FPS na żywo i historia sesji."""
from __future__ import annotations

import time
from array import array
from collections import deque

import psutil

from ..core.stats import percentile
from ..models import Component as C, SensorKind as K
from ..hardware.base import reading
from .advisor import suggest
from .frames import compute_frame_stats, fps_series, histogram
from .presentmon import PresentMonRunner

KNOWN_GAMES = {
    "cs2.exe": "Counter-Strike 2", "dota2.exe": "Dota 2", "fortniteclient-win64-shipping.exe": "Fortnite", "r5apex.exe": "Apex Legends",
    "r5apex_dx12.exe": "Apex Legends", "eldenring.exe": "Elden Ring", "cyberpunk2077.exe": "Cyberpunk 2077", "witcher3.exe": "Wiedźmin 3",
    "rustclient.exe": "Rust", "gta5.exe": "Grand Theft Auto V", "gta5_enhanced.exe": "Grand Theft Auto V", "rdr2.exe": "Red Dead Redemption 2",
    "valorant-win64-shipping.exe": "Valorant", "overwatch.exe": "Overwatch 2", "league of legends.exe": "League of Legends",
    "bg3.exe": "Baldur's Gate 3", "bg3_dx11.exe": "Baldur's Gate 3", "starfield.exe": "Starfield", "helldivers2.exe": "Helldivers 2",
    "minecraft.windows.exe": "Minecraft (Bedrock)", "forzahorizon5.exe": "Forza Horizon 5", "pubg-win64-shipping.exe": "PUBG",
    "destiny2.exe": "Destiny 2", "eft.exe": "Escape from Tarkov", "rocketleague.exe": "Rocket League",
}

MIN_SESSION_S = 30.0
MAX_SESSION_FRAMES = 3_000_000  # ok. 12 MB (float32)
TELEMETRY_METRICS = ("cpu.temp", "gpu.temp", "gpu.hotspot", "cpu.load", "cpu.load_max_core", "gpu.load", "gpu.vram_load", "cpu.power", "gpu.power")


class GameDetector:
    def __init__(self, profiles_getter) -> None:
        self._profiles = profiles_getter

    def detect(self) -> tuple[str, str] | None:
        """Zwraca (exe, nazwa) pierwszej rozpoznanej gry (profile użytkownika mają pierwszeństwo)."""
        names = {p.exe.lower(): p.name for p in self._profiles()}
        known = {**KNOWN_GAMES, **names}
        try:
            for p in psutil.process_iter(["name"]):
                n = (p.info.get("name") or "").lower()
                if n in known:
                    return n, known[n]
        except Exception:
            return None
        return None


class _Session:
    def __init__(self, game: str, exe: str | None, source: str) -> None:
        self.game, self.exe, self.source = game, exe, source
        self.started_at = time.time()
        self.frames = array("f")
        self.telemetry: dict[str, list[float]] = {m: [] for m in TELEMETRY_METRICS}

    def add(self, frames: list[float], values: dict) -> None:
        if len(self.frames) + len(frames) <= MAX_SESSION_FRAMES:
            self.frames.extend(frames)
        for m in TELEMETRY_METRICS:
            v = values.get(m)
            if v is not None:
                self.telemetry[m].append(v)

    def telemetry_summary(self) -> dict:
        out = {}
        for m, vals in self.telemetry.items():
            if vals:
                out[m] = {"avg": round(sum(vals) / len(vals), 2), "max": round(max(vals), 2), "p90": round(percentile(vals, 90) or 0, 2)}
        return out


class GamingTracker:
    def __init__(self, mode: str, settings_getter, db, demo=None) -> None:
        self.mode = mode
        self._settings = settings_getter
        self.db = db
        self.demo = demo
        self.detector = GameDetector(lambda: self._settings().profiles)
        self.presentmon = PresentMonRunner(self._settings().presentmon_path)
        self.session: _Session | None = None
        self.recent = deque(maxlen=30000)
        self.fps_history: deque = deque(maxlen=300)
        self._last_detect = 0.0
        self._detected: tuple[str, str] | None = None
        self.on_event = None  # callback(event_dict) ustawiany przez runtime

    # --- pętla ------------------------------------------------------------------------
    def poll_detection(self) -> None:
        """Wywoływane co kilka sekund w wątku roboczym (process_iter kosztuje kilka ms)."""
        if self.mode == "demo" or not self._settings().game_detection:
            self._detected = None
            return
        self._detected = self.detector.detect()

    def tick(self, ts: float, values: dict) -> list:
        """Zwraca odczyty game.* do dołączenia do próbki."""
        if self.mode == "demo" and self.demo is not None:
            sc = self.demo.scenario
            frames = self.demo.drain_frames()
            current = (None, sc.game) if sc.game else None
            source = "demo"
        else:
            self.presentmon.path = self._settings().presentmon_path
            current = self._detected
            if current and not self.presentmon.running:
                self.presentmon.start(current[0])
            if not current and self.presentmon.running:
                self.presentmon.stop()
            frames = self.presentmon.drain() if self.presentmon.running else []
            source = "presentmon"
        game = current[1] if current else None
        if self.session and (game is None or self.session.game != game):
            self.end_session()
        if game and not self.session:
            self.session = _Session(game, current[0] if current else None, source)
            self._emit("game_start", game)
        if not self.session:
            return []
        self.session.add(frames, values)
        self.recent.extend(frames)
        if not frames:
            return []
        dur = sum(frames) / 1000
        fps = len(frames) / dur if dur > 0 else None
        self.fps_history.append([round(ts, 2), round(fps or 0, 1)])
        return [reading("game.fps", C.game, K.fps, "FPS", fps, "FPS", source, game),
                reading("game.frametime", C.game, K.frametime, "Frametime (średni)", 1000 / fps if fps else None, "ms", source, game),
                reading("game.frametime_max", C.game, K.frametime, "Frametime (maks.)", max(frames), "ms", source, game)]

    def _emit(self, kind: str, game: str) -> None:
        if self.on_event:
            pl = self._settings().language == "pl"
            title = (f"Rozpoczęto grę: {game}" if pl else f"Game started: {game}") if kind == "game_start" else (f"Zakończono grę: {game}" if pl else f"Game ended: {game}")
            self.on_event({"ts": time.time(), "type": kind, "severity": "info", "component": "game", "title": title, "data": {"game": game}})

    def end_session(self) -> int | None:
        s, self.session = self.session, None
        if s is None:
            return None
        if self.presentmon.running:
            self.presentmon.stop()
        self._emit("game_end", s.game)
        self.fps_history.clear()
        ended = time.time()
        if ended - s.started_at < MIN_SESSION_S or len(s.frames) < 300:
            return None
        frames = s.frames.tolist()
        stats = compute_frame_stats(frames).model_dump()
        tel = s.telemetry_summary()
        prof = next((p for p in self._settings().profiles if s.exe and p.exe.lower() == s.exe), None)
        return self.db.insert_game_session({
            "game": s.game, "exe": s.exe, "source": s.source, "started_at": s.started_at, "ended_at": ended, "stats": stats,
            "series": {"fps": fps_series(frames, 1.0)[-3600:], "histogram": histogram(frames)},
            "telemetry": tel, "suggestions": suggest(stats, tel, self._settings().language, prof.target_fps if prof else None),
        })

    # --- API ----------------------------------------------------------------------------
    def live(self, lang: str) -> dict:
        s = self.session
        stats = compute_frame_stats(s.frames.tolist()[-200000:]).model_dump() if s and len(s.frames) else None
        tel = s.telemetry_summary() if s else {}
        return {
            "active": s is not None, "game": s.game if s else None, "exe": s.exe if s else None, "source": s.source if s else None,
            "started_at": s.started_at if s else None, "stats": stats, "fps_history": list(self.fps_history), "telemetry": tel,
            "suggestions": suggest(stats, tel, lang) if stats else [],
            "presentmon": {"available": self.presentmon.available, "running": self.presentmon.running, "reason": self.presentmon.reason()}
            if self.mode != "demo" else {"available": False, "running": False, "reason": "DEMO"},
            "detected": self._detected[1] if self._detected else None,
        }

    def recent_frames(self, seconds: float = 120) -> list[float]:
        out: list[float] = []
        total = 0.0
        for ft in reversed(self.recent):
            total += ft
            if total > seconds * 1000:
                break
            out.append(ft)
        out.reverse()
        return out

    @staticmethod
    def compare(a: dict, b: dict) -> dict:
        keys = ("avg_fps", "p1_low_fps", "p01_low_fps", "stutter_pct", "p99_frametime_ms")
        diff = {}
        for k in keys:
            va, vb = (a.get("stats") or {}).get(k), (b.get("stats") or {}).get(k)
            diff[k] = {"a": va, "b": vb, "delta": None if va is None or vb is None else round(vb - va, 2),
                       "pct": None if not va or vb is None else round(100 * (vb - va) / va, 1)}
        for m in ("cpu.temp", "gpu.temp", "gpu.load", "cpu.load"):
            va, vb = (a.get("telemetry") or {}).get(m, {}).get("avg"), (b.get("telemetry") or {}).get(m, {}).get("avg")
            diff[m] = {"a": va, "b": vb, "delta": None if va is None or vb is None else round(vb - va, 2), "pct": None}
        return {"a": {k: a[k] for k in ("id", "game", "started_at", "source")}, "b": {k: b[k] for k in ("id", "game", "started_at", "source")}, "diff": diff}

    def stop(self) -> None:
        self.end_session()
        self.presentmon.stop()
