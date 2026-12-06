"""Raport incydentu Black Box: podsumowanie parametrów, zdarzenia, korelacje i analiza AI Doctor."""
from __future__ import annotations

import html
import time
from datetime import datetime

from ..core.stats import mad, mean, median, stdev
from ..doctor.engine import Context, Doctor
from ..storage.db import Database

SUMMARY_METRICS = ("cpu.temp", "cpu.load", "cpu.clock", "cpu.power", "gpu.temp", "gpu.hotspot", "gpu.load", "gpu.clock", "gpu.power",
                   "gpu.vram_load", "mem.load", "game.fps", "game.frametime_max")

KIND_TITLES = {
    "pl": {"manual": "Incydent zgłoszony ręcznie", "unexpected_shutdown": "Nieoczekiwane wyłączenie lub restart komputera",
           "agent_crash": "Nieoczekiwane zakończenie pracy agenta ThermoMind", "game_crash": "Awaria gry", "app_crash": "Awaria aplikacji"},
    "en": {"manual": "Manually reported incident", "unexpected_shutdown": "Unexpected shutdown or restart",
           "agent_crash": "ThermoMind agent stopped unexpectedly", "game_crash": "Game crash", "app_crash": "Application crash"},
}


def correlations(samples: list[tuple[float, dict]], end: float, pre_s: float = 30) -> list[dict]:
    """Metryki, które w ostatnich `pre_s` sekundach odbiegały najbardziej od reszty okna (odporny z-score)."""
    out = []
    keys = {k for _, v in samples for k in v}
    for k in keys:
        pre = [v[k] for ts, v in samples if ts >= end - pre_s and k in v]
        base = [v[k] for ts, v in samples if ts < end - pre_s and k in v]
        if len(pre) < 3 or len(base) < 20:
            continue
        m = median(base) or 0
        spread = (1.4826 * (mad(base) or 0)) or (stdev(base) or 0)
        if spread < 1e-6:
            spread = max(abs(m) * 0.02, 0.5)
        z = ((mean(pre) or 0) - m) / spread
        if abs(z) >= 2:
            out.append({"metric": k, "z": round(z, 2), "before": round(m, 2), "last": round(mean(pre) or 0, 2)})
    out.sort(key=lambda x: -abs(x["z"]))
    return out[:8]


def build_report(db: Database, doctor: Doctor, *, kind: str, ts: float, window_start: float, window_end: float, lang: str,
                 mode: str, inventory, labels: dict, flush_interval: float, smart: list | None = None,
                 system_events: list[dict] | None = None, note: str | None = None, frametimes: list[float] | None = None) -> dict:
    samples = db.raw_window(window_start, window_end)
    events = list(reversed(db.events(window_start - 60, window_end + 60, limit=300)))
    summary = {}
    for m in SUMMARY_METRICS:
        vals = [v[m] for _, v in samples if v.get(m) is not None]
        if vals:
            summary[m] = {"label": labels.get(m, m), "last": round(vals[-1], 2), "min": round(min(vals), 2), "max": round(max(vals), 2),
                          "avg": round(sum(vals) / len(vals), 2), "n": len(vals)}
    last_ts = samples[-1][0] if samples else None
    gap = (ts - last_ts) if last_ts else None
    loss = None
    if gap is not None and gap > max(2 * flush_interval, 5):
        loss = (f"Brak zapisanych pomiarów z ostatnich {gap:.0f} s przed incydentem — możliwa utrata danych przy nagłym zaniku zasilania lub awarii."
                if lang == "pl" else f"No recorded samples for the last {gap:.0f} s before the incident — possible data loss due to sudden power loss or crash.")
    elif not samples:
        loss = "Brak pomiarów w oknie incydentu." if lang == "pl" else "No samples in the incident window."
    ctx = Context(window=samples, inventory=inventory, lang=lang, mode=mode, labels=labels, smart=smart or [], frametimes=frametimes or [],
                  now=window_end)
    doc = doctor.analyze(ctx)
    return {
        "generated_at": time.time(), "kind": kind, "title": KIND_TITLES.get(lang, KIND_TITLES["pl"]).get(kind, kind),
        "incident_ts": ts, "window_start": window_start, "window_end": window_end, "mode": mode, "note": note,
        "samples": len(samples), "last_sample_ts": last_ts, "data_loss_note": loss,
        "hardware": inventory.to_dict() if hasattr(inventory, "to_dict") else inventory,
        "summary": summary, "events": events, "system_events": system_events or [],
        "correlations": [{**c, "label": labels.get(c["metric"], c["metric"])} for c in correlations(samples, last_ts or window_end)],
        "doctor": doc.model_dump(),
    }


def _dt(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else "—"


L = {
    "pl": dict(report="Raport Black Box", when="Czas incydentu", window="Okno analizy", samples="Próbek", mode="Tryb", note="Notatka",
               loss="Uwaga o kompletności danych", params="Parametry w oknie", metric="Parametr", last="Ostatnia", min="Min", max="Maks",
               avg="Średnia", events="Zdarzenia", sysev="Dziennik systemu", corr="Co zmieniło się tuż przed incydentem", diag="Diagnoza AI Doctor",
               none="Brak", sev="Istotność", cert="Pewność", cause="Prawdopodobna przyczyna", recs="Zalecenia", alts="Alternatywne przyczyny",
               evid="Dane potwierdzające", demo="TRYB DEMO — dane syntetyczne", gen="Wygenerowano przez ThermoMind AI"),
    "en": dict(report="Black Box report", when="Incident time", window="Analysis window", samples="Samples", mode="Mode", note="Note",
               loss="Data completeness note", params="Parameters in window", metric="Parameter", last="Last", min="Min", max="Max",
               avg="Average", events="Events", sysev="System log", corr="What changed right before the incident", diag="AI Doctor diagnosis",
               none="None", sev="Severity", cert="Certainty", cause="Probable cause", recs="Recommendations", alts="Alternative causes",
               evid="Supporting data", demo="DEMO MODE — synthetic data", gen="Generated by ThermoMind AI"),
}


def render_markdown(r: dict, lang: str = "pl") -> str:
    t = L.get(lang, L["pl"])
    lines = [f"# {t['report']}: {r['title']}", ""]
    if r.get("mode") == "demo":
        lines += [f"> **{t['demo']}**", ""]
    lines += [f"- **{t['when']}:** {_dt(r['incident_ts'])}", f"- **{t['window']}:** {_dt(r['window_start'])} – {_dt(r['window_end'])}",
              f"- **{t['samples']}:** {r['samples']}"]
    if r.get("note"):
        lines.append(f"- **{t['note']}:** {r['note']}")
    if r.get("data_loss_note"):
        lines += ["", f"> ⚠ **{t['loss']}:** {r['data_loss_note']}"]
    lines += ["", f"## {t['params']}", "", f"| {t['metric']} | {t['last']} | {t['min']} | {t['max']} | {t['avg']} |", "|---|---|---|---|---|"]
    for s in r["summary"].values():
        lines.append(f"| {s['label']} | {s['last']} | {s['min']} | {s['max']} | {s['avg']} |")
    lines += ["", f"## {t['corr']}", ""]
    lines += [f"- {c['label']}: {c['before']} → {c['last']} (z = {c['z']})" for c in r["correlations"]] or [f"- {t['none']}"]
    lines += ["", f"## {t['events']}", ""]
    lines += [f"- {_dt(e['ts'])} [{e['severity']}] {e['title']}" for e in r["events"]] or [f"- {t['none']}"]
    if r.get("system_events"):
        lines += ["", f"## {t['sysev']}", ""] + [f"- {_dt(e['ts'])} {e['summary']} ({e['provider']} {e['event_id']})" for e in r["system_events"]]
    lines += ["", f"## {t['diag']}", ""]
    diags = r["doctor"]["diagnoses"]
    if not diags:
        lines.append(f"- {t['none']}")
    for d in diags:
        lines += [f"### {d['title']}", "", d["description"], "",
                  f"- **{t['sev']}:** {d['severity']} · **{t['cert']}:** {d['certainty']} ({round(d['confidence'] * 100)}%)",
                  f"- **{t['cause']}:** {d['probable_cause']}", f"- **{t['evid']}:** " + "; ".join(f"{e['label']}: {e['value']}" for e in d["evidence"]),
                  f"- **{t['recs']}:**"] + [f"  - {x}" for x in d["recommendations"]]
        if d["alternatives"]:
            lines += [f"- **{t['alts']}:**"] + [f"  - {x}" for x in d["alternatives"]]
        lines.append("")
    lines += ["", f"_{t['gen']} · {_dt(r['generated_at'])}_"]
    return "\n".join(lines)


def render_html(r: dict, lang: str = "pl") -> str:
    """Samodzielny dokument HTML (wszystkie dane escapowane)."""
    t = L.get(lang, L["pl"])
    e = html.escape
    rows = "".join(f"<tr><td>{e(s['label'])}</td><td>{s['last']}</td><td>{s['min']}</td><td>{s['max']}</td><td>{s['avg']}</td></tr>" for s in r["summary"].values())
    events = "".join(f"<li><time>{_dt(x['ts'])}</time> <b class='{e(x['severity'])}'>{e(x['severity'])}</b> {e(x['title'])}</li>" for x in r["events"]) or f"<li>{t['none']}</li>"
    corr = "".join(f"<li>{e(c['label'])}: {c['before']} → {c['last']} (z = {c['z']})</li>" for c in r["correlations"]) or f"<li>{t['none']}</li>"
    sysev = "".join(f"<li><time>{_dt(x['ts'])}</time> {e(x['summary'])}</li>" for x in r.get("system_events") or [])
    diags = ""
    for d in r["doctor"]["diagnoses"]:
        diags += (f"<article class='diag {e(d['severity'])}'><h3>{e(d['title'])}</h3><p>{e(d['description'])}</p>"
                  f"<p><b>{t['sev']}:</b> {e(d['severity'])} · <b>{t['cert']}:</b> {e(d['certainty'])} ({round(d['confidence'] * 100)}%)</p>"
                  f"<p><b>{t['cause']}:</b> {e(d['probable_cause'])}</p><p><b>{t['evid']}:</b> "
                  + "; ".join(f"{e(x['label'])}: {e(x['value'])}" for x in d["evidence"]) + "</p>"
                  f"<b>{t['recs']}:</b><ul>" + "".join(f"<li>{e(x)}</li>" for x in d["recommendations"]) + "</ul>"
                  + (f"<b>{t['alts']}:</b><ul>" + "".join(f"<li>{e(x)}</li>" for x in d["alternatives"]) + "</ul>" if d["alternatives"] else "")
                  + "</article>")
    demo = f"<p class='demo'>{t['demo']}</p>" if r.get("mode") == "demo" else ""
    loss = f"<p class='loss'><b>{t['loss']}:</b> {e(r['data_loss_note'])}</p>" if r.get("data_loss_note") else ""
    note = f"<p><b>{t['note']}:</b> {e(r['note'])}</p>" if r.get("note") else ""
    return f"""<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8"><title>{e(t['report'])}: {e(r['title'])}</title>
<style>body{{font:14px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif;background:#071321;color:#F1F5F9;max-width:960px;margin:2rem auto;padding:0 1rem}}
h1,h2,h3{{font-weight:600;letter-spacing:-.01em}}h2{{border-bottom:1px solid #1e3a5f;padding-bottom:.3rem;margin-top:2rem}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #16304d;padding:.35rem .5rem;text-align:left;font-variant-numeric:tabular-nums}}
th{{color:#94A3B8;font-weight:500}}time{{color:#94A3B8}}.warning{{color:#FBBF24}}.critical{{color:#F87171}}.info{{color:#38BDF8}}
.diag{{border:1px solid #16304d;border-radius:12px;padding:.5rem 1rem;margin:.75rem 0;background:#0b1d31}}.demo{{background:#FBBF24;color:#071321;padding:.4rem .8rem;border-radius:8px;font-weight:600}}
.loss{{border-left:3px solid #FBBF24;padding-left:.75rem}}footer{{color:#94A3B8;margin-top:2rem;font-size:12px}}</style></head><body>
<h1>{e(t['report'])}: {e(r['title'])}</h1>{demo}<p><b>{t['when']}:</b> {_dt(r['incident_ts'])} · <b>{t['window']}:</b> {_dt(r['window_start'])} – {_dt(r['window_end'])} · <b>{t['samples']}:</b> {r['samples']}</p>{note}{loss}
<h2>{t['params']}</h2><table><tr><th>{t['metric']}</th><th>{t['last']}</th><th>{t['min']}</th><th>{t['max']}</th><th>{t['avg']}</th></tr>{rows}</table>
<h2>{t['corr']}</h2><ul>{corr}</ul><h2>{t['events']}</h2><ul>{events}</ul>{f"<h2>{t['sysev']}</h2><ul>{sysev}</ul>" if sysev else ""}
<h2>{t['diag']}</h2>{diags or f"<p>{t['none']}</p>"}<footer>{t['gen']} · {_dt(r['generated_at'])}</footer></body></html>"""
