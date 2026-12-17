"""Datos de solo lectura: rejilla, capas, superposiciones y metadatos."""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import text

from ..alerts import VARIABLES as ALERT_VARIABLES
from ..db import engine
from ..engine.model import FACTOR_LABEL, HAZARD_LABEL, LEVEL_EDGES, LEVELS, LEVER_LABEL, MODEL_VERSION, RELEVANT, WEIGHTS, Levers
from ..pack import pack
from ..situations import SITUATIONS
from ..store import YEARLY, Store, get_store

router = APIRouter(prefix="/api", tags=["datos"])
StoreDep = Annotated[Store, Depends(get_store)]
DAY = {"Cache-Control": "public, max-age=3600"}

# rampa: colores que aplica el cliente; dominio: rango fijo para que los años sean comparables;
# open: hay valores por encima del rango y la leyenda lo dice.
LAYERS = {
    "elevation": {"label": "Elevación", "group": "Terreno", "unit": "m", "domain": [150, 6000], "ramp": "terrain"},
    "slope": {"label": "Pendiente", "group": "Terreno", "unit": "°", "domain": [0, 45], "ramp": "ochre"},
    "friction": {"label": "Resistencia del suelo", "group": "Terreno", "unit": "° de fricción", "domain": [12, 42], "ramp": "ochre_inv"},
    "ndvi": {"label": "Vegetación (NDVI)", "group": "Satélite", "unit": "", "domain": [0, 0.9], "ramp": "green", "yearly": True},
    "built": {"label": "Superficie urbana", "group": "Satélite", "unit": "%", "domain": [0, 100], "ramp": "violet", "yearly": True, "scale": 100},
    "ppt_year": {"label": "Lluvia anual", "group": "Clima", "unit": "mm", "domain": [200, 2600], "ramp": "blue", "yearly": True},
    "tmax_hot": {"label": "Temperatura máxima", "group": "Clima", "unit": "°C", "domain": [2, 36], "ramp": "heat", "yearly": True},
    "population": {"label": "Población", "group": "Personas", "unit": "hab./celda", "domain": [0, 3500], "ramp": "violet"},
    "hospital_min": {"label": "Tiempo al hospital", "group": "Personas", "unit": "min", "domain": [0, 240], "ramp": "ochre", "open": True},
    "road_density": {"label": "Densidad vial", "group": "Personas", "unit": "km/km²", "domain": [0, 25], "ramp": "blue"},
}
OVERLAYS = {"roads": "Vías principales", "rivers": "Ríos principales", "health": "Hospitales y clínicas",
            "provinces": "Límites provinciales", "municipalities": "Límites municipales", "landslides": "Deslizamientos cartografiados"}


@router.get("/meta")
def meta(store: StoreDep) -> dict:
    levers = {k: {"label": LEVER_LABEL[k], "min": s["minimum"], "max": s["maximum"], "default": s["default"]}
              for k, s in Levers.model_json_schema()["properties"].items()}
    return {
        "region": store.grid, "dataset_version": store.version, "model_version": MODEL_VERSION,
        "hazards": {h: {"label": HAZARD_LABEL[h], "weights": WEIGHTS[h], "factors": FACTOR_LABEL[h]} for h in HAZARD_LABEL},
        "levers": levers, "relevant": RELEVANT, "levels": {"labels": LEVELS, "edges": LEVEL_EDGES.tolist()},
        "layers": LAYERS, "overlays": OVERLAYS, "alert_variables": ALERT_VARIABLES, "situations": SITUATIONS,
        "sources": store.sources, "validation": store.validation,
    }


@router.get("/zones")
def zones(store: StoreDep, year: int | None = None) -> list[dict]:
    """Divisiones territoriales con su índice medio en cada riesgo, para recorrerlas y compararlas."""
    year = year or store.years[-1]
    if year not in store.years:
        raise HTTPException(422, "Año fuera de rango")
    i = store.years.index(year)
    hist = {h: store.history(h)[i] for h in HAZARD_LABEL}
    pop = store.static["population"]
    return [{"id": z.id, "name": z.name, "kind": z.kind, "box": z.box, "km2": len(z.cells) * store.cell_km2,
             "population": float(pop[z.cells].sum()), "index": {h: round(float(v[z.cells].mean()), 1) for h, v in hist.items()}}
            for z in store.zones.values()]


@router.get("/layers/{key}")
def layer(key: str, store: StoreDep, year: int | None = None) -> dict:
    if key not in LAYERS:
        raise HTTPException(404, "Esa capa no existe")
    if key in YEARLY:
        year = year or store.years[-1]
        if year not in store.years:
            raise HTTPException(422, "Año fuera de rango")
        v = store.yearly[key][store.years.index(year)]
    else:
        v = store.static[key]
    top = LAYERS[key]["domain"][1]
    return {"key": key, "year": year, "values": pack(v * LAYERS[key].get("scale", 1), 3 if top <= 1 else 1 if top <= 1000 else 0)}


@router.get("/overlays/{key}")
def overlay(key: str) -> Response:
    if key not in OVERLAYS:
        raise HTTPException(404, "Esa capa no existe")
    with engine.connect() as cx:
        body = cx.execute(text(
            "SELECT json_build_object('type', 'FeatureCollection', 'features', coalesce(json_agg(json_build_object("
            "'type', 'Feature', 'properties', json_build_object('name', name, 'kind', kind), "
            "'geometry', ST_AsGeoJSON(ST_Simplify(geom, 0.00005, true), 5)::json)), '[]'::json))::text FROM overlays WHERE layer = :k"),
            {"k": key}).scalar_one()
    return Response(body, media_type="application/geo+json", headers=DAY)


@router.get("/places")
def places(q: str) -> list[dict]:
    q = q.strip()[:60]
    if len(q) < 2:
        return []
    with engine.connect() as cx:
        rows = cx.execute(text(
            "SELECT id, name, kind, ST_AsGeoJSON(ST_Envelope(geom), 5) AS box FROM places "
            "WHERE unaccent(lower(name)) LIKE '%' || replace(replace(unaccent(lower(:q)), '%', ''), '_', '') || '%' "
            "ORDER BY (unaccent(lower(name)) LIKE unaccent(lower(:q)) || '%') DESC, length(name) LIMIT 8"), {"q": q}).all()
    return [{"id": r.id, "name": r.name, "kind": r.kind, "box": json.loads(r.box)} for r in rows]
