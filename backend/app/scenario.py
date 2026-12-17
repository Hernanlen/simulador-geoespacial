"""Un escenario = riesgo + año base + palancas + zona. Aquí se resuelve, calcula y registra."""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from functools import cached_property
from threading import Lock
from typing import Annotated, Literal

import numpy as np
import shapely
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from .db import engine
from .engine.model import (
    FACTOR_LABEL, HAZARD_LABEL, LEVELS, LEVER_LABEL, MODEL_VERSION, Hazard, Levers, level_of,
)
from .engine.simulate import Result, trend
from .fmt import num
from .store import Store


class PlaceZone(BaseModel):
    type: Literal["place"]
    id: int


class CircleZone(BaseModel):
    type: Literal["circle"]
    center: tuple[float, float]
    radius_m: float = Field(gt=100, le=50_000)


class GeometryZone(BaseModel):
    type: Literal["geometry"]
    geometry: dict


Zone = Annotated[PlaceZone | CircleZone | GeometryZone, Field(discriminator="type")]


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hazard: Hazard = "landslide"
    year: int
    levers: Levers = Levers()
    zone: Zone | None = None


# Geometría de la zona en SQL según su tipo. ST_MakeValid tolera polígonos dibujados a mano
# que se cruzan consigo mismos.
_ZONE_SQL = {
    "place": "SELECT geom, name FROM places WHERE id = :id",
    "circle": "SELECT ST_Buffer(ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :r)::geometry AS geom, '' AS name",
    "geometry": "SELECT ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(:g), 4326)) AS geom, 'Zona dibujada' AS name",
}


def _zone_params(z) -> dict:
    if z.type == "place":
        return {"id": z.id}
    if z.type == "circle":
        return {"lon": z.center[0], "lat": z.center[1], "r": z.radius_m}
    if z.geometry.get("type") not in ("Polygon", "MultiPolygon") or len(json.dumps(z.geometry)) > 200_000:
        raise HTTPException(422, "La zona debe ser un polígono de tamaño razonable")
    return {"g": json.dumps(z.geometry)}


def resolve_zone(store: Store, zone) -> tuple[np.ndarray, str, dict | None]:
    """(máscara de celdas, nombre, contorno GeoJSON). Sin zona, toda la región."""
    if zone is None:
        return store.active, store.grid["name"], None
    sql = (f"WITH z AS ({_ZONE_SQL[zone.type]}) SELECT z.name, ST_AsBinary(z.geom) AS geom, "
           # Una provincia no necesita el mismo detalle de contorno que un barrio.
           "ST_AsGeoJSON(ST_SimplifyPreserveTopology(z.geom, greatest(0.0001, sqrt(ST_Area(ST_Envelope(z.geom))) / 3000)), 5) AS outline FROM z")
    with engine.connect() as cx:
        try:
            row = cx.execute(text(sql), _zone_params(zone)).first()
        except HTTPException:
            raise
        except Exception as e:  # geometría imposible de interpretar
            raise HTTPException(422, "No pude interpretar la geometría de la zona") from e
    if row is None:
        raise HTTPException(404, "Ese lugar no existe")
    ids = store.within(shapely.from_wkb(bytes(row.geom)))
    if not len(ids):
        raise HTTPException(422, "La zona está fuera del área de estudio")
    mask = np.zeros(store.n, bool)
    mask[ids] = True
    name = f"Radio de {num(zone.radius_m / 1000, 0 if zone.radius_m % 1000 == 0 else 1)} km" if zone.type == "circle" else row.name
    return mask, name, json.loads(row.outline)


class Run:
    """Escenario resuelto, con identificador reproducible."""

    def __init__(self, store: Store, sc: Scenario) -> None:
        if sc.year not in store.years:
            raise HTTPException(422, f"Año fuera de rango: hay datos de {store.years[0]} a {store.years[-1]}")
        self.store, self.scenario = store, sc
        self.mask, self.zone_name, self.outline = resolve_zone(store, sc.zone)
        self.result = Result(sc.hazard, sc.levers, store.cells(sc.year), self.mask, store.cell_km2)
        self.params = sc.model_dump(mode="json")
        key = json.dumps({"d": store.version, "m": MODEL_VERSION, "p": self.params}, sort_keys=True)
        self.id = hashlib.sha256(key.encode()).hexdigest()[:16]

    @property
    def result_hash(self) -> str:
        r = self.result
        return hashlib.sha256(np.round(np.concatenate([r.index, r.priority]) * 10).astype("i4").tobytes()).hexdigest()

    # ------------------------------------------------------------------------ resumen
    def top(self, k: int = 8) -> list[dict]:
        """Puntos críticos: las celdas con mayor prioridad, sin repetir el mismo barrio."""
        r, s = self.result, self.store
        inside = np.flatnonzero(self.mask)
        order = inside[np.argsort(-r.priority[inside], kind="stable")]
        out, seen = [], set()
        for i in order[:400]:
            if r.priority[i] <= 0 or len(out) == k:
                break
            if s.place[i] in seen:
                continue
            seen.add(s.place[i])
            out.append(self.cell_brief(int(i)))
        return out

    @cached_property
    def sd(self) -> np.ndarray:
        """Desviación del índice en todo el mapa: la del escenario dentro de la zona y la de base fuera."""
        own, m = self.result.uncertainty.sd, self.mask
        if m.all():
            return own
        return np.where(m, own, self.store.base_uncertainty(self.scenario.hazard, self.scenario.year).sd)

    def zones(self, kinds: tuple[str, ...]) -> list[dict]:
        """Índice medio por división territorial, solo con las que caen casi enteras en la zona elegida."""
        r, m, out = self.result, self.mask, []
        for z in self.store.zones.values():
            if z.kind not in kinds or m[z.cells].mean() < 0.7:
                continue
            idx, high = r.index[z.cells], r.index[z.cells] >= 60
            out.append({"id": z.id, "name": z.name, "kind": z.kind, "index": float(idx.mean()), "delta": float(r.delta[z.cells].mean()),
                        "high_km2": float(high.sum() * self.store.cell_km2), "people": float(r.state.population[z.cells][high].sum())})
        return sorted(out, key=lambda x: -x["index"])

    def breakdown(self) -> tuple[str, list[dict]]:
        """(nombre de la división, filas) más amplia que parte la zona en al menos tres piezas."""
        for label, kinds in (("provincias", ("provincia",)), ("municipios", ("municipio",)), ("distritos", ("macrodistrito", "distrito")), ("zonas", ("zona",))):
            rows = self.zones(kinds)
            if len(rows) >= 3:
                return label, rows
        return "", []

    def cell_brief(self, i: int) -> dict:
        r, s = self.result, self.store
        labels = FACTOR_LABEL[self.scenario.hazard]
        f = sorted(((k, float(v[i])) for k, v in r.contributions.items()), key=lambda x: -x[1])
        return {
            "cell": i, "place": s.place[i], "municipality": s.municipality[i], "center": s.centroid[i].tolist(),
            "index": float(r.index[i]), "delta": float(r.delta[i]), "priority": float(r.priority[i]),
            "level": int(level_of(r.index[i : i + 1])[0]), "population": float(r.state.population[i]),
            "hospital_min": float(r.state.hospital_min[i]),
            "factors": [{"key": k, "label": labels[k], "points": v} for k, v in f],
        }

    def confidence(self) -> dict:
        """Nivel de confianza con sus motivos, para no presentar el índice como una certeza."""
        s, sc, r, m = self.store, self.scenario, self.result, self.mask
        reasons, penalty = [], 0
        sd = float(r.uncertainty.sd[m].mean())
        reasons.append(f"Al variar pesos y datos dentro de su margen de error, el índice cambia ±{num(sd)} puntos en promedio.")
        penalty += (sd > 4) + (sd > 7)
        rain = r.state.ppt[m].mean()
        past = s.yearly["ppt_year"][:, m].mean(1)
        if sc.hazard != "heat" and not past.min() * 0.98 <= rain <= past.max() * 1.02:
            penalty += 1
            reasons.append(f"La lluvia simulada ({num(rain, 0)} mm al año) sale de lo registrado entre {s.years[0]} y "
                           f"{s.years[-1]} ({num(past.min(), 0)} a {num(past.max(), 0)} mm): es una extrapolación.")
        if sc.hazard != "landslide" and abs(sc.levers.temp_delta) > 3:
            penalty += 1
            reasons.append("Un cambio de más de 3 °C supera el rango donde se probó el modelo.")
        if sc.hazard == "landslide":
            known = float(np.mean(s.geology_unit[m] != None))  # noqa: E711 - comparación elemento a elemento
            if known < 0.8:
                # La validación muestra que el acierto depende de conocer el tipo de suelo.
                penalty += 1 if known > 0.4 else 2
                reasons.append(f"Solo el {known * 100:.0f} % de la zona tiene mapa geológico; en el resto se supone un suelo "
                               "de resistencia media y el índice es menos fiable.")
            if s.near_city[m].mean() < 0.5:
                penalty += 1
                reasons.append("La zona queda en su mayoría lejos de La Paz y El Alto, donde hay muy pocos deslizamientos cartografiados para "
                               "comprobar el índice. Sirve para comparar laderas cercanas, no para compararlas con las de la ciudad.")
        if sc.hazard == "drought" and s.near_city[m].mean() < 0.5:
            penalty += 1
            reasons.append("El índice de sequía solo se comparó con datos del entorno de La Paz y El Alto; en esta zona no se ha comprobado.")
        if sc.hazard == "heat":
            # Lo dice la validación: tratar este índice como los otros daría una seguridad que no tiene.
            penalty += 1
            reasons.append("Al compararlo con la temperatura nocturna medida por satélite, la altitud sola acierta más que este índice: "
                           "sirve como orientación sobre dónde hay construcción sin sombra, no como medida del calor.")
        if int(m.sum()) < 8:
            penalty += 1
            reasons.append(f"La zona abarca solo {int(m.sum())} celda(s) de 500 m: el detalle es limitado.")
        if sc.year > 2023:
            reasons.append("La superficie urbana de 2024 en adelante se mantiene igual a la de 2023.")
        return {"level": ("Alta", "Media", "Baja")[min(penalty, 2)], "reasons": reasons}

    def summary(self) -> dict:
        r, m, s, sc = self.result, self.mask, self.store, self.scenario
        pop = r.state.population[m].sum()
        hist = s.history(sc.hazard)[:, m].mean(1)
        high = lambda idx: idx[m] >= 60  # noqa: E731
        mean = lambda a: float(a[m].mean())  # noqa: E731
        u = r.uncertainty
        return {
            "zone": {"name": self.zone_name, "cells": int(m.sum()), "km2": float(m.sum() * s.cell_km2), "outline": self.outline},
            "index": {"base": mean(r.base), "scenario": mean(r.index), "range": u.mean_range,
                      "max": float(r.index[m].max()), "sd": mean(u.sd)},
            "high_km2": {"base": float(high(r.base).sum() * s.cell_km2), "scenario": float(high(r.index).sum() * s.cell_km2),
                         "range": u.high_km2_range},
            "population": {"total": float(pop), "high_base": float(r.base_state.population[m][high(r.base)].sum()),
                           "high": float(r.state.population[m][high(r.index)].sum())},
            "levels": {"labels": LEVELS, "base": r.by_level(r.base, r.base_state.population),
                       "scenario": r.by_level(r.index, r.state.population)},
            "factors": sorted(({"key": k, "label": FACTOR_LABEL[sc.hazard][k], "points": mean(v)}
                               for k, v in r.contributions.items()), key=lambda x: -x["points"]),
            "effects": sorted(({"key": k, "label": LEVER_LABEL[k], "points": mean(v)} for k, v in r.effects.items()),
                              key=lambda x: -abs(x["points"])),
            "variables": {
                "ppt_year": mean(r.state.ppt), "rain_event_mm": mean(r.state.rain_mm), "tmax": mean(r.state.tmax),
                "veg_pct": mean(r.state.veg) * 100, "built_pct": mean(r.state.built) * 100,
                "slope": mean(r.cells.slope), "hospital_min": mean(r.state.hospital_min),
            },
            "history": {"years": s.years, "values": [round(float(v), 2) for v in hist], "trend": trend(s.years, hist)},
            "top": self.top(),
            "confidence": self.confidence(),
        }

    def provenance(self) -> dict:
        return {"run_id": self.id, "dataset_version": self.store.version, "model_version": MODEL_VERSION,
                "params": self.params, "result_hash": self.result_hash}

    def record(self, summary: dict) -> None:
        light = {k: summary[k] for k in ("index", "high_km2", "population", "confidence")}
        light["zone"] = {k: v for k, v in summary["zone"].items() if k != "outline"}
        with engine.begin() as cx:
            cx.execute(text(
                "INSERT INTO runs (id, dataset_version, model_version, params, result_hash, summary) "
                "VALUES (:id, :d, :m, :p, :h, :s) ON CONFLICT (id) DO UPDATE SET last_run_at = now(), times = runs.times + 1"),
                {"id": self.id, "d": self.store.version, "m": MODEL_VERSION, "p": json.dumps(self.params),
                 "h": self.result_hash, "s": json.dumps(light)})


# Un resumen ocupa poco; una ejecución guarda vectores de todo el departamento (más de 100 MB).
_summaries: OrderedDict[str, dict] = OrderedDict()
_runs: OrderedDict[str, Run] = OrderedDict()
_lock = Lock()


def execute(store: Store, sc: Scenario, *, record: bool = True) -> tuple[Run, dict]:
    """Calcula (o recupera) un escenario y lo deja registrado."""
    run = Run(store, sc)
    with _lock:
        run = _runs.pop(run.id, run)  # si no está, sus vectores se recalculan solo cuando alguien los pide
        _runs[run.id] = run
        summary = _summaries.get(run.id)
    if summary is None:
        summary = run.summary()
        if record:
            run.record(summary)
    with _lock:
        _summaries[run.id] = summary
        _summaries.move_to_end(run.id)
        for store_, size in ((_runs, 4), (_summaries, 200)):
            while len(store_) > size:
                store_.popitem(last=False)
    return run, summary


def hazard_name(h: Hazard) -> str:
    return HAZARD_LABEL[h].lower()
