# ADR 0004 — AI Doctor: reguły deterministyczne i statystyczne, LLM tylko objaśnia

**Status:** przyjęte (v0.3)

## Kontekst
Diagnoza musi działać offline, być powtarzalna, mieć jawne dowody i nie przedstawiać przypuszczeń jako potwierdzonych usterek.

## Decyzja
- Silnik hybrydowy: 18 reguł opartych na progach producentów (`doctor/thresholds.py`, np. Tjmax zależny od modelu CPU,
  Ryzen 7000/9000 projektowo pracujące przy limicie) oraz statystyce okna (mediany, percentyle, regresja, odporny z-score).
- Każda diagnoza zawiera: opis, istotność, **pewność** i liczbową ufność, prawdopodobną przyczynę, dowody (wartości z pomiarów),
  rekomendacje i alternatywne przyczyny oraz jakość dowodów.
  - `confirmed` — tylko flagi sprzętowe (np. throttling zgłoszony przez NVML) i SMART,
  - `likely` — wniosek z pomiarów przy progu producenta,
  - `possible` — progi ogólne lub hipotezy (np. wąskie gardło).
- Brak danych potrzebnych regule → metryka trafia do „Brakujące dane”, reguła nie zgaduje. Wyjątek w regule nie przerywa analizy.
- LLM (Ollama / OpenAI / Anthropic / Gemini) jest domyślnie wyłączony, dostaje tylko zanonimizowane podsumowanie wyników silnika
  (podgląd ładunku w interfejsie) i wyłącznie je objaśnia. Usługa chmurowa wymaga osobnej zgody. Klucze: zmienne środowiskowe
  lub systemowy keyring, nigdy plik ustawień ani interfejs.
