# Hardware Health — metodologia wskaźnika (v1.0)

Wskaźnik 0–100 opisuje **obserwowane warunki pracy** komputera. **Nie jest prognozą żywotności** podzespołów i nie przewiduje awarii.
Kod: `agent/thermomind_agent/health/score.py`.

## Kategorie i wagi

| Kategoria | Waga | Dane | Wzór (wynik obcięty do 0–100) |
|---|---|---|---|
| Temperatury (`thermal`) | 30 | maksima minutowe CPU/GPU z 7 dni | `100 − 300·f_kryt − 100·f_ostrz`, gdzie f = odsetek minut z maksimum ≥ progu ostrzegawczego / krytycznego producenta |
| Dyski (`storage`) | 25 | SMART, najgorszy dysk | FAILED → 0; critical_warning → ≤10; oczekujące/nienaprawialne sektory → ≤30; realokowane → ≤80 (≤60 gdy > 50); błędy nośnika → ≤60; zużycie NVMe > 50% → ≤ 100 − 1,5·(zużycie − 50) (min. 20); błędy CRC → ≤95 |
| Stabilność (`stability`) | 20 | incydenty i zdarzenia krytyczne z 30 dni (wymaga ≥ 1 dnia historii) | `100 − 15·incydenty − 2·zdarzenia_krytyczne` |
| Trend chłodzenia (`cooling_trend`) | 15 | regresja liniowa dziennych median temperatury przy porównywalnym obciążeniu (min. 5 dni) | `100 − 10·max(0, wzrost °C/tydzień)` dla najgorszego trendu |
| Pamięć (`memory`) | 10 | minuty z RAM ≥ 95% z 7 dni | `100 − 200·f` |

Dla procesorów projektowo pracujących przy limicie temperatury (np. Ryzen 7000/9000) próg ostrzegawczy to Tjmax + 0,5 °C,
a krytyczny Tjmax + 2 °C — praca przy Tjmax pod obciążeniem nie obniża wyniku.

## Brakujące dane

- Kategoria bez danych jest **pomijana** (nie liczy się jako 100 ani 0), a wynik to średnia ważona dostępnych kategorii.
- **Pokrycie** = suma wag dostępnych kategorii / 100. Przy pokryciu < 30% wskaźnik nie jest liczony („Za mało danych”).
- **Zaufanie**: wysokie — pokrycie ≥ 80% i ≥ 7 dni historii; średnie — pokrycie ≥ 50%; w pozostałych przypadkach niskie.
- Interfejs pokazuje dla każdej kategorii wynik albo „Brak danych” wraz z powodem (np. brak smartctl).

## Ograniczenia

- Progi pochodzą z publicznych specyfikacji producentów i są przybliżeniem; nie uwzględniają np. temperatury otoczenia.
- SMART bywa raportowany niespójnie przez różnych producentów i kontrolery USB.
- Trend wymaga stabilnego profilu użytkowania; zmiana pory roku podnosi temperatury bez usterki.
