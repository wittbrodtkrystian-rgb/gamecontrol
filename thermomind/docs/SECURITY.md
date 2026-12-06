# Bezpieczeństwo i prywatność

## Model zagrożeń (agent lokalny)

| Zagrożenie | Zabezpieczenie |
|---|---|
| Dostęp z sieci LAN | bind tylko `127.0.0.1`; inny adres wymaga `--allow-remote` **i** TLS |
| Złośliwa strona WWW w przeglądarce (CSRF, odczyt API) | token w nagłówku (nie w cookie), brak CORS, kontrola `Origin` |
| DNS rebinding | allowlista nagłówka `Host` (`127.0.0.1`, `localhost`, `[::1]` + port) → 403 |
| Inne konto na tym komputerze | plik tokenu z uprawnieniami 0600 w katalogu danych użytkownika |
| XSS / clickjacking interfejsu | CSP `default-src 'self'` bez `unsafe-eval`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, escapowanie w raportach HTML |
| Nieprawidłowe dane wejściowe | pydantic (zakresy, długości, wzorce), adres LHM tylko lokalny, ochrona przed path traversal |
| Wyciek kluczy API | klucze w zmiennych środowiskowych `THERMOMIND_<DOSTAWCA>_API_KEY` lub systemowym keyring; nigdy w `settings.json`, logach ani odpowiedziach API |
| Szkodliwe zmiany sprzętu | brak jakiegokolwiek zapisu do sprzętu: ThermoMind nie zmienia napięć, taktowań, limitów mocy, BIOS ani wentylatorów |

Uprawnienia: agent działa jako zwykły użytkownik. Uprawnienia administratora są potrzebne tylko zewnętrznym narzędziom
(LibreHardwareMonitor, smartctl, PresentMon/ETW) — można je przyznać selektywnie.

## Prywatność

- Brak telemetrii, analityki i automatycznych aktualizacji z połączeniem sieciowym.
- Jedyne połączenia wychodzące: opcjonalne objaśnienia LLM po włączeniu w ustawieniach. Dla usług chmurowych wymagana jest
  osobna zgoda, a interfejs pokazuje dokładny ładunek przed wysłaniem. Ładunek zawiera wyniki diagnozy i nazwy modeli CPU/GPU,
  bez numerów seryjnych, nazw użytkownika, ścieżek ani nazwy komputera.
- SMART: numery seryjne dysków nie są zapisywane.
- Test mikrofonu przetwarza dźwięk wyłącznie w przeglądarce; nic nie jest zapisywane ani wysyłane.

## Zdalne monitorowanie (planowane)

Funkcja niewdrożona w v0.3. Docelowa architektura:

1. **Parowanie kodem QR** — wymiana kluczy publicznych X25519 między agentem a telefonem, bez kont i haseł w pierwszej wersji.
2. **Szyfrowanie end-to-end** (X25519 + ChaCha20-Poly1305): przekaźnik widzi tylko zaszyfrowane ramki i identyfikatory urządzeń.
3. **Połączenie wychodzące** z agenta do przekaźnika (WebSocket/TLS) — żadnych otwartych portów ani przekierowań w routerze.
4. **Powiadomienia push** (APNs/FCM) zawierają tylko ogólny typ alertu, bez wartości pomiarów.
5. **Tylko odczyt** — zdalne zmiany ustawień sprzętu są wyłączone z założenia; ustawienia samego agenta wymagają ponownego potwierdzenia lokalnie.
6. **Zgoda** — synchronizacja z chmurą domyślnie wyłączona, włączana świadomie w Ustawieniach → Prywatność; możliwość cofnięcia i usunięcia danych.

## Zgłaszanie problemów

Problemy bezpieczeństwa należy zgłaszać prywatnie właścicielowi repozytorium, nie w publicznym zgłoszeniu.
