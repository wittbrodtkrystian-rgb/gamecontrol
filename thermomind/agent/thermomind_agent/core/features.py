"""Mapa funkcji i planów (FREE / PRO / BUSINESS).

Architektura licencjonowania jest przygotowana, ale NIE jest egzekwowana (`ENFORCE = False`) —
na tym etapie wszystkie zaimplementowane funkcje są dostępne. Statusy są uczciwe: `planned`
oznacza funkcję niezaimplementowaną (UI pokazuje ją jako planowaną, bez martwych przycisków).
"""
from __future__ import annotations

ENFORCE = False

FEATURES = [
    {"id": "monitoring", "tier": "free", "status": "available"},
    {"id": "charts", "tier": "free", "status": "available"},
    {"id": "basic_alerts", "tier": "free", "status": "available"},
    {"id": "ai_doctor", "tier": "pro", "status": "available"},
    {"id": "ai_doctor_llm", "tier": "pro", "status": "beta"},
    {"id": "black_box", "tier": "pro", "status": "available"},
    {"id": "history", "tier": "pro", "status": "available"},
    {"id": "gaming_center", "tier": "pro", "status": "beta"},
    {"id": "hardware_health", "tier": "pro", "status": "available"},
    {"id": "reports", "tier": "pro", "status": "available"},
    {"id": "customization", "tier": "pro", "status": "available"},
    {"id": "audio_mic_diagnostics", "tier": "pro", "status": "beta"},
    {"id": "osd_overlay", "tier": "pro", "status": "planned"},
    {"id": "remote_monitoring", "tier": "pro", "status": "planned"},
    {"id": "multi_pc", "tier": "business", "status": "planned"},
    {"id": "service_reports", "tier": "business", "status": "planned"},
    {"id": "device_management", "tier": "business", "status": "planned"},
]


def features(tier: str = "pro") -> dict:
    order = {"free": 0, "pro": 1, "business": 2}
    return {
        "enforced": ENFORCE, "current_tier": tier,
        "features": [{**f, "enabled": f["status"] != "planned" and (not ENFORCE or order[f["tier"]] <= order.get(tier, 0))} for f in FEATURES],
    }
