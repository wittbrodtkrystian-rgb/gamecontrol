"""Eksport kontraktu danych (JSON Schema) do `thermomind/shared/telemetry.schema.json`.

Typy TypeScript w `web/src/lib/types.ts` odwzorowują ten kontrakt; test `test_schema_contract`
wykrywa zmianę modeli bez aktualizacji pliku.
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import TypeAdapter

from .models import DoctorReport, Event, FrameStats, Snapshot

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "shared" / "telemetry.schema.json"


def build_schema() -> dict:
    return {
        "$comment": "Wygenerowano: python -m thermomind_agent.export_schema — nie edytuj ręcznie.",
        "definitions": {name: TypeAdapter(model).json_schema() for name, model in
                        (("Snapshot", Snapshot), ("DoctorReport", DoctorReport), ("Event", Event), ("FrameStats", FrameStats))},
    }


def main() -> None:
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(json.dumps(build_schema(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(SCHEMA_PATH)


if __name__ == "__main__":
    main()
