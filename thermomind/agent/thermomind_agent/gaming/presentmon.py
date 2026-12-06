"""Integracja z Intel PresentMon (MIT) — pomiar czasu klatek przez ETW, bez ingerencji w pamięć gry.

PresentMon nie wstrzykuje kodu do procesu gry, więc nie koliduje z systemami anti-cheat.
Wymaga uprawnień administratora lub członkostwa w grupie „Performance Log Users”.
Parser obsługuje format CSV PresentMon 1.x (msBetweenPresents) i 2.x (MsBetweenPresents / FrameTime).
"""
from __future__ import annotations

import csv
import logging
import os
import subprocess
import sys
import threading
from collections import deque

log = logging.getLogger("thermomind.presentmon")

FRAMETIME_COLUMNS = ("MsBetweenPresents", "msBetweenPresents", "FrameTime", "MsBetweenDisplayChange")
APP_COLUMNS = ("Application", "ProcessName")


class PresentMonParser:
    def __init__(self) -> None:
        self.header: list[str] | None = None
        self._ft_i: int | None = None
        self._app_i: int | None = None

    def feed(self, line: str) -> tuple[str, float] | None:
        line = line.strip()
        if not line:
            return None
        row = next(csv.reader([line]))
        if self.header is None or (row and row[0] in APP_COLUMNS):
            self.header = row
            self._ft_i = next((row.index(c) for c in FRAMETIME_COLUMNS if c in row), None)
            self._app_i = next((row.index(c) for c in APP_COLUMNS if c in row), None)
            return None
        if self._ft_i is None or self._ft_i >= len(row):
            return None
        try:
            ft = float(row[self._ft_i])
        except ValueError:
            return None  # np. "NA" dla klatek odrzuconych
        if not (0 < ft < 5000):
            return None
        app = row[self._app_i] if self._app_i is not None and self._app_i < len(row) else ""
        return app, ft


def parse_csv_text(text: str) -> list[tuple[str, float]]:
    p = PresentMonParser()
    return [r for r in (p.feed(line) for line in text.splitlines()) if r]


class PresentMonRunner:
    def __init__(self, path: str | None) -> None:
        self.path = path
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._frames: deque = deque(maxlen=50000)
        self._lock = threading.Lock()
        self.process_name: str | None = None
        self.error: str | None = None

    @property
    def available(self) -> bool:
        return bool(self.path and os.path.isfile(self.path) and sys.platform == "win32")

    def reason(self) -> str:
        if sys.platform != "win32":
            return "PresentMon działa tylko w Windows"
        if not self.path:
            return "Nie ustawiono ścieżki do PresentMon (Ustawienia → Gaming)"
        if not os.path.isfile(self.path):
            return "Nie znaleziono pliku PresentMon pod wskazaną ścieżką"
        return self.error or "Gotowy"

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, process_name: str) -> bool:
        if not self.available or self.running:
            return self.running
        args = [self.path, "--output_stdout", "--no_console_stats", "--stop_existing_session", "--session_name", "ThermoMind",
                "--process_name", process_name]
        try:
            self._proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                          creationflags=0x08000000)
        except OSError as e:
            self.error = f"Nie udało się uruchomić PresentMon: {e}"
            return False
        self.process_name = process_name
        self._thread = threading.Thread(target=self._reader, daemon=True, name="presentmon")
        self._thread.start()
        return True

    def _reader(self) -> None:
        parser = PresentMonParser()
        assert self._proc and self._proc.stdout
        for line in self._proc.stdout:
            r = parser.feed(line)
            if r:
                with self._lock:
                    self._frames.append(r[1])
        if self._proc and self._proc.returncode not in (None, 0):
            self.error = f"PresentMon zakończył się kodem {self._proc.returncode} (uprawnienia administratora?)"

    def drain(self) -> list[float]:
        with self._lock:
            out = list(self._frames)
            self._frames.clear()
        return out

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
        self.process_name = None
