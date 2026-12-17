"""Lo que guarda cada persona: escenarios, enlaces, zonas de interés y alertas."""

from __future__ import annotations

import json
import secrets

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

from ..alerts import VARIABLES, check
from ..auth import CurrentUser
from ..db import engine
from ..scenario import Scenario, Zone, execute, resolve_zone
from .data import StoreDep

router = APIRouter(prefix="/api", tags=["espacio de trabajo"])


def _one(sql: str, **p):
    with engine.begin() as cx:
        row = cx.execute(text(sql), p).first()
    if not row:
        raise HTTPException(404, "No se encontró")
    return row


class SaveScenario(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scenario: Scenario


@router.get("/scenarios")
def list_scenarios(user: CurrentUser) -> list[dict]:
    with engine.connect() as cx:
        rows = cx.execute(text("SELECT s.id, s.name, s.params, s.share_id, s.run_id, s.created_at, r.dataset_version, "
                               "(r.summary->'index'->>'scenario')::float AS index FROM scenarios s JOIN runs r ON r.id = s.run_id "
                               "WHERE s.user_id = :u ORDER BY s.created_at DESC"), {"u": user.id}).all()
    return [dict(r._mapping) for r in rows]


@router.post("/scenarios", status_code=201)
def save_scenario(body: SaveScenario, user: CurrentUser, store: StoreDep) -> dict:
    run, _ = execute(store, body.scenario)
    row = _one("INSERT INTO scenarios (user_id, name, run_id, params) VALUES (:u, :n, :r, :p) RETURNING id, name, share_id",
               u=user.id, n=body.name.strip(), r=run.id, p=json.dumps(run.params))
    return dict(row._mapping)


@router.delete("/scenarios/{sid}", status_code=204)
def delete_scenario(sid: int, user: CurrentUser) -> None:
    _one("DELETE FROM scenarios WHERE id = :i AND user_id = :u RETURNING id", i=sid, u=user.id)


@router.post("/scenarios/{sid}/share")
def share_scenario(sid: int, user: CurrentUser) -> dict:
    row = _one("UPDATE scenarios SET share_id = coalesce(share_id, :s) WHERE id = :i AND user_id = :u RETURNING share_id",
               s=secrets.token_urlsafe(9), i=sid, u=user.id)
    return {"share_id": row.share_id}


@router.delete("/scenarios/{sid}/share", status_code=204)
def unshare_scenario(sid: int, user: CurrentUser) -> None:
    _one("UPDATE scenarios SET share_id = NULL WHERE id = :i AND user_id = :u RETURNING id", i=sid, u=user.id)


@router.get("/shared/{share_id}")
def shared(share_id: str) -> dict:
    """Público para quien tenga el enlace. No expone quién lo creó."""
    row = _one("SELECT s.name, s.params, s.run_id, s.created_at, r.dataset_version, r.model_version "
               "FROM scenarios s JOIN runs r ON r.id = s.run_id WHERE s.share_id = :s", s=share_id)
    return dict(row._mapping)


class NewArea(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    zone: Zone


@router.get("/areas")
def list_areas(user: CurrentUser) -> list[dict]:
    with engine.connect() as cx:
        areas = cx.execute(text("SELECT id, name, ST_AsGeoJSON(geom, 5)::json AS geometry FROM areas WHERE user_id = :u ORDER BY name"), {"u": user.id}).all()
        alerts = cx.execute(text("SELECT al.* FROM alerts al JOIN areas ar ON ar.id = al.area_id WHERE ar.user_id = :u ORDER BY al.id"), {"u": user.id}).all()
    return [{**a._mapping, "alerts": [dict(x._mapping) for x in alerts if x.area_id == a.id]} for a in areas]


@router.post("/areas", status_code=201)
def add_area(body: NewArea, user: CurrentUser, store: StoreDep) -> dict:
    _, _, outline = resolve_zone(store, body.zone)
    row = _one("INSERT INTO areas (user_id, name, geom) VALUES (:u, :n, ST_SetSRID(ST_GeomFromGeoJSON(:g), 4326)) RETURNING id, name",
               u=user.id, n=body.name.strip(), g=json.dumps(outline))
    return dict(row._mapping)


@router.delete("/areas/{aid}", status_code=204)
def delete_area(aid: int, user: CurrentUser) -> None:
    _one("DELETE FROM areas WHERE id = :i AND user_id = :u RETURNING id", i=aid, u=user.id)


class NewAlert(BaseModel):
    variable: str
    threshold: float

    @field_validator("variable")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in VARIABLES:
            raise ValueError("Variable desconocida")
        return v


@router.post("/areas/{aid}/alerts", status_code=201)
def add_alert(aid: int, body: NewAlert, user: CurrentUser) -> dict:
    v = VARIABLES[body.variable]
    if not v["min"] <= body.threshold <= v["max"]:
        raise HTTPException(422, f"El umbral debe estar entre {v['min']} y {v['max']} {v['unit']}")
    row = _one("INSERT INTO alerts (area_id, variable, threshold) SELECT id, :v, :t FROM areas WHERE id = :a AND user_id = :u RETURNING id",
               v=body.variable, t=body.threshold, a=aid, u=user.id)
    return {"id": row.id}


@router.delete("/alerts/{aid}", status_code=204)
def delete_alert(aid: int, user: CurrentUser) -> None:
    _one("DELETE FROM alerts USING areas WHERE alerts.area_id = areas.id AND alerts.id = :i AND areas.user_id = :u RETURNING alerts.id",
         i=aid, u=user.id)


@router.post("/alerts/check")
def check_now(user: CurrentUser) -> dict:
    return {"new": check(user.id)}


@router.get("/notifications")
def notifications(user: CurrentUser) -> list[dict]:
    with engine.connect() as cx:
        rows = cx.execute(text("SELECT n.id, n.message, n.created_at, n.read_at FROM notifications n JOIN alerts al ON al.id = n.alert_id "
                               "JOIN areas ar ON ar.id = al.area_id WHERE ar.user_id = :u ORDER BY n.created_at DESC LIMIT 30"), {"u": user.id}).all()
    return [dict(r._mapping) for r in rows]


@router.post("/notifications/read", status_code=204)
def read_notifications(user: CurrentUser) -> None:
    with engine.begin() as cx:
        cx.execute(text("UPDATE notifications n SET read_at = now() FROM alerts al, areas ar WHERE al.id = n.alert_id "
                        "AND ar.id = al.area_id AND ar.user_id = :u AND n.read_at IS NULL"), {"u": user.id})
