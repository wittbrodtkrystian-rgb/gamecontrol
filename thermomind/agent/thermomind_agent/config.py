"""Ustawienia aplikacji (walidowane, zapisywane w `settings.json` w katalogu danych)."""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

LLM_PROVIDERS = ("ollama", "openai", "anthropic", "gemini")


class LlmSettings(BaseModel):
    enabled: bool = False
    provider: Literal["ollama", "openai", "anthropic", "gemini"] = "ollama"
    model: str = Field("llama3.1", min_length=1, max_length=120)
    base_url: str | None = Field(None, max_length=300)
    #: zgoda na wysyłkę podsumowania diagnozy do zewnętrznej usługi (nie dotyczy lokalnej Ollamy)
    cloud_consent: bool = False

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v and not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("base_url musi zaczynać się od http:// lub https://")
        return v


class GameProfile(BaseModel):
    exe: str = Field(min_length=1, max_length=120, pattern=r"^[\w .\-()+]+$")
    name: str = Field(min_length=1, max_length=120)
    target_fps: int | None = Field(None, ge=10, le=1000)
    notes: str = Field("", max_length=1000)


class Settings(BaseModel):
    sample_interval_s: float = Field(1.0, ge=0.25, le=10)
    background_interval_s: float = Field(5.0, ge=1, le=60)
    flush_interval_s: float = Field(5.0, ge=1, le=60)
    ring_minutes: int = Field(15, ge=2, le=120)
    raw_retention_hours: int = Field(48, ge=1, le=24 * 14)
    aggregate_retention_days: int = Field(90, ge=1, le=3650)
    language: Literal["pl", "en"] = "pl"
    temperature_unit: Literal["C", "F"] = "C"
    smart_enabled: bool = True
    smart_interval_s: int = Field(600, ge=60, le=86400)
    lhm_http_url: str = Field("http://127.0.0.1:8085/data.json", max_length=300)
    presentmon_path: str | None = Field(None, max_length=500)
    game_detection: bool = True
    profiles: list[GameProfile] = Field(default_factory=list, max_length=200)
    llm: LlmSettings = Field(default_factory=LlmSettings)
    #: synchronizacja z chmurą — funkcja planowana; bez zgody nic nie opuszcza komputera
    cloud_sync_consent: bool = False

    @field_validator("lhm_http_url")
    @classmethod
    def _lhm_local(cls, v: str) -> str:
        from urllib.parse import urlparse

        host = urlparse(v).hostname or ""
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("Adres LibreHardwareMonitor musi być lokalny (127.0.0.1/localhost)")
        return v


def default_data_dir() -> Path:
    if env := os.environ.get("THERMOMIND_DATA_DIR"):
        return Path(env)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "ThermoMind"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "thermomind"


class SettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.settings = self._load()

    def _load(self) -> Settings:
        try:
            return Settings.model_validate_json(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except Exception:
            # uszkodzony plik — zachowujemy kopię i startujemy z domyślnymi
            try:
                self.path.rename(self.path.with_suffix(".broken.json"))
            except OSError:
                pass
            return Settings()

    def update(self, patch: dict) -> Settings:
        with self._lock:
            data = self.settings.model_dump()
            for k, v in patch.items():
                if isinstance(v, dict) and isinstance(data.get(k), dict):
                    data[k] = {**data[k], **v}
                else:
                    data[k] = v
            new = Settings.model_validate(data)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(new.model_dump_json(indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
            self.settings = new
            return new


def load_or_create_token(data_dir: Path) -> str:
    """Token dostępu do lokalnego API (losowy, plik z uprawnieniami 0600)."""
    path = data_dir / "api-token"
    try:
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 32:
            return tok
    except FileNotFoundError:
        pass
    data_dir.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(tok)
    return tok
