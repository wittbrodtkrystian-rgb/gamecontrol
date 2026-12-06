# Gaming Center — definicje metryk

Źródło klatek: **Intel PresentMon** (ETW, MIT) uruchamiany przez agenta z parametrami
`--output_stdout --no_console_stats --stop_existing_session --session_name ThermoMind --process_name <gra>`.
ThermoMind **nie wstrzykuje kodu do gier i nie czyta ich pamięci** — korzysta wyłącznie ze zdarzeń systemowych prezentacji klatek.
Obsługiwane formaty CSV: PresentMon 1.x (`MsBetweenPresents`) i 2.x (`MsBetweenDisplayChange` / `FrameTime`).

| Metryka | Definicja |
|---|---|
| Średnie FPS | liczba klatek / łączny czas klatek (nie średnia z chwilowych FPS) |
| 1% Low | 1000 / P99 czasu klatki (ms) |
| 0.1% Low | 1000 / P99.9 czasu klatki |
| Frametime P99 / P99.9 / maks. | percentyle czasu klatki w ms |
| Mikroprzycięcie | klatka dłuższa niż `max(2 × ref, ref + 8 ms)`, gdzie `ref` = większa z median sąsiednich bloków po 30 klatek (trwała zmiana FPS nie jest liczona jako przycięcie) |
| Odsetek przycięć | mikroprzycięcia / wszystkie klatki × 100 |
| Histogram | przedziały czasu klatki: ≤4, 4–8, 8–12, 12–16,7, 16,7–20, 20–25, 25–33,3, 33,3–50, 50–100, >100 ms |

## Sesje

- Gra wykrywana po nazwie procesu (wbudowana lista + profile użytkownika) co 5 s.
- Sesja zapisuje się po zakończeniu gry, jeśli trwała ≥ 30 s i ma ≥ 300 klatek. Zapisywane są statystyki, FPS w czasie (1 s),
  histogram, podsumowanie telemetrii (śr./P90/maks. temperatur i obciążeń) oraz sugestie.
- Porównanie sesji pokazuje różnice bezwzględne i procentowe; „lepiej/gorzej” zależy od kierunku metryki.

## Sugestie

Sugestie (`gaming/advisor.py`) są heurystykami opartymi na statystykach sesji i telemetrii (np. wysoki odsetek przycięć przy
wysokim obciążeniu najbardziej obciążonego wątku → wąskie gardło CPU). Oznaczone są jako „heurystyka” i nigdy nie zmieniają ustawień
gry ani sprzętu automatycznie.

## Gaming Lab (tylko DEMO)

Scenariusze syntetyczne (`hardware/demo_adapter.py`): stabilna gra, mikroprzycięcia, wąskie gardło CPU, przegrzewanie GPU,
awaria wentylatora, presja pamięci. Każdy scenariusz deklaruje reguły AI Doctor, które powinien wywołać — test
`test_demo_scenarios_trigger_expected_rules` sprawdza to automatycznie.
