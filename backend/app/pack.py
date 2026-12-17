"""Vectores de celdas en base64: con medio millón de celdas, un arreglo JSON tarda más en leerse que en calcularse."""

from __future__ import annotations

import base64

import numpy as np


def pack(values: np.ndarray, digits: int) -> dict:
    """Enteros de 16 bits: valor = entero / 10^digits."""
    scale = 10**digits
    v = np.round(values * scale)
    if not (np.abs(v) <= 32767).all():
        raise ValueError("Hay huecos o valores que no caben en 16 bits")
    return {"b64": base64.b64encode(v.astype("<i2").tobytes()).decode(), "scale": scale}


def unpack(p: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(p["b64"]), "<i2").astype("f8") / p["scale"]


def runs(pos: np.ndarray) -> list[int]:
    """Posiciones crecientes como pares [huecos, celdas seguidas]: ocupa mil veces menos que la lista."""
    starts = np.flatnonzero(np.diff(pos, prepend=-2) != 1)
    first, size = pos[starts], np.diff(starts, append=len(pos))
    gap = first - np.concatenate([[0], (first + size)[:-1]])
    return np.column_stack([gap, size]).ravel().tolist()
