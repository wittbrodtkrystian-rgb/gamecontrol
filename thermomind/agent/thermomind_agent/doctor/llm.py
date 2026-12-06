"""Opcjonalne objaśnienia diagnoz przez model językowy (Ollama / OpenAI / Anthropic / Google Gemini).

Zasady prywatności:
  * domyślnie WYŁĄCZONE; usługi chmurowe wymagają dodatkowo `cloud_consent=True`,
  * wysyłane jest wyłącznie zanonimizowane podsumowanie raportu (bez nazwy komputera, użytkownika,
    numerów seryjnych, ścieżek) — dokładny ładunek można podejrzeć w UI przed wysłaniem (`build_payload`),
  * klucze API: zmienne środowiskowe lub systemowy magazyn poświadczeń (keyring); nigdy w settings.json.
LLM tylko OBJAŚNIA wyniki silnika deterministycznego — nie tworzy nowych diagnoz.
"""
from __future__ import annotations

import json
import os

import httpx

from ..config import LlmSettings
from ..models import DoctorReport

ENV_KEYS = {"openai": "THERMOMIND_OPENAI_API_KEY", "anthropic": "THERMOMIND_ANTHROPIC_API_KEY", "gemini": "THERMOMIND_GEMINI_API_KEY"}
KEYRING_SERVICE = "ThermoMind AI"
DEFAULT_MODELS = {"ollama": "llama3.1", "openai": "gpt-4.1-mini", "anthropic": "claude-sonnet-5-5", "gemini": "gemini-2.5-flash"}

SYSTEM_PROMPT = {
    "pl": ("Jesteś asystentem diagnostyki komputera w aplikacji ThermoMind AI. Otrzymujesz wyniki deterministycznego silnika "
           "diagnostycznego. Wyjaśnij je zwięźle po polsku, dla użytkownika nietechnicznego, w kolejności ważności. "
           "Nie dodawaj nowych diagnoz, nie przedstawiaj hipotez jako pewników (zachowaj poziomy pewności). "
           "Nigdy nie zalecaj zmian napięć, BIOS ani podkręcania bez ostrzeżenia o ryzyku. Maks. 250 słów."),
    "en": ("You are the PC diagnostics assistant in ThermoMind AI. You receive results from a deterministic diagnostic engine. "
           "Explain them concisely in English for a non-technical user, ordered by importance. Do not add new diagnoses, "
           "never present hypotheses as facts (keep certainty levels). Never recommend voltage/BIOS/overclocking changes "
           "without a risk warning. Max 250 words."),
}


class LlmError(RuntimeError):
    pass


def build_payload(report: DoctorReport, inventory: dict | None = None) -> dict:
    """Zanonimizowany ładunek — dokładnie to (i tylko to) trafia do modelu."""
    return {
        "status": report.status,
        "window_s": report.window_s,
        "hardware": {k: (inventory or {}).get(k) for k in ("cpu_name", "gpu_names", "ram_total_gb")},
        "missing_metrics": report.missing_metrics,
        "diagnoses": [
            {"title": d.title, "severity": d.severity, "certainty": d.certainty, "confidence": d.confidence,
             "description": d.description, "probable_cause": d.probable_cause,
             "evidence": [f"{e.label}: {e.value}" for e in d.evidence], "recommendations": d.recommendations,
             "alternatives": d.alternatives}
            for d in report.diagnoses
        ],
    }


def get_api_key(provider: str) -> str | None:
    if provider == "ollama":
        return None
    if v := os.environ.get(ENV_KEYS[provider]):
        return v
    try:
        import keyring  # type: ignore[import-not-found]

        return keyring.get_password(KEYRING_SERVICE, provider)
    except Exception:
        return None


def set_api_key(provider: str, key: str | None) -> None:
    if provider not in ENV_KEYS:
        raise LlmError("Ten dostawca nie używa klucza API")
    try:
        import keyring  # type: ignore[import-not-found]
    except ImportError as e:
        raise LlmError(f"Brak systemowego magazynu poświadczeń (pip install keyring) — ustaw zmienną {ENV_KEYS[provider]}") from e
    if key:
        keyring.set_password(KEYRING_SERVICE, provider, key)
    else:
        try:
            keyring.delete_password(KEYRING_SERVICE, provider)
        except Exception:
            pass


def check_allowed(cfg: LlmSettings) -> None:
    if not cfg.enabled:
        raise LlmError("Integracja z LLM jest wyłączona w ustawieniach")
    if cfg.provider != "ollama" and not cfg.cloud_consent:
        raise LlmError("Brak zgody na wysyłanie danych do usługi chmurowej")


async def explain(report: DoctorReport, cfg: LlmSettings, lang: str, inventory: dict | None = None,
                  client: httpx.AsyncClient | None = None) -> dict:
    check_allowed(cfg)
    payload = build_payload(report, inventory)
    user = json.dumps(payload, ensure_ascii=False)
    system = SYSTEM_PROMPT.get(lang, SYSTEM_PROMPT["pl"])
    key = get_api_key(cfg.provider)
    if cfg.provider != "ollama" and not key:
        raise LlmError(f"Brak klucza API dla {cfg.provider}")
    own = client is None
    client = client or httpx.AsyncClient(timeout=60)
    try:
        if cfg.provider == "ollama":
            base = cfg.base_url or "http://127.0.0.1:11434"
            r = await client.post(f"{base}/api/chat", json={"model": cfg.model, "stream": False,
                                                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            r.raise_for_status()
            text = r.json()["message"]["content"]
        elif cfg.provider == "openai":
            base = cfg.base_url or "https://api.openai.com"
            r = await client.post(f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                                  json={"model": cfg.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
        elif cfg.provider == "anthropic":
            base = cfg.base_url or "https://api.anthropic.com"
            r = await client.post(f"{base}/v1/messages", headers={"x-api-key": key or "", "anthropic-version": "2023-06-01"},
                                  json={"model": cfg.model, "max_tokens": 1024, "system": system, "messages": [{"role": "user", "content": user}]})
            r.raise_for_status()
            text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        else:  # gemini
            base = cfg.base_url or "https://generativelanguage.googleapis.com"
            r = await client.post(f"{base}/v1beta/models/{cfg.model}:generateContent", headers={"x-goog-api-key": key or ""},
                                  json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}]})
            r.raise_for_status()
            text = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
    except httpx.HTTPStatusError as e:
        raise LlmError(f"{cfg.provider}: HTTP {e.response.status_code}") from e
    except httpx.HTTPError as e:
        raise LlmError(f"{cfg.provider}: {type(e).__name__}") from e
    except (KeyError, IndexError, ValueError) as e:
        raise LlmError(f"{cfg.provider}: nieoczekiwana odpowiedź") from e
    finally:
        if own:
            await client.aclose()
    return {"provider": cfg.provider, "model": cfg.model, "text": text.strip(), "payload": payload}
