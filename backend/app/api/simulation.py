"""Simulación, detalle por celda, IA, exportación y trazabilidad."""

from __future__ import annotations

import csv
import io
import json
import logging
from collections.abc import Iterator
from functools import lru_cache

import httpx
import numpy as np
from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from .. import cache
from ..ai import chat, explain, interpret
from ..config import settings
from ..db import engine
from ..engine.model import LEVELS, LEVER_LABEL, MODEL_VERSION, level_of
from ..engine.simulate import trend
from ..scenario import Run, Scenario, Zone, execute
from ..pack import pack
from ..situations import SITUATIONS, overview
from ..store import get_store
from .data import StoreDep

router = APIRouter(prefix="/api", tags=["simulación"])
log = logging.getLogger(__name__)


@router.post("/simulate")
def simulate(sc: Scenario, store: StoreDep) -> dict:
    run, summary = execute(store, sc)
    r = run.result
    return {
        "summary": summary, "narrative": explain.narrative(run, summary), "provenance": run.provenance(),
        "values": {k: pack(v, 1) for k, v in
                   {"index": r.index, "delta": r.delta, "priority": r.priority, "sd": run.sd}.items()},
    }


@router.post("/cells/{cell}")
def cell(cell: int, sc: Scenario, store: StoreDep) -> dict:
    """Todo lo que explica el puntaje de una celda."""
    if not 0 <= cell < store.n:
        raise HTTPException(404, "Esa celda no existe")
    run, _ = execute(store, sc)
    r, st = run.result, run.result.state
    hist = store.history(sc.hazard)[:, cell]
    return {
        **run.cell_brief(cell), "base": float(r.base[cell]), "sd": float(run.sd[cell]), "in_zone": bool(run.mask[cell]),
        "effects": sorted(({"key": k, "label": LEVER_LABEL[k], "points": float(v[cell])} for k, v in r.effects.items()),
                          key=lambda x: -abs(x["points"])),
        "conditions": {
            "elevation": float(store.static["elevation"][cell]), "slope": float(store.static["slope"][cell]), "landcover": store.landcover[cell],
            "geology": store.geology_unit[cell], "rain_event_mm": float(st.rain_mm[cell]), "ppt_year": float(st.ppt[cell]),
            "tmax": float(st.tmax[cell]), "veg_pct": float(st.veg[cell] * 100), "built_pct": float(st.built[cell] * 100),
        },
        "history": {"years": store.years, "values": [round(float(v), 1) for v in hist], "trend": trend(store.years, hist)},
    }


# ------------------------------------------------------------------------------------- IA
class Ask(BaseModel):
    text: str = Field(min_length=2, max_length=400)


@lru_cache(maxsize=2)
def _places(_version: str) -> list[interpret.Place]:
    with engine.connect() as cx:
        return [interpret.Place(*r) for r in cx.execute(text("SELECT id, name, kind FROM places"))]


@router.post("/ai/interpret")
def ai_interpret(body: Ask, store: StoreDep) -> interpret.Interpretation:
    out = interpret.by_rules(body.text, _places(store.version), store.years)
    return out if out.intent != "unknown" else chat.ask_model(body.text, out)


class Message(Ask):
    scenario: Scenario


def _sse(events: Iterator[dict]) -> StreamingResponse:
    body = (f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events)
    return StreamingResponse(body, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/ai/chat")
def ai_chat(body: Message, store: StoreDep) -> StreamingResponse:
    """Conversación con la ovejita. Primero el cálculo y la guía; el modelo local solo si hace falta."""
    return _sse(chat.reply(body.text, body.scenario, store, _places(store.version)))


@router.post("/ai/explain")
def ai_explain(sc: Scenario, store: StoreDep) -> StreamingResponse:
    """Redacción de la IA local por partes (SSE), con revisión de cifras al final."""
    run, summary = execute(store, sc)
    facts = explain.narrative(run, summary)
    key = explain.cache_key(run, facts)

    def event(kind: str, **data) -> dict:
        return {"type": kind, **data}

    def body() -> Iterator[dict]:
        answer = cache.get(key)
        if answer:
            yield event("text", text=answer)
        else:
            answer = ""
            try:
                for piece in explain.stream_llm(facts):
                    answer += piece
                    yield event("text", text=piece)
            except httpx.HTTPError as e:
                log.warning("IA local no disponible: %s", e)
                yield event("error", message="La IA local no respondió. Comprueba que Ollama esté en marcha.")
                return
            cache.put(key, answer, 30 * 86400)
        yield event("done", model=settings.ollama_model, unsupported=explain.unsupported_numbers(answer, facts))

    return _sse(body())


# ---------------------------------------------------------------------------- exportación
def _rows(run: Run) -> Iterator[dict]:
    r, s = run.result, run.store
    levels = level_of(r.index)
    for i in np.flatnonzero(run.mask):
        yield {
            "celda": int(s.pos[i]), "lugar": s.place[i], "municipio": s.municipality[i],
            "lon": round(float(s.centroid[i, 0]), 5), "lat": round(float(s.centroid[i, 1]), 5),
            "indice": round(float(r.index[i]), 2), "indice_base": round(float(r.base[i]), 2), "cambio": round(float(r.delta[i]), 2),
            "desviacion": round(float(r.uncertainty.sd[i]), 2), "nivel": LEVELS[levels[i]], "prioridad": round(float(r.priority[i]), 2),
            "poblacion": round(float(r.state.population[i]), 1), "min_hospital": round(float(r.state.hospital_min[i]), 1),
            **{f"aporte_{k}": round(float(v[i]), 2) for k, v in r.contributions.items()},
        }


def _file(body: bytes | str, media: str, run: Run, ext: str) -> Response:
    name = f"{run.scenario.hazard}_{run.scenario.year}_{run.id}.{ext}"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/export/csv")
def export_csv(sc: Scenario, store: StoreDep) -> Response:
    run, _ = execute(store, sc)
    rows, buf = list(_rows(run)), io.StringIO()
    buf.write(f"# ejecucion={run.id}; datos={store.version}; modelo={MODEL_VERSION}; parametros={json.dumps(run.params, ensure_ascii=False)}\n")
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return _file("﻿" + buf.getvalue(), "text/csv; charset=utf-8", run, "csv")


@router.post("/export/geojson")
def export_geojson(sc: Scenario, store: StoreDep) -> Response:
    run, _ = execute(store, sc)
    shapes = np.round(store.corners(np.flatnonzero(run.mask)), 6).tolist()
    features = [{"type": "Feature", "id": row["celda"], "geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": row}
                for ring, row in zip(shapes, _rows(run))]
    body = {"type": "FeatureCollection", "metadata": {**run.provenance(), "sources": store.sources}, "features": features}
    return _file(json.dumps(body, ensure_ascii=False), "application/geo+json", run, "geojson")


@router.post("/export/pdf")
def export_pdf(sc: Scenario, store: StoreDep, situacion: str | None = None) -> Response:
    """Informe de un escenario. `situacion` le pone el título y el texto de una situación predefinida."""
    from ..reports.pdf import build

    if situacion is not None and situacion not in SITUATIONS:
        raise HTTPException(404, "Esa situación no existe")
    run, summary = execute(store, sc)
    ai_text = cache.get(explain.cache_key(run, explain.narrative(run, summary)))
    return _file(build(run, summary, ai_text, situacion), "application/pdf", run, "pdf")


class Place(BaseModel):
    """Zona y año sobre los que se calculan las situaciones."""

    year: int
    zone: Zone | None = None


@router.post("/situations")
def situations(body: Place, store: StoreDep) -> dict:
    return overview(store, body.year, body.zone)


@router.post("/export/pdf-completo")
def export_full_pdf(body: Place, store: StoreDep) -> Response:
    """Un solo informe con los tres riesgos y las seis situaciones de una zona."""
    from ..reports.pdf import build_full

    name, pdf = build_full(store, body.year, body.zone)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------------------------------------------------------------------------- trazabilidad
@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict:
    with engine.connect() as cx:
        row = cx.execute(text("SELECT * FROM runs WHERE id = :i"), {"i": run_id}).first()
    if not row:
        raise HTTPException(404, "Esa ejecución no está registrada")
    return dict(row._mapping)


@router.post("/runs/{run_id}/verify")
def verify_run(run_id: str) -> dict:
    """Repite una ejecución registrada y compara el resultado bit a bit."""
    row, store = get_run(run_id), get_store()
    if row["dataset_version"] != store.version or row["model_version"] != MODEL_VERSION:
        return {"reproducible": None, "reason": "Se ejecutó con otra versión de los datos o del modelo."}
    again = Run(store, Scenario(**row["params"])).result_hash
    return {"reproducible": again == row["result_hash"], "reason": None}


