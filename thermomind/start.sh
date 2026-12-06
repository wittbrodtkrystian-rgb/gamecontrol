#!/usr/bin/env bash
# ThermoMind AI — uruchomienie na Linuksie / macOS.
#   ./start.sh          monitorowanie tego komputera
#   ./start.sh demo     tryb demonstracyjny (dane syntetyczne, osobna baza)
#   ./start.sh check    autodiagnostyka czujników -> raport do przesłania
set -euo pipefail
cd "$(dirname "$0")"
MODE="${1:-}"
VPY="agent/.venv/bin/python"

if [ ! -x "$VPY" ]; then
  PY="$(command -v python3 || command -v python || true)"
  if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    echo "[BŁĄD] Potrzebny Python 3.10 lub nowszy." >&2; exit 1
  fi
  echo "[1/3] Tworzenie środowiska Pythona (jednorazowo)..."
  "$PY" -m venv agent/.venv
fi
if ! cmp -s agent/pyproject.toml agent/.venv/pyproject.installed; then
  echo "[2/3] Instalacja zależności agenta..."
  "$VPY" -m pip install --disable-pip-version-check -q -e "./agent[nvidia,keyring]"
  cp agent/pyproject.toml agent/.venv/pyproject.installed
fi
if [ "$MODE" != "check" ]; then
  if command -v npm >/dev/null; then
    if [ ! -f web/node_modules/.package-lock.json ] || ! cmp -s web/package-lock.json web/node_modules/.tm-lock; then
      echo "[3/3] Instalacja pakietów interfejsu..."
      (cd web && npm install --no-audit --no-fund --loglevel=error && cp package-lock.json node_modules/.tm-lock)
    fi
    echo "[3/3] Budowanie interfejsu..."
    (cd web && npm run build --silent >/dev/null)
  elif [ ! -f web/dist/index.html ]; then
    echo "[UWAGA] Brak Node.js — interfejs nie zostanie zbudowany (https://nodejs.org/)."
  fi
fi
case "$MODE" in
  check) exec "$VPY" -m thermomind_agent --check ;;
  demo)  exec "$VPY" -m thermomind_agent --demo --open ;;
  *)     exec "$VPY" -m thermomind_agent --open ;;
esac
