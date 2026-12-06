"""Lokalna baza SQLite: historia pomiarów, zdarzenia, sesje agenta, incydenty, sesje gier, SMART.

Model danych:
  * `samples_raw`  — pełna rozdzielczość, wiersz = jedna próbka (JSON metryka→wartość), krótka retencja,
  * `samples_1m`   — agregaty minutowe (min/max/średnia) per metryka, długa retencja,
  * pozostałe tabele — zdarzenia i raporty.
Zapisy są grupowane (BatchWriter) i wykonywane poza pętlą zdarzeń (asyncio.to_thread).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples_raw (ts INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS samples_1m (
  minute INTEGER NOT NULL, metric TEXT NOT NULL, vmin REAL, vmax REAL, vavg REAL, n INTEGER NOT NULL,
  PRIMARY KEY (minute, metric)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, type TEXT NOT NULL, severity TEXT NOT NULL,
  component TEXT NOT NULL, title TEXT NOT NULL, metric TEXT, value REAL, data TEXT);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at REAL NOT NULL, last_heartbeat REAL NOT NULL,
  ended_at REAL, clean INTEGER NOT NULL DEFAULT 0, boot_time REAL, version TEXT, checked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
  note TEXT, window_start REAL NOT NULL, window_end REAL NOT NULL, report TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS game_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, game TEXT NOT NULL, exe TEXT, source TEXT NOT NULL,
  started_at REAL NOT NULL, ended_at REAL, stats TEXT, series TEXT, telemetry TEXT, suggestions TEXT);
CREATE TABLE IF NOT EXISTS smart_snapshots (ts REAL NOT NULL, device TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (ts, device));
"""


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path) if str(path) != ":memory:" else path
        if isinstance(self.path, Path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            c = self._conn
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.executescript(SCHEMA)
            c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            cur = self._conn.execute(sql, args)
            return cur.fetchall()

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self._lock:
            cur = self._conn.execute(sql, args)
            return cur.lastrowid or 0

    # --- próbki --------------------------------------------------------------------------
    def write_batch(self, samples: list[tuple[float, dict]], aggregates: list[tuple], events: list[dict]) -> list[int]:
        """Jedna transakcja na partię: próbki surowe, agregaty minutowe i zdarzenia."""
        ids: list[int] = []
        with self._lock:
            c = self._conn
            c.execute("BEGIN")
            try:
                c.executemany(
                    "INSERT OR REPLACE INTO samples_raw (ts, data) VALUES (?, ?)",
                    [(int(ts * 1000), json.dumps(vals, separators=(",", ":"))) for ts, vals in samples],
                )
                c.executemany(
                    """INSERT INTO samples_1m (minute, metric, vmin, vmax, vavg, n) VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(minute, metric) DO UPDATE SET
                         vmin = min(vmin, excluded.vmin), vmax = max(vmax, excluded.vmax),
                         vavg = (vavg * n + excluded.vavg * excluded.n) / (n + excluded.n), n = n + excluded.n""",
                    aggregates,
                )
                for e in events:
                    cur = c.execute(
                        "INSERT INTO events (ts, type, severity, component, title, metric, value, data) VALUES (?,?,?,?,?,?,?,?)",
                        (e["ts"], e["type"], e["severity"], e["component"], e["title"], e.get("metric"), e.get("value"), json.dumps(e.get("data") or {})),
                    )
                    ids.append(cur.lastrowid or 0)
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return ids

    def raw_window(self, start: float, end: float, limit: int = 20000) -> list[tuple[float, dict]]:
        rows = self._q("SELECT ts, data FROM samples_raw WHERE ts BETWEEN ? AND ? ORDER BY ts LIMIT ?",
                       (int(start * 1000), int(end * 1000), limit))
        return [(r[0] / 1000, json.loads(r[1])) for r in rows]

    def series(self, metrics: list[str], start: float, end: float, raw_retention_s: float, max_points: int = 600) -> dict[str, list]:
        """Szereg czasowy: z próbek surowych (gdy mieszczą się w retencji) lub agregatów minutowych."""
        out: dict[str, list] = {m: [] for m in metrics}
        if start >= time.time() - raw_retention_s:
            rows = self.raw_window(start, end, limit=200000)
            if not rows:
                return out
            bucket = max(1e-9, (end - start) / max_points)
            acc: dict[str, dict[int, list[float]]] = {m: {} for m in metrics}
            for ts, vals in rows:
                b = int((ts - start) / bucket)
                for m in metrics:
                    v = vals.get(m)
                    if v is not None:
                        acc[m].setdefault(b, []).append(v)
            for m in metrics:
                out[m] = [[round(start + (b + 0.5) * bucket, 3), round(sum(v) / len(v), 3)] for b, v in sorted(acc[m].items())]
            return out
        qmarks = ",".join("?" for _ in metrics)
        rows = self._q(
            f"SELECT minute, metric, vavg FROM samples_1m WHERE metric IN ({qmarks}) AND minute BETWEEN ? AND ? ORDER BY minute",
            (*metrics, int(start // 60), int(end // 60)),
        )
        span = max(1, (int(end // 60) - int(start // 60)) // max_points + 1)
        tmp: dict[str, dict[int, list[float]]] = {m: {} for m in metrics}
        for minute, metric, avg in rows:
            tmp[metric].setdefault(minute // span, []).append(avg)
        for m in metrics:
            out[m] = [[(b * span + span / 2) * 60, round(sum(v) / len(v), 3)] for b, v in sorted(tmp[m].items())]
        return out

    def minute_rows(self, metrics: list[str], start: float, end: float) -> list[tuple[int, str, float, float, float, int]]:
        qmarks = ",".join("?" for _ in metrics)
        return [tuple(r) for r in self._q(
            f"SELECT minute, metric, vmin, vmax, vavg, n FROM samples_1m WHERE metric IN ({qmarks}) AND minute BETWEEN ? AND ? ORDER BY minute",
            (*metrics, int(start // 60), int(end // 60)),
        )]

    def history_span(self) -> tuple[float | None, float | None]:
        r = self._q("SELECT min(minute), max(minute) FROM samples_1m")[0]
        return (r[0] * 60 if r[0] is not None else None, r[1] * 60 if r[1] is not None else None)

    # --- zdarzenia -----------------------------------------------------------------------
    def insert_event(self, e: dict) -> int:
        return self.write_batch([], [], [e])[0]

    def events(self, start: float, end: float, limit: int = 1000) -> list[dict]:
        rows = self._q("SELECT id, ts, type, severity, component, title, metric, value, data FROM events WHERE ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT ?",
                       (start, end, limit))
        return [dict(id=r[0], ts=r[1], type=r[2], severity=r[3], component=r[4], title=r[5], metric=r[6], value=r[7], data=json.loads(r[8] or "{}")) for r in rows]

    def count_events(self, start: float, end: float, severity: str | None = None, types: tuple[str, ...] = ()) -> int:
        sql, args = "SELECT count(*) FROM events WHERE ts BETWEEN ? AND ?", [start, end]
        if severity:
            sql += " AND severity = ?"
            args.append(severity)
        if types:
            sql += f" AND type IN ({','.join('?' for _ in types)})"
            args.extend(types)
        return self._q(sql, tuple(args))[0][0]

    # --- sesje agenta (wykrywanie nieczystego zamknięcia) --------------------------------
    def start_session(self, boot_time: float, version: str) -> int:
        now = time.time()
        return self._x("INSERT INTO sessions (started_at, last_heartbeat, boot_time, version) VALUES (?,?,?,?)", (now, now, boot_time, version))

    def heartbeat(self, session_id: int, ts: float | None = None) -> None:
        self._x("UPDATE sessions SET last_heartbeat = ? WHERE id = ?", (ts or time.time(), session_id))

    def end_session(self, session_id: int) -> None:
        now = time.time()
        self._x("UPDATE sessions SET ended_at = ?, last_heartbeat = ?, clean = 1, checked = 1 WHERE id = ?", (now, now, session_id))

    def unchecked_unclean_sessions(self, exclude_id: int) -> list[dict]:
        rows = self._q("SELECT id, started_at, last_heartbeat, boot_time FROM sessions WHERE clean = 0 AND checked = 0 AND id != ? ORDER BY id", (exclude_id,))
        return [dict(id=r[0], started_at=r[1], last_heartbeat=r[2], boot_time=r[3]) for r in rows]

    def mark_session_checked(self, session_id: int) -> None:
        self._x("UPDATE sessions SET checked = 1 WHERE id = ?", (session_id,))

    # --- incydenty -----------------------------------------------------------------------
    def insert_incident(self, ts: float, kind: str, title: str, note: str | None, window_start: float, window_end: float, report: dict | None) -> int:
        return self._x("INSERT INTO incidents (ts, kind, title, note, window_start, window_end, report, created_at) VALUES (?,?,?,?,?,?,?,?)",
                       (ts, kind, title, note, window_start, window_end, json.dumps(report) if report else None, time.time()))

    def update_incident_report(self, incident_id: int, report: dict) -> None:
        self._x("UPDATE incidents SET report = ? WHERE id = ?", (json.dumps(report), incident_id))

    def incidents(self, limit: int = 200) -> list[dict]:
        rows = self._q("SELECT id, ts, kind, title, note, window_start, window_end, report IS NOT NULL FROM incidents ORDER BY ts DESC LIMIT ?", (limit,))
        return [dict(id=r[0], ts=r[1], kind=r[2], title=r[3], note=r[4], window_start=r[5], window_end=r[6], has_report=bool(r[7])) for r in rows]

    def incident(self, incident_id: int) -> dict | None:
        rows = self._q("SELECT id, ts, kind, title, note, window_start, window_end, report FROM incidents WHERE id = ?", (incident_id,))
        if not rows:
            return None
        r = rows[0]
        return dict(id=r[0], ts=r[1], kind=r[2], title=r[3], note=r[4], window_start=r[5], window_end=r[6], report=json.loads(r[7]) if r[7] else None)

    def count_incidents(self, start: float, end: float) -> int:
        return self._q("SELECT count(*) FROM incidents WHERE ts BETWEEN ? AND ?", (start, end))[0][0]

    # --- sesje gier ----------------------------------------------------------------------
    def insert_game_session(self, s: dict) -> int:
        return self._x(
            "INSERT INTO game_sessions (game, exe, source, started_at, ended_at, stats, series, telemetry, suggestions) VALUES (?,?,?,?,?,?,?,?,?)",
            (s["game"], s.get("exe"), s["source"], s["started_at"], s.get("ended_at"), json.dumps(s.get("stats")),
             json.dumps(s.get("series")), json.dumps(s.get("telemetry")), json.dumps(s.get("suggestions"))),
        )

    def game_sessions(self, limit: int = 200) -> list[dict]:
        rows = self._q("SELECT id, game, exe, source, started_at, ended_at, stats FROM game_sessions ORDER BY started_at DESC LIMIT ?", (limit,))
        return [dict(id=r[0], game=r[1], exe=r[2], source=r[3], started_at=r[4], ended_at=r[5], stats=json.loads(r[6] or "null")) for r in rows]

    def game_session(self, sid: int) -> dict | None:
        rows = self._q("SELECT id, game, exe, source, started_at, ended_at, stats, series, telemetry, suggestions FROM game_sessions WHERE id = ?", (sid,))
        if not rows:
            return None
        r = rows[0]
        return dict(id=r[0], game=r[1], exe=r[2], source=r[3], started_at=r[4], ended_at=r[5], stats=json.loads(r[6] or "null"),
                    series=json.loads(r[7] or "null"), telemetry=json.loads(r[8] or "null"), suggestions=json.loads(r[9] or "null"))

    # --- SMART ---------------------------------------------------------------------------
    def insert_smart(self, ts: float, devices: list[dict]) -> None:
        with self._lock:
            self._conn.executemany("INSERT OR REPLACE INTO smart_snapshots (ts, device, data) VALUES (?,?,?)",
                                   [(ts, d["key"], json.dumps(d)) for d in devices])

    def smart_history(self, device: str, limit: int = 100) -> list[dict]:
        rows = self._q("SELECT ts, data FROM smart_snapshots WHERE device = ? ORDER BY ts DESC LIMIT ?", (device, limit))
        return [dict(ts=r[0], **json.loads(r[1])) for r in rows]

    # --- retencja ------------------------------------------------------------------------
    def apply_retention(self, raw_hours: int, aggregate_days: int) -> dict:
        now = time.time()
        with self._lock:
            c = self._conn
            raw = c.execute("DELETE FROM samples_raw WHERE ts < ?", (int((now - raw_hours * 3600) * 1000),)).rowcount
            agg = c.execute("DELETE FROM samples_1m WHERE minute < ?", (int((now - aggregate_days * 86400) // 60),)).rowcount
            ev = c.execute("DELETE FROM events WHERE ts < ?", (now - aggregate_days * 86400,)).rowcount
            c.execute("DELETE FROM sessions WHERE started_at < ? AND checked = 1", (now - aggregate_days * 86400,))
        return {"raw": raw, "aggregates": agg, "events": ev}

    def stats(self) -> dict:
        size = None
        if isinstance(self.path, Path):
            try:
                size = sum(p.stat().st_size for p in self.path.parent.glob(self.path.name + "*"))
            except OSError:
                pass
        raw = self._q("SELECT count(*), min(ts), max(ts) FROM samples_raw")[0]
        return {"size_bytes": size, "raw_samples": raw[0], "raw_from": raw[1] / 1000 if raw[1] else None,
                "raw_to": raw[2] / 1000 if raw[2] else None, "aggregate_rows": self._q("SELECT count(*) FROM samples_1m")[0][0]}
