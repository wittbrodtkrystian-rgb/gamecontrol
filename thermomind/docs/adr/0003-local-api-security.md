# ADR 0003 — Model bezpieczeństwa lokalnego API

**Status:** przyjęte (v0.3)

Lokalny serwer diagnostyczny to powierzchnia ataku (inne strony WWW w przeglądarce, DNS rebinding, inne procesy, sieć LAN).

## Decyzja
- Bind wyłącznie na `127.0.0.1`. Inny adres wymaga jawnego `--allow-remote` **oraz** certyfikatu TLS (`--tls-cert/--tls-key`).
- Losowy token (`secrets.token_urlsafe(32)`) w pliku `api-token` z uprawnieniami 0600; nagłówek `X-ThermoMind-Token`
  (WebSocket: parametr `token`), porównanie w stałym czasie. Bez tokenu dostępne jest tylko `/api/health`.
- Allowlista nagłówka `Host` (ochrona przed DNS rebinding) i sprawdzanie `Origin` dla żądań z przeglądarki; brak CORS.
- Nagłówki: CSP (`default-src 'self'`, bez `unsafe-eval`, `frame-ancestors 'none'`), `nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy` (mikrofon tylko dla własnej strony — test audio).
- Walidacja wejścia przez pydantic (zakresy liczbowe, długości, wzorce nazw plików, adres LHM tylko lokalny),
  ochrona serwowania plików przed path traversal.

Szczegóły i zagrożenia: [SECURITY.md](../SECURITY.md).
