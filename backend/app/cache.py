"""Caché de respuestas lentas (IA local y pronóstico). Si Redis no está, todo sigue funcionando."""

from __future__ import annotations

import json
import logging
from typing import Any

import redis

from .config import settings

log = logging.getLogger(__name__)
_client = redis.Redis.from_url(settings.redis_url, socket_timeout=1, socket_connect_timeout=1)


def get(key: str) -> Any | None:
    try:
        raw = _client.get(key)
    except redis.RedisError as e:
        log.warning("Redis no disponible: %s", e)
        return None
    return json.loads(raw) if raw else None


def put(key: str, value: Any, ttl: int) -> None:
    try:
        _client.set(key, json.dumps(value, ensure_ascii=False), ex=ttl)
    except redis.RedisError as e:
        log.warning("Redis no disponible: %s", e)


def hits(key: str, seconds: int) -> int:
    """Veces que se ha llamado con esta clave en la ventana actual. Sin Redis no se cuenta."""
    try:
        with _client.pipeline() as p:
            n, _ = p.incr(key).expire(key, seconds, nx=True).execute()
        return n
    except redis.RedisError as e:
        log.warning("Redis no disponible: %s", e)
        return 0
