# Architektura ThermoMind AI v0.3

```
┌──────────────────────────── komputer użytkownika ─────────────────────────────┐
│                                                                                │
│  Źródła (tylko odczyt)          Agent (Python, 127.0.0.1:8765)                  │
│  ─────────────────────          ───────────────────────────────                 │
│  psutil / hwmon ─────┐          HardwareEngine ── pula wątków, timeout,        │
│  LibreHardwareMonitor┤ adaptery   scalanie po priorytecie, wyłączanie po 3     │
│  NVML (NVIDIA) ──────┤──────────▶ błędach, ponowne wykrywanie co 60 s          │
│  smartctl (SMART) ───┤                │                                         │
│  PresentMon (ETW) ───┘                ▼                                         │
│  wevtutil (dziennik)            Runtime: próbkowanie 1 s (5 s w tle)            │
│                                   ├─ StatsTracker (min/śr./maks)               │
│                                   ├─ RingBuffer (Black Box, 15 min)            │
│                                   ├─ EventDetector ─▶ zdarzenia                │
│                                   ├─ GamingTracker ─▶ sesje gier               │
│                                   ├─ BatchWriter ──▶ SQLite (WAL) co 5 s       │
│                                   └─ Doctor (reguły) ─▶ diagnozy               │
│                                        │                                        │
│                                 FastAPI: REST + WebSocket                       │
│                                 (token, Host/Origin, CSP)                       │
│                                        │                                        │
│  Przeglądarka ◀────────────────────────┘                                        │
│  React SPA (web/dist serwowany przez agenta)                                    │
└────────────────────────────────────────────────────────────────────────────────┘
          ▲ wyłącznie po włączeniu i zgodzie: zanonimizowane podsumowanie
          └─ Ollama (lokalnie) / OpenAI / Anthropic / Gemini — tylko objaśnienie diagnoz
```

## Agent

- **Adaptery** (`hardware/`) implementują `TelemetryAdapter`: `probe()` (czy źródło działa i dlaczego nie),
  `read()` (lista `Reading`), `inventory()` (nazwy sprzętu), `priority`, `min_interval`. Brak wartości to `None`,
  nigdy zero ani wartość szacowana. `quality` rozróżnia pomiar (`measured`), wartość nominalną (`nominal`, np. taktowanie
  z psutil na Windows) i obliczoną (`derived`).
- **Kanoniczne identyfikatory** (`cpu.temp`, `gpu.hotspot`, `storage.<dysk>.temp`, `fan.<nazwa>`, `game.fps` …) są wspólne
  dla wszystkich źródeł — reguły i interfejs nie zależą od tego, skąd pochodzi pomiar. Kolejne GPU: `gpu1.*`.
- **Tryb DEMO** to wyłącznie `DemoAdapter` (żaden prawdziwy adapter) i osobna baza `thermomind-demo.db`. Tryb rzeczywisty
  nigdy nie ładuje adaptera demo. Każda migawka niesie `mode`, a interfejs pokazuje znacznik i baner.
- **Oszczędność zasobów:** brak klientów lub wszystkie karty w tle → interwał `background_interval_s`; odczyty z kosztownych
  źródeł (SMART) mają własny `min_interval`; zapis na dysk partiami; agregaty minutowe scalane w SQL (`ON CONFLICT`).
- **Trwałość:** maksymalna utrata danych przy zaniku zasilania = `flush_interval_s` (pokazywane w interfejsie).
  Sesje Black Box mają heartbeat; nieczyste zakończenie wykrywane przy następnym starcie (porównanie z czasem rozruchu systemu)
  i potwierdzane dziennikiem Windows, jeśli dostępny.

## Interfejs

- `TelemetryStore` (poza Reactem) trzyma jedno połączenie WebSocket z ponownym łączeniem i historię 300 punktów na metrykę.
  Komponenty subskrybują pojedyncze metryki przez `useSyncExternalStore`, więc renderuje się tylko widżet, którego wartość się zmieniła.
  Wykresy odświeżają się co 2 s, a po przeładowaniu strony dociągają ostatnie 5 min z `/api/history`.
- Karta w tle: magazyn nie emituje zmian i informuje agenta (`{"type":"visibility"}`), który zwalnia próbkowanie.
- Motywy przez `data-theme` i zmienne CSS (`--tm-*`) mapowane na klasy Tailwind (`@theme inline`).
  Paleta wykresów (`--tm-chart-1..4`) osobno dla ciemnego i jasnego tła, sprawdzona walidatorem palet (rozróżnialność przy daltonizmie).
- Statusy zawsze jako ikona + etykieta, nigdy sam kolor.

## Kontrakt

`shared/telemetry.schema.json` jest generowany z modeli pydantic (`python -m thermomind_agent.export_schema`);
test `test_api.py` pilnuje, by plik był aktualny. Typy TypeScript w `web/src/lib/types.ts` odwzorowują ten kontrakt.

## Decyzje

- [ADR 0001 — Agent w Pythonie + interfejs WWW teraz, Tauri później](adr/0001-python-agent-web-ui.md)
- [ADR 0002 — Tryb DEMO jako osobny proces i baza](adr/0002-demo-isolation.md)
- [ADR 0003 — Model bezpieczeństwa lokalnego API](adr/0003-local-api-security.md)
- [ADR 0004 — AI Doctor: reguły deterministyczne, LLM tylko objaśnia](adr/0004-doctor-rules-first.md)
