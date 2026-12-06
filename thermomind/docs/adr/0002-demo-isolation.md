# ADR 0002 — Tryb DEMO jako osobny proces i osobna baza

**Status:** przyjęte (v0.3)

## Kontekst
Wymaganie: nie generować fikcyjnych danych w trybie rzeczywistym, a tryb demonstracyjny ma być wyraźnie oznaczony i odseparowany.

## Decyzja
- Tryb wybierany flagą `--demo` przy starcie agenta; nie da się go przełączyć z interfejsu w trakcie pracy.
- W trybie DEMO jedynym adapterem jest `DemoAdapter`; w trybie rzeczywistym nie jest on nigdy ładowany (test w `test_adapters.py`).
- Osobna baza `thermomind-demo.db` — dane syntetyczne nie mieszają się z historią, raportami ani wskaźnikiem Health.
- Każda migawka i raport niesie pole `mode`; interfejs pokazuje znacznik „TRYB DEMO” i baner na każdej stronie,
  sesje gier i dyski demo mają etykietę DEMO.
- Gaming Lab (scenariusze wywołujące konkretne wykrycia AI Doctor) działa tylko w trybie DEMO (API zwraca 409 w trybie rzeczywistym).
