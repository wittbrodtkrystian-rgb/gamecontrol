from __future__ import annotations

import json
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def fixture_json(name: str):
    return json.loads(fixture_text(name))


def make_window(n: int, start: float = 1_000_000.0, step: float = 1.0, **series) -> list[tuple[float, dict]]:
    """Okno próbek: series = {metryka: wartość stała | lista | funkcja(i)}."""
    out = []
    for i in range(n):
        vals = {}
        for k, v in series.items():
            key = k.replace("__", ".")
            if callable(v):
                x = v(i)
            elif isinstance(v, (list, tuple)):
                x = v[i]
            else:
                x = v
            if x is not None:
                vals[key] = float(x)
        out.append((start + i * step, vals))
    return out


@pytest.fixture
def tmp_db(tmp_path):
    from thermomind_agent.storage.db import Database

    db = Database(tmp_path / "t.db")
    yield db
    db.close()
