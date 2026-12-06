# ADR 0001 — Agent w Pythonie + interfejs WWW teraz, powłoka Tauri później

**Status:** przyjęte (v0.3)

## Kontekst
Repozytorium zawiera aplikację GameControl (Next.js). ThermoMind to osobny produkt desktopowy, który musi czytać czujniki
systemowe, działać offline i zużywać mało zasobów. Specyfikacja dopuszcza Tauri/Rust lub Electron.

## Decyzja
- Osobny katalog `thermomind/`; GameControl pozostaje nietknięty (inny produkt, inny stos — nie przepisujemy go).
- **Agent w Pythonie (FastAPI + psutil)**: najszybsza droga do działających i testowalnych adapterów (psutil, NVML przez
  `nvidia-ml-py`, WMI, smartctl JSON, PresentMon CSV), bogate testy z fixture'ami.
- **Interfejs WWW (React + Vite)** serwowany przez agenta na 127.0.0.1 — ten sam kod trafi później do okna Tauri.
- Electron odrzucony: ~150–300 MB RAM samego okna stoi w sprzeczności z wymaganiem niskiego zużycia zasobów.

## Konsekwencje
- Ścieżka migracji: v0.4 — powłoka **Tauri** (WebView systemowy) uruchamiająca agenta jako proces podrzędny (sidecar,
  spakowany PyInstallerem) oraz ikona w zasobniku. Później możliwe przepisanie gorących ścieżek agenta do Rusta
  bez zmiany kontraktu (`shared/telemetry.schema.json`).
- Zmierzone zużycie agenta w v0.3: ~0,4–0,5% jednego rdzenia i ~60 MB RSS (Linux, psutil) — patrz README.
