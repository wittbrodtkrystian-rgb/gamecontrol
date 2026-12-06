# Licencje komponentów zewnętrznych

Wersje sprawdzone w `node_modules` i środowisku Pythona tej sesji.

## Dołączane (zależności)

| Komponent | Wersja | Licencja | Użycie |
|---|---|---|---|
| FastAPI | 0.165 | MIT | API agenta |
| Starlette | 1.10 | BSD-3-Clause | ASGI |
| Uvicorn | 0.55 | BSD-3-Clause | serwer |
| websockets | 17.4 | BSD-3-Clause | WebSocket |
| pydantic | 2.14 | MIT | modele, walidacja |
| psutil | 7.2 | BSD-3-Clause | czujniki systemowe |
| httpx | 0.29 | BSD-3-Clause | LHM HTTP, LLM |
| nvidia-ml-py (opcjonalnie) | ≥12.535 | BSD-3-Clause | NVML |
| wmi, pywin32 (opcjonalnie, Windows) | — | MIT / PSF | WMI |
| keyring (opcjonalnie) | ≥24 | MIT | przechowywanie kluczy API |
| React, React DOM | 19.3 | MIT | interfejs |
| Apache ECharts | 6.1 | Apache-2.0 | wykresy |
| ZRender | 6.1 | BSD-3-Clause | renderer ECharts |
| Framer Motion | 15.0 | MIT | animacje |
| Lucide | 1.88 | ISC | ikony |
| Tailwind CSS | 4.3 | MIT | style (tylko przy budowaniu) |

## Narzędzia zewnętrzne (NIE dołączane — użytkownik instaluje sam)

| Narzędzie | Licencja | Uwagi |
|---|---|---|
| LibreHardwareMonitor | MPL-2.0 | ThermoMind tylko czyta jego WMI / `data.json`; nie linkuje ani nie redystrybuuje kodu |
| Intel PresentMon | MIT | uruchamiany jako osobny proces; redystrybucja możliwa w przyszłości z zachowaniem informacji o licencji |
| smartmontools (smartctl) | GPL-2.0 | uruchamiany jako osobny proces (bez linkowania) — nie wpływa na licencję ThermoMind |
| Ollama | MIT | opcjonalny lokalny serwer LLM |

Fonty: systemowe (brak pobierania z Google Fonts). Ikona aplikacji: własna (SVG).
