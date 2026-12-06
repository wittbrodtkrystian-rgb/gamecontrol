@echo off
rem ThermoMind AI - uruchomienie na Windows.
rem   start.bat          monitorowanie tego komputera (otwiera przegladarke)
rem   start.bat demo     tryb demonstracyjny (dane syntetyczne, osobna baza)
rem   start.bat check    autodiagnostyka czujnikow -> raport do przeslania
setlocal EnableExtensions
chcp 65001 >nul
title ThermoMind AI
cd /d "%~dp0"
set "MODE=%~1"
set "VPY=agent\.venv\Scripts\python.exe"

rem --- 1. Python 3.10+ -------------------------------------------------------
if exist "%VPY%" goto :deps
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto :nopython
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul || goto :nopython
echo [1/3] Tworzenie srodowiska Pythona (jednorazowo)...
%PY% -m venv agent\.venv || goto :fail

rem --- 2. Zaleznosci agenta (ponownie tylko po zmianie pyproject.toml) -------
:deps
fc /b agent\pyproject.toml agent\.venv\pyproject.installed >nul 2>nul && goto :web
echo [2/3] Instalacja zaleznosci agenta...
"%VPY%" -m pip install --disable-pip-version-check -q -e ".\agent[nvidia,windows,keyring]" || goto :fail
copy /y agent\pyproject.toml agent\.venv\pyproject.installed >nul

rem --- 3. Interfejs (wymaga Node.js; autodiagnostyka dziala bez niego) -------
:web
if /i "%MODE%"=="check" goto :run
where npm >nul 2>nul || goto :nonode
pushd web
if not exist node_modules\.package-lock.json (set "NEEDINSTALL=1") else (fc /b package-lock.json node_modules\.tm-lock >nul 2>nul || set "NEEDINSTALL=1")
if defined NEEDINSTALL (
  echo [3/3] Instalacja pakietow interfejsu...
  call npm install --no-audit --no-fund --loglevel=error || (popd & goto :fail)
  copy /y package-lock.json node_modules\.tm-lock >nul
)
echo [3/3] Budowanie interfejsu...
call npm run build --silent >nul || (popd & goto :fail)
popd
goto :run

:nonode
if exist web\dist\index.html goto :run
echo [UWAGA] Brak Node.js - interfejs nie zostanie zbudowany. Zainstaluj Node.js LTS z https://nodejs.org/
echo         Agent wystartuje, a strona w przegladarce pokaze instrukcje.

rem --- Start ----------------------------------------------------------------
:run
net session >nul 2>nul || echo [UWAGA] Bez uprawnien administratora czesc czujnikow (LibreHardwareMonitor, SMART) moze byc niedostepna.
if /i "%MODE%"=="check" (
  "%VPY%" -m thermomind_agent --check
  echo.
  echo Przeslij plik thermomind-check-*.txt wskazany powyzej.
  goto :end
)
if /i "%MODE%"=="demo" (
  "%VPY%" -m thermomind_agent --demo --open
) else (
  "%VPY%" -m thermomind_agent --open
)
goto :end

:nopython
echo [BLAD] Nie znaleziono Pythona 3.10 lub nowszego.
echo        Zainstaluj go z https://www.python.org/downloads/ i zaznacz "Add python.exe to PATH".
goto :end

:fail
echo [BLAD] Instalacja nie powiodla sie - szczegoly powyzej.

:end
echo.
pause
endlocal
