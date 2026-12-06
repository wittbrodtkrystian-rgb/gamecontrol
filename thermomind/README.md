# ThermoMind AI v0.3 — Glass Premium

Lokalne centrum monitorowania, diagnostyki i optymalizacji komputera: telemetria sprzętu na żywo, AI Doctor (diagnostyka offline),
Black Box (czarna skrzynka z raportami incydentów), Gaming Center (FPS / 1% low / frametime przez PresentMon) i Hardware Health.

> Projekt żyje w katalogu `thermomind/` repozytorium i jest niezależny od aplikacji GameControl w katalogu głównym.

## Najważniejsze zasady

- **Brak fikcyjnych danych w trybie rzeczywistym.** Brak czujnika = „Brak danych”. Tryb demonstracyjny (`--demo`) jest osobnym procesem,
  z osobną bazą (`thermomind-demo.db`), wyraźnie oznaczonym w interfejsie (znacznik + baner).
- **Tylko odczyt.** ThermoMind nie zmienia napięć, taktowań, limitów mocy, BIOS ani krzywych wentylatorów.
- **Brak telemetrii.** Nic nie opuszcza komputera. Opcjonalne objaśnienia LLM w chmurze wymagają włączenia, osobnej zgody
  i pokazują dokładny (zanonimizowany) ładunek przed wysłaniem. Ollama działa lokalnie.
- **Agent słucha tylko na 127.0.0.1**, wymaga tokenu, sprawdza nagłówki Host/Origin (ochrona przed DNS rebinding). Szczegóły: [docs/SECURITY.md](docs/SECURITY.md).

## Wymagania

| Składnik | Wersja |
|---|---|
| Python | 3.10+ (testy uruchamiane na 3.13) |
| Node.js | 20+ (tylko do zbudowania interfejsu) |
| Windows (zalecane źródła) | [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) (temperatury CPU/płyty, wentylatory), sterownik NVIDIA (NVML), [smartmontools](https://www.smartmontools.org/) (SMART), [Intel PresentMon](https://github.com/GameTechDev/PresentMon) (FPS) |
| Linux | psutil/hwmon działa bez dodatków; `smartctl` opcjonalnie |

Wszystkie źródła poza psutil są opcjonalne — bez nich odpowiednie widżety pokazują „Brak danych” z podpowiedzią, co zainstalować.

## Szybki start

**Windows:** zainstaluj [Python 3.10+](https://www.python.org/downloads/) (zaznacz „Add python.exe to PATH”) i [Node.js LTS](https://nodejs.org/), potem kliknij dwukrotnie:

| Plik | Co robi |
|---|---|
| `start.bat` | instaluje zależności (za pierwszym razem), buduje interfejs i uruchamia monitorowanie tego komputera w przeglądarce |
| `sprawdz-czujniki.bat` | autodiagnostyka: sprawdza każde źródło danych i zapisuje raport `thermomind-check-*.txt` (bez danych osobistych) — do przesłania przy zgłaszaniu problemu |
| `demo.bat` | tryb demonstracyjny (dane syntetyczne) |

Dla pełnych danych czujników uruchom skrypt **jako administrator** (prawy przycisk → Uruchom jako administrator) i miej włączony LibreHardwareMonitor.
Skrypty `.bat` nie zostały jeszcze uruchomione na Windows (brak Windowsa w środowisku, w którym powstały) — w razie błędu użyj kroków ręcznych poniżej.

**Linux / macOS:** `./start.sh`, `./start.sh check`, `./start.sh demo` (sprawdzone na Linuksie na czystej kopii repozytorium).

## Autodiagnostyka źródeł danych

```bash
python -m thermomind_agent --check
```

Wykrywa adaptery, wykonuje 3 prawdziwe odczyty i wypisuje: środowisko (system, uprawnienia administratora, smartctl, PresentMon),
stan każdego adaptera z powodem niedostępności, listę kluczowych pomiarów (dostępne / brak) i wszystkie metryki z wartościami.
Raport (TXT + JSON) trafia do katalogu danych. Nie zawiera nazwy komputera, nazwy użytkownika, ścieżek domowych, numerów seryjnych ani tokenu.

## Uruchomienie ręczne

### 1. Agent (backend)

```bash
cd thermomind/agent
python -m venv .venv
# Windows:  .venv\Scripts\activate      Linux/macOS:  source .venv/bin/activate
pip install -e ".[dev]"            # + ".[nvidia]" dla kart NVIDIA, ".[windows]" dla WMI/LHM, ".[keyring]" dla kluczy API
```

### 2. Interfejs (jednorazowe zbudowanie)

```bash
cd thermomind/web
npm install
npm run build                      # tworzy web/dist, który agent serwuje sam
```

### 3. Start

```bash
cd thermomind/agent
python -m thermomind_agent          # monitorowanie TEGO komputera
python -m thermomind_agent --demo   # tryb demonstracyjny (dane syntetyczne, osobna baza)
```

Agent wypisze adres, np. `http://127.0.0.1:8765/` — otwórz go w przeglądarce (token jest wstrzykiwany do strony automatycznie).

Przydatne opcje: `--open` (otwórz przeglądarkę), `--check` (autodiagnostyka), `--port 8765`, `--data-dir <katalog>`, `--print-token`, `--log-level debug`.
Dane i ustawienia: Windows `%LOCALAPPDATA%\ThermoMind`, Linux `~/.local/share/thermomind`.

**Windows — pełne dane czujników:** uruchom LibreHardwareMonitor jako administrator i włącz *Options → Remote Web Server → Run*
(domyślnie `http://127.0.0.1:8085/data.json`) albo pozostaw go uruchomionego dla WMI. SMART wymaga `smartctl` w PATH i uprawnień administratora.
FPS: wskaż `PresentMon.exe` w *Ustawienia → Źródła danych*.

### Tryb deweloperski interfejsu

```bash
python -m thermomind_agent --demo                  # terminal 1 — wypisze adres dev z #token=...
cd thermomind/web && npm run dev                   # terminal 2 — otwórz adres http://localhost:5173/#token=...
```

Vite przekazuje `/api` i `/ws` do agenta (`THERMOMIND_AGENT`, domyślnie `http://127.0.0.1:8765`). Token z adresu trafia do `sessionStorage` i znika z paska adresu.

## Testy

```bash
cd thermomind/agent && pytest                 # 91 testów: adaptery (fixture'y), AI Doctor, Black Box, gaming, Health, API/bezpieczeństwo, autodiagnostyka
cd thermomind/web   && npm test               # 24 testy: i18n PL/EN, układ pulpitu, formatowanie, magazyn telemetrii, ocena audio
cd thermomind/web   && npm run typecheck
cd thermomind/web   && npm run build && npm run e2e   # Playwright: agent --demo + wszystkie strony, desktop i telefon, 3 motywy
```

Smoke test E2E uruchamia agenta w trybie DEMO w katalogu tymczasowym, sprawdza 401 bez tokenu i 403 dla obcego nagłówka Host,
dostosowanie pulpitu, scenariusz Gaming Lab → wykrycie w AI Doctor, zapis incydentu, przełączenie języka, brak poziomego przewijania
i brak błędów konsoli. Zrzuty ekranu trafiają do `web/test-results/e2e/`.

## Status funkcji (v0.3)

Legenda: ✅ zaimplementowane i przetestowane · 🧪 zaimplementowane, zweryfikowane tylko na danych testowych (fixture'ach) · 🗓 planowane

| Obszar | Status | Uwagi |
|---|---|---|
| Agent, API, WebSocket, bezpieczeństwo (token, Host, Origin, CSP) | ✅ | testy API + E2E |
| Odczyt psutil (CPU, RAM, dyski, bateria, hwmon na Linuksie) | ✅ | sprawdzone na Linuksie; na Windows taktowanie z psutil jest nominalne i oznaczone „≈” |
| LibreHardwareMonitor (WMI / HTTP) | 🧪 | parser sprawdzony na zapisanym `data.json`; brak testu na fizycznym Windows w tej sesji |
| NVIDIA NVML | 🧪 | testy na atrapie modułu `pynvml` |
| SMART (smartctl JSON) | 🧪 | fixture'y NVMe i ATA |
| PresentMon (CSV v1/v2) | 🧪 | fixture'y CSV; uruchamianie procesu niesprawdzone na Windows |
| Dziennik zdarzeń Windows (Kernel-Power 41, 6008, 1001, WHEA) | 🧪 | fixture'y XML z `wevtutil` |
| AMD ADLX, Perf Counters, WMI Thermal Zone | 🗓 | pokazywane w Ustawieniach jako źródła planowane |
| Pulpit: widżety, min/śr./maks, wykresy, układ (kolejność, rozmiar, ukrywanie, przeciąganie) | ✅ | zapis układu w przeglądarce |
| Historia SQLite (próbki 48 h, agregaty minutowe 90 dni, retencja) | ✅ | WAL, zapis partiami |
| AI Doctor — 18 reguł, pewność potwierdzone/prawdopodobne/możliwe, dowody, alternatywy | ✅ | działa offline |
| AI Doctor — objaśnienia LLM (Ollama, OpenAI, Anthropic, Gemini) | 🧪 | testy na atrapie HTTP; domyślnie wyłączone |
| Black Box — bufor, sesje, wykrywanie nieczystego zamknięcia, raporty, eksport JSON/MD/HTML | ✅ | |
| Gaming Center — wykrywanie gier, sesje, 1%/0.1% low, mikroprzycięcia, porównania, profile, sugestie | ✅ / 🧪 | logika ✅; pomiar FPS na żywo wymaga PresentMon (🧪) |
| Gaming Lab (scenariusze DEMO) | ✅ | tylko w trybie `--demo` |
| Hardware Health 0–100 z metodologią i pokryciem danych | ✅ | [docs/HEALTH-SCORE.md](docs/HEALTH-SCORE.md) |
| Audio: test mikrofonu (Web Audio, lokalnie) | ✅ | equalizer, profile, zarządzanie urządzeniami — 🗓 |
| Nakładka OSD | 🗓 | |
| Zdalne monitorowanie, wiele komputerów | 🗓 | architektura: [docs/SECURITY.md](docs/SECURITY.md#zdalne-monitorowanie-planowane) |
| Plany FREE / PRO / BUSINESS | 🗓 | architektura w `core/features.py`, **nieegzekwowana** — wszystkie gotowe funkcje są dostępne |
| Powłoka desktopowa (Tauri) | 🗓 | [ADR 0001](docs/adr/0001-python-agent-web-ui.md) |

## Zmierzone zużycie zasobów

Pomiar w tej sesji (kontener Linux, 4 rdzenie, źródło: tylko psutil, okno 60 s po rozgrzaniu):

| Stan | CPU (% jednego rdzenia) | RAM (RSS) |
|---|---|---|
| Brak otwartego interfejsu (odczyt co 5 s) | 0,37% | 61 MB |
| Interfejs otwarty (odczyt co 1 s, WebSocket) | 0,53% | 63 MB |

Na Windows z LHM/NVML/SMART wartości będą inne — agent mierzy siebie na bieżąco (*Ustawienia → Zużycie zasobów*, widżet *System*).
Interfejs: pakiet startowy ~85 kB gzip + ECharts ~188 kB gzip (osobny plik, cache), rzadziej używane strony ładowane leniwie.

## Struktura

```
thermomind/
  agent/                 Python: FastAPI + psutil + SQLite
    thermomind_agent/
      hardware/          adaptery: psutil, LHM, NVML, SMART, demo + HardwareEngine
      doctor/            reguły diagnostyczne, progi producentów, komunikaty PL/EN, LLM
      blackbox/          detektor zdarzeń, rejestrator sesji, dziennik Windows, raporty
      gaming/            PresentMon, metryki klatek, wykrywanie gier, sugestie
      health/            wskaźnik kondycji, trendy chłodzenia, raport okresowy
      storage/           SQLite (WAL), zapis partiami, agregaty
      api/               endpointy HTTP/WS, middleware bezpieczeństwa
    tests/               pytest + fixture'y
  web/                   React 19 + TypeScript + Vite + Tailwind v4 + ECharts
  shared/                telemetry.schema.json — kontrakt agent ↔ interfejs (generowany)
  docs/                  architektura, ADR, bezpieczeństwo, metodologie, licencje
```

Więcej: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/GAMING.md](docs/GAMING.md) · [docs/THIRD-PARTY.md](docs/THIRD-PARTY.md)
