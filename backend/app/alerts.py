"""Alertas: comparan el pronóstico de los próximos días con el umbral de cada zona guardada."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import numpy as np
from sqlalchemy import text

from . import cache
from .config import settings
from .db import engine
from .engine.model import Levers, index, simulate_state
from .store import Store, get_store

log = logging.getLogger(__name__)
VARIABLES = {
    "rain_72h": {"label": "Lluvia pronosticada en 3 días", "unit": "mm", "min": 1, "max": 300, "default": 25},
    "tmax_7d": {"label": "Temperatura máxima en 7 días", "unit": "°C", "min": -10, "max": 45, "default": 25},
    "landslide_72h": {"label": "Índice de deslizamiento con la lluvia pronosticada", "unit": "puntos", "min": 1, "max": 100, "default": 60},
}


def forecast(lon: float, lat: float) -> dict:
    key = f"forecast:{lon:.2f}:{lat:.2f}"
    if hit := cache.get(key):
        return hit
    r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=30, params={
        "latitude": round(lat, 2), "longitude": round(lon, 2), "forecast_days": 7, "timezone": "America/La_Paz",
        "daily": "precipitation_sum,temperature_2m_max"})
    r.raise_for_status()
    d = r.json()["daily"]
    out = {"days": d["time"], "rain": [v or 0 for v in d["precipitation_sum"]], "tmax": [v for v in d["temperature_2m_max"] if v is not None]}
    cache.put(key, out, 3 * 3600)
    return out


def landslide_with_rain(store: Store, mask: np.ndarray, mm: float) -> float:
    """Percentil 90 del índice en la zona si en 3 días cayeran `mm` milímetros."""
    c = store.cells(store.years[-1])
    s = simulate_state(c, Levers(), mask)
    s.rain_ratio = s.rain_ratio / np.maximum(s.rain_mm, 1e-6) * mm
    return float(np.percentile(index("landslide", c, s)[mask], 90))


def evaluate(store: Store, geom: dict, variable: str) -> float:
    from .scenario import GeometryZone, resolve_zone

    mask, _, _ = resolve_zone(store, GeometryZone(type="geometry", geometry=geom))
    lon, lat = store.centroid[mask].mean(0)
    f = forecast(float(lon), float(lat))
    if variable == "tmax_7d":
        return float(max(f["tmax"]))
    rain = float(sum(f["rain"][:3]))
    return rain if variable == "rain_72h" else landslide_with_rain(store, mask, rain)


def check(user_id: int | None = None) -> int:
    """Revisa las alertas activas y crea una notificación cuando una pasa a superar su umbral."""
    store, fired = get_store(), 0
    with engine.connect() as cx:
        rows = cx.execute(text(
            "SELECT al.id, al.variable, al.threshold, al.firing, ar.name, ST_AsGeoJSON(ar.geom) AS geom "
            "FROM alerts al JOIN areas ar ON ar.id = al.area_id WHERE al.enabled AND (CAST(:u AS int) IS NULL OR ar.user_id = :u)"),
            {"u": user_id}).all()
    for a in rows:
        try:
            value = evaluate(store, json.loads(a.geom), a.variable)
        except Exception as e:  # noqa: BLE001 - una zona con fallo no debe frenar a las demás
            log.warning("alerta %s: %s", a.id, e)
            continue
        over = value >= a.threshold
        with engine.begin() as cx:
            cx.execute(text("UPDATE alerts SET last_value = :v, checked_at = now(), firing = :f WHERE id = :i"),
                       {"v": value, "f": over, "i": a.id})
            if over and not a.firing:  # solo al cruzar el umbral, para no repetir el aviso
                v = VARIABLES[a.variable]
                msg = f"{a.name}: {v['label'].lower()} de {value:.0f} {v['unit']}, sobre tu umbral de {a.threshold:.0f}."
                cx.execute(text("INSERT INTO notifications (alert_id, message, value) VALUES (:a, :m, :v)"),
                           {"a": a.id, "m": msg, "v": value})
                fired += 1
    return fired


async def watch() -> None:
    while True:
        try:
            await asyncio.to_thread(check)
        except Exception:
            log.exception("falló la revisión de alertas")
        await asyncio.sleep(settings.alerts_every_hours * 3600)
