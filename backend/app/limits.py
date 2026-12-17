"""Tope de peticiones por visitante. Evita que alguien pruebe contraseñas o acapare el servidor."""

from __future__ import annotations

import asyncio
import logging

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import cache

log = logging.getLogger(__name__)
# (comienzo de la ruta, peticiones POST por minuto). Vale la primera que coincide.
LIMITS = (("/api/auth/login", 10), ("/api/auth/register", 5), ("/api/export/", 20), ("/api/ai/", 40), ("/api/", 600))


class RateLimit:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "POST":
            rule = next((r for r in LIMITS if scope["path"].startswith(r[0])), None)
            who = scope["client"][0] if scope.get("client") else "?"
            if rule and await asyncio.to_thread(cache.hits, f"tope:{rule[0]}:{who}", 60) > rule[1]:
                log.warning("Tope de peticiones en %s", rule[0])
                return await JSONResponse({"detail": "Demasiadas peticiones seguidas. Espera un minuto."}, 429,
                                          {"Retry-After": "60"})(scope, receive, send)
        await self.app(scope, receive, send)
