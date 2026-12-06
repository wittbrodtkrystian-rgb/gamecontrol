"""Zabezpieczenia lokalnego API.

* Agent nasłuchuje domyślnie tylko na 127.0.0.1.
* Kontrola nagłówka Host (ochrona przed DNS rebinding) i Origin (żądania z obcych stron).
* Token dostępu (losowy, w pliku 0600) wymagany dla /api/* i /ws/*; porównanie w stałym czasie.
* Brak nagłówków CORS — przeglądarka nie pozwoli obcej stronie odczytać odpowiedzi.
* Nagłówki bezpieczeństwa (CSP, nosniff, brak ramek, brak referrera).
"""
from __future__ import annotations

import hmac
from urllib.parse import parse_qs, urlparse

TOKEN_HEADER = "x-thermomind-token"
PUBLIC_PATHS = {"/api/health"}

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self' ws://127.0.0.1:* ws://localhost:* wss://127.0.0.1:* wss://localhost:*; font-src 'self'; media-src 'self' blob:; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
    (b"content-security-policy", CSP.encode()), (b"cross-origin-opener-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), geolocation=(), microphone=(self)"),
]


def _host_only(value: str) -> str:
    v = value.strip().lower()
    if v.startswith("["):
        return v[: v.index("]") + 1] if "]" in v else v
    return v.rsplit(":", 1)[0] if v.count(":") == 1 else v


class SecurityMiddleware:
    def __init__(self, app, token: str, allowed_hosts: set[str]) -> None:
        self.app = app
        self.token = token
        self.allowed = {h.lower() for h in allowed_hosts}

    async def _deny(self, scope, send, status: int, msg: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4403})
            return
        body = ('{"detail":"%s"}' % msg).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *SECURITY_HEADERS]})
        await send({"type": "http.response.body", "body": body})

    def _token_ok(self, scope, headers: dict) -> bool:
        provided = headers.get(TOKEN_HEADER, "")
        if not provided and scope["type"] == "websocket":
            provided = (parse_qs(scope.get("query_string", b"").decode()).get("token") or [""])[0]
        return bool(provided) and hmac.compare_digest(provided.encode(), self.token.encode())

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode(errors="replace") for k, v in scope.get("headers", [])}
        if _host_only(headers.get("host", "")) not in self.allowed:
            return await self._deny(scope, send, 403, "host not allowed")
        origin = headers.get("origin")
        if origin and (urlparse(origin).hostname or "").lower() not in {h.strip("[]") for h in self.allowed}:
            return await self._deny(scope, send, 403, "origin not allowed")
        path = scope.get("path", "")
        if (path.startswith("/api/") or path.startswith("/ws/")) and path not in PUBLIC_PATHS and not self._token_ok(scope, headers):
            return await self._deny(scope, send, 401, "missing or invalid token")
        if scope["type"] == "websocket":
            return await self.app(scope, receive, send)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + SECURITY_HEADERS
            await send(message)

        return await self.app(scope, receive, send_wrapper)
