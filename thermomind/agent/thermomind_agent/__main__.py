"""Uruchomienie agenta: `python -m thermomind_agent [--demo]`."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .config import default_data_dir, load_or_create_token

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="thermomind-agent", description="ThermoMind AI — lokalny agent telemetrii")
    p.add_argument("--demo", action="store_true", help="tryb DEMONSTRACYJNY (dane syntetyczne, osobna baza)")
    p.add_argument("--host", default="127.0.0.1", help="adres nasłuchu (domyślnie tylko lokalnie)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--data-dir", type=Path, default=None)
    p.add_argument("--web-dist", type=Path, default=Path(__file__).resolve().parents[2] / "web" / "dist")
    p.add_argument("--allow-remote", action="store_true", help="zezwól na nasłuch poza localhost (wymaga TLS)")
    p.add_argument("--tls-cert", type=Path)
    p.add_argument("--tls-key", type=Path)
    p.add_argument("--print-token", action="store_true", help="wypisz token API i zakończ")
    p.add_argument("--check", action="store_true", help="sprawdź źródła danych, zapisz raport autodiagnostyki i zakończ")
    p.add_argument("--open", action="store_true", help="otwórz interfejs w przeglądarce po starcie")
    p.add_argument("--log-level", default="info")
    a = p.parse_args(argv)

    logging.basicConfig(level=a.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    data_dir = (a.data_dir or default_data_dir()).resolve()
    token = load_or_create_token(data_dir)
    if a.print_token:
        print(token)
        return 0
    if a.check:
        from .config import SettingsStore
        from .core.selfcheck import main_check

        return main_check(data_dir, SettingsStore(data_dir / "settings.json").settings)

    remote = a.host not in LOOPBACK
    if remote and not a.allow_remote:
        print("Odmowa: nasłuch poza localhost wymaga --allow-remote oraz certyfikatu TLS (--tls-cert/--tls-key).", file=sys.stderr)
        return 2
    if remote and not (a.tls_cert and a.tls_key):
        print("Odmowa: zdalny dostęp bez TLS jest niedozwolony.", file=sys.stderr)
        return 2

    import uvicorn

    from .api.app import create_app
    from .core.runtime import Runtime

    mode = "demo" if a.demo else "live"
    runtime = Runtime(mode, data_dir)
    hosts = {"127.0.0.1", "localhost", "[::1]"}
    if remote:
        hosts.add(a.host)
    app = create_app(runtime, token, a.web_dist if a.web_dist.is_dir() else None, hosts)
    scheme = "https" if a.tls_cert else "http"
    shown = "127.0.0.1" if a.host in ("0.0.0.0", "::") else a.host
    print(f"\n  ThermoMind AI agent {__version__} — tryb {'DEMO' if a.demo else 'RZECZYWISTY'}")
    print(f"  Dane: {data_dir}")
    print(f"  Interfejs: {scheme}://{shown}:{a.port}/")
    print(f"  (dev / Vite: http://localhost:5173/#token={token})\n")
    if not a.web_dist.is_dir():
        print("  Uwaga: brak zbudowanego interfejsu (web/dist) — uruchom `npm install && npm run build` w katalogu web.\n")
    if a.open:
        import threading
        import webbrowser

        threading.Timer(1.5, webbrowser.open, args=(f"{scheme}://{shown}:{a.port}/",)).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning", ssl_certfile=str(a.tls_cert) if a.tls_cert else None,
                ssl_keyfile=str(a.tls_key) if a.tls_key else None, ws_max_size=65536)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
