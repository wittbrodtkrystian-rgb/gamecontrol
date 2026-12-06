"""Hardware Health — wskaźnik kondycji 0–100 z jawną metodologią (docs/HEALTH-SCORE.md).

Wskaźnik opisuje STAN OBSERWOWANY (temperatury, SMART, stabilność, trendy), a nie prognozę żywotności.
Kategorie bez danych są pomijane, a wynik ma pokrycie (coverage) i poziom zaufania.
"""
from __future__ import annotations

import time
from datetime import datetime

from ..core.stats import linreg, median
from ..doctor.thresholds import cpu_limits, gpu_limits
from ..hardware.base import Inventory
from ..hardware.smart_adapter import SmartDevice
from ..storage.db import Database

METHODOLOGY_VERSION = "1.0"
WEIGHTS = {"thermal": 30, "storage": 25, "stability": 20, "cooling_trend": 15, "memory": 10}
BUCKETS = (("20–50%", 20, 50), ("50–80%", 50, 80), ("80–100%", 80, 101))

TXT = {
    "pl": {"thermal": "Temperatury", "storage": "Dyski (SMART)", "stability": "Stabilność", "cooling_trend": "Trend chłodzenia", "memory": "Pamięć",
           "no_temp": "Brak odczytów temperatur w ostatnich 7 dniach", "no_smart": "Brak danych SMART (smartctl niedostępny lub brak uprawnień)",
           "no_hist": "Za krótka historia (potrzeba min. 24 h pracy agenta)", "no_trend": "Za mało danych do oceny trendu (min. 5 dni z podobnym obciążeniem)",
           "no_mem": "Brak odczytów pamięci", "temp_detail": "Minuty powyżej progu ostrzegawczego: {w:.1f}%, krytycznego: {c:.1f}%",
           "smart_detail": "Najsłabszy dysk: {model} ({why})", "smart_ok": "bez zastrzeżeń", "stab_detail": "Incydenty (30 dni): {i}, zdarzenia krytyczne: {e}",
           "trend_detail": "Najgorszy trend: {m} {b}: {s:+.1f} °C/tydz.", "mem_detail": "Minuty z RAM ≥ 95%: {f:.1f}%",
           "incomplete": "Niekompletne dane — wynik obejmuje {p:.0f}% wag metodologii.", "nolife": "Wskaźnik nie jest prognozą żywotności podzespołów."},
    "en": {"thermal": "Temperatures", "storage": "Drives (SMART)", "stability": "Stability", "cooling_trend": "Cooling trend", "memory": "Memory",
           "no_temp": "No temperature readings in the last 7 days", "no_smart": "No SMART data (smartctl unavailable or no permissions)",
           "no_hist": "History too short (at least 24 h of agent runtime needed)", "no_trend": "Not enough data for a trend (min. 5 days at similar load)",
           "no_mem": "No memory readings", "temp_detail": "Minutes above warning threshold: {w:.1f}%, critical: {c:.1f}%",
           "smart_detail": "Weakest drive: {model} ({why})", "smart_ok": "no concerns", "stab_detail": "Incidents (30 days): {i}, critical events: {e}",
           "trend_detail": "Worst trend: {m} {b}: {s:+.1f} °C/week", "mem_detail": "Minutes with RAM ≥ 95%: {f:.1f}%",
           "incomplete": "Incomplete data — the score covers {p:.0f}% of methodology weights.", "nolife": "The score is not a component lifetime prediction."},
}


def cooling_trends(db: Database, now: float | None = None, days: int = 60) -> list[dict]:
    now = now or time.time()
    out = []
    for temp_m, load_m in (("cpu.temp", "cpu.load"), ("gpu.temp", "gpu.load")):
        rows = db.minute_rows([temp_m, load_m], now - days * 86400, now)
        by_min: dict[int, dict[str, float]] = {}
        for minute, metric, _mn, _mx, avg, _n in rows:
            by_min.setdefault(minute, {})[metric] = avg
        for label, lo, hi in BUCKETS:
            per_day: dict[int, list[float]] = {}
            for minute, v in by_min.items():
                if temp_m in v and load_m in v and lo <= v[load_m] < hi:
                    per_day.setdefault(int(minute * 60 // 86400), []).append(v[temp_m])
            pts = [(d, median(t) or 0) for d, t in sorted(per_day.items()) if len(t) >= 30]
            if len(pts) < 5:
                continue
            reg = linreg([(d - pts[0][0], t) for d, t in pts])
            if not reg:
                continue
            slope, _, r2 = reg
            out.append({"metric": temp_m, "bucket": label, "days": len(pts), "slope_per_week": round(slope * 7, 2), "r2": round(r2, 2),
                        "points": [[d * 86400, round(t, 1)] for d, t in pts]})
    return out


def idle_baseline(db: Database, now: float | None = None) -> dict[str, float]:
    now = now or time.time()
    out = {}
    for pm, lm in (("cpu.power", "cpu.load"), ("gpu.power", "gpu.load")):
        rows = db.minute_rows([pm, lm], now - 14 * 86400, now - 3600)
        by_min: dict[int, dict] = {}
        for minute, metric, _mn, _mx, avg, _n in rows:
            by_min.setdefault(minute, {})[metric] = avg
        idle = [v[pm] for v in by_min.values() if pm in v and lm in v and v[lm] < 10]
        if len(idle) >= 60:
            out[pm] = round(median(idle) or 0, 2)
    return out


def _smart_score(d: SmartDevice, lang: str) -> tuple[float, str]:
    pl = lang == "pl"
    if d.passed is False:
        return 0, "SMART: FAILED"
    score, why = 100.0, []
    if (d.pending or 0) + (d.uncorrectable or 0) > 0:
        score = min(score, 30)
        why.append("oczekujące/nienaprawialne sektory" if pl else "pending/uncorrectable sectors")
    if (d.reallocated or 0) > 0:
        score = min(score, 60 if (d.reallocated or 0) > 50 else 80)
        why.append(("realokowane sektory: " if pl else "reallocated sectors: ") + str(int(d.reallocated or 0)))
    if d.critical_warning:
        score = min(score, 10)
        why.append("critical_warning")
    if (d.media_errors or 0) > 0:
        score = min(score, 60)
        why.append("media errors")
    if d.percentage_used is not None and d.percentage_used > 50:
        score = min(score, max(20, 100 - (d.percentage_used - 50) * 1.5))
        why.append((f"zużycie {d.percentage_used:.0f}%" if pl else f"wear {d.percentage_used:.0f}%"))
    if (d.crc_errors or 0) > 0:
        score = min(score, 95)
        why.append("CRC")
    return score, ", ".join(why)


def compute_health(db: Database, inventory: Inventory, smart: list[SmartDevice], lang: str = "pl", now: float | None = None,
                   trends: list[dict] | None = None) -> dict:
    now = now or time.time()
    t = TXT.get(lang, TXT["pl"])
    cats: dict[str, dict] = {}

    # 1. temperatury (7 dni, agregaty minutowe)
    cl = cpu_limits(inventory.cpu_name)
    if cl.runs_at_limit_by_design and cl.tjmax:
        cl_warn, cl_crit = cl.tjmax + 0.5, cl.tjmax + 2
    else:
        cl_warn, cl_crit = cl.warn, cl.critical
    gl = gpu_limits(inventory.gpu_names[0] if inventory.gpu_names else None).core
    rows = db.minute_rows(["cpu.temp", "gpu.temp"], now - 7 * 86400, now)
    if rows:
        w = c = 0
        for _m, metric, _mn, mx, _avg, _n in rows:
            warn, crit = (cl_warn, cl_crit) if metric == "cpu.temp" else (gl.warn, gl.critical)
            w += mx >= warn
            c += mx >= crit
        fw, fc = w / len(rows), c / len(rows)
        cats["thermal"] = {"score": max(0.0, 100 - 300 * fc - 100 * fw), "detail": t["temp_detail"].format(w=100 * fw, c=100 * fc)}
    else:
        cats["thermal"] = {"score": None, "detail": t["no_temp"]}

    # 2. SMART
    if smart:
        scored = [(d, *_smart_score(d, lang)) for d in smart]
        worst = min(scored, key=lambda x: x[1])
        cats["storage"] = {"score": worst[1], "detail": t["smart_detail"].format(model=worst[0].model, why=worst[2] or t["smart_ok"])}
    else:
        cats["storage"] = {"score": None, "detail": t["no_smart"]}

    # 3. stabilność (30 dni)
    first, last = db.history_span()
    if first is not None and last is not None and last - first >= 86400:
        inc = db.count_incidents(now - 30 * 86400, now)
        crit = db.count_events(now - 30 * 86400, now, severity="critical")
        cats["stability"] = {"score": max(0.0, 100 - 15 * inc - 2 * crit), "detail": t["stab_detail"].format(i=inc, e=crit)}
    else:
        cats["stability"] = {"score": None, "detail": t["no_hist"]}

    # 4. trend chłodzenia
    trends = cooling_trends(db, now) if trends is None else trends
    if trends:
        worst_t = max(trends, key=lambda x: x["slope_per_week"])
        cats["cooling_trend"] = {"score": max(0.0, min(100.0, 100 - 10 * max(0.0, worst_t["slope_per_week"]))),
                                 "detail": t["trend_detail"].format(m=worst_t["metric"], b=worst_t["bucket"], s=worst_t["slope_per_week"])}
    else:
        cats["cooling_trend"] = {"score": None, "detail": t["no_trend"]}

    # 5. pamięć
    mrows = db.minute_rows(["mem.load"], now - 7 * 86400, now)
    if mrows:
        f = sum(1 for r in mrows if r[3] >= 95) / len(mrows)
        cats["memory"] = {"score": max(0.0, 100 - 200 * f), "detail": t["mem_detail"].format(f=100 * f)}
    else:
        cats["memory"] = {"score": None, "detail": t["no_mem"]}

    avail = {k: v for k, v in cats.items() if v["score"] is not None}
    wsum = sum(WEIGHTS[k] for k in avail)
    coverage = wsum / sum(WEIGHTS.values())
    score = round(sum(WEIGHTS[k] * v["score"] for k, v in avail.items()) / wsum) if wsum and coverage >= 0.3 else None
    hist_days = ((last or 0) - (first or 0)) / 86400 if first is not None else 0
    confidence = "high" if coverage >= 0.8 and hist_days >= 7 else "medium" if coverage >= 0.5 else "low"
    notes = [t["nolife"]]
    if coverage < 1:
        notes.insert(0, t["incomplete"].format(p=coverage * 100))
    return {
        "score": score, "coverage": round(coverage, 2), "confidence": confidence, "methodology_version": METHODOLOGY_VERSION,
        "history_days": round(hist_days, 1), "generated_at": now, "notes": notes,
        "categories": [{"id": k, "label": t[k], "weight": WEIGHTS[k], "score": None if v["score"] is None else round(v["score"]),
                        "detail": v["detail"]} for k, v in cats.items()],
        "trends": trends,
    }


def periodic_report(db: Database, inventory: Inventory, smart: list[SmartDevice], days: int, lang: str = "pl", mode: str = "live") -> dict:
    now = time.time()
    start = now - days * 86400
    daily: dict[str, dict] = {}
    for minute, metric, _mn, mx, avg, _n in db.minute_rows(["cpu.temp", "gpu.temp", "cpu.load", "gpu.load"], start, now):
        day = datetime.fromtimestamp(minute * 60).strftime("%Y-%m-%d")
        d = daily.setdefault(day, {})
        a = d.setdefault(metric, [0.0, 0, -1e9])
        a[0] += avg
        a[1] += 1
        a[2] = max(a[2], mx)
    days_out = [{"day": day, **{m: {"avg": round(v[0] / v[1], 1), "max": round(v[2], 1)} for m, v in d.items()}} for day, d in sorted(daily.items())]
    events = db.events(start, now, limit=5000)
    by_type: dict[str, int] = {}
    for e in events:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    return {
        "generated_at": now, "days": days, "mode": mode, "health": compute_health(db, inventory, smart, lang, now),
        "daily": days_out, "events_by_type": by_type, "incidents": [i for i in db.incidents(500) if i["ts"] >= start],
        "game_sessions": [g for g in db.game_sessions(500) if g["started_at"] >= start],
        "smart": [d.to_dict() for d in smart], "hardware": inventory.to_dict(),
    }


def render_periodic_markdown(r: dict, lang: str = "pl") -> str:
    pl = lang == "pl"
    h = r["health"]
    lines = [f"# {'Raport okresowy ThermoMind' if pl else 'ThermoMind periodic report'} ({r['days']} {'dni' if pl else 'days'})", ""]
    if r["mode"] == "demo":
        lines += ["> **TRYB DEMO — dane syntetyczne**" if pl else "> **DEMO MODE — synthetic data**", ""]
    score = "—" if h["score"] is None else f"{h['score']}/100"
    lines += [f"## {'Kondycja systemu' if pl else 'System health'}: {score}", "", *[f"> {n}" for n in h["notes"]], "",
              f"| {'Kategoria' if pl else 'Category'} | {'Waga' if pl else 'Weight'} | {'Wynik' if pl else 'Score'} | {'Szczegóły' if pl else 'Details'} |",
              "|---|---|---|---|"]
    lines += [f"| {c['label']} | {c['weight']} | {'—' if c['score'] is None else c['score']} | {c['detail']} |" for c in h["categories"]]
    lines += ["", f"## {'Temperatury dzienne' if pl else 'Daily temperatures'}", "",
              "| Dzień | CPU śr./maks. | GPU śr./maks. |" if pl else "| Day | CPU avg/max | GPU avg/max |", "|---|---|---|"]
    for d in r["daily"]:
        c, g = d.get("cpu.temp"), d.get("gpu.temp")
        cs = "{} / {} °C".format(c["avg"], c["max"]) if c else "—"
        gs = "{} / {} °C".format(g["avg"], g["max"]) if g else "—"
        lines.append(f"| {d['day']} | {cs} | {gs} |")
    lines += ["", f"## {'Incydenty' if pl else 'Incidents'}: {len(r['incidents'])}", ""]
    lines += [f"- {datetime.fromtimestamp(i['ts']).strftime('%Y-%m-%d %H:%M')} — {i['title']}" for i in r["incidents"]] or ["-"]
    lines += ["", f"## {'Sesje gier' if pl else 'Game sessions'}: {len(r['game_sessions'])}", ""]
    for g in r["game_sessions"]:
        st = g.get("stats") or {}
        lines.append(f"- {g['game']}: {st.get('avg_fps', '—')} FPS, 1% Low {st.get('p1_low_fps', '—')} FPS")
    return "\n".join(lines)
