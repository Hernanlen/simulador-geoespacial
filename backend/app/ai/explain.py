"""Explica un resultado. El texto base sale del cálculo; la IA local solo lo redacta distinto."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator

import httpx

from ..config import settings
from ..engine.model import HAZARD_LABEL, LEVELS, LEVER_LABEL, RELEVANT
from ..fmt import num, people
from ..scenario import Run


def change(key: str, v: float) -> str:
    """El cambio dicho con palabras. Con «precipitación +60 %» la IA local entendía «precipitación del 60 %»."""
    more = "más" if v > 0 else "menos"
    if key == "duration_days":
        return f"un evento de {v:.0f} {'día' if v == 1 else 'días'}"
    if key == "temp_delta":
        return f"{num(abs(v), 0 if float(v).is_integer() else 1)} °C {more} de temperatura"
    noun = {"precip_pct": "lluvia", "veg_pct": "vegetación", "urban_pct": "superficie urbana", "road_speed_pct": "velocidad vial"}[key]
    return f"{num(abs(v), 0)} % {more} de {noun}"


def where(run: Run) -> str:
    """La zona dentro de una frase: «en un radio de 4 km», «en Obrajes», «en la región de La Paz»."""
    if run.scenario.zone is None:
        return "el " + run.zone_name[0].lower() + run.zone_name[1:]  # «Departamento de La Paz»
    if run.zone_name.startswith("Provincia "):
        return "la p" + run.zone_name[1:]
    kind = run.scenario.zone.type
    return {"circle": "un " + run.zone_name.lower(), "geometry": "la " + run.zone_name.lower()}.get(kind, run.zone_name)


def cache_key(run: Run, facts: list[str]) -> str:
    """Depende de los hechos: si cambia el texto base, la redacción guardada deja de valer."""
    return f"explain:{settings.ollama_model}:{run.id}:{hashlib.sha256('|'.join(facts).encode()).hexdigest()[:12]}"


def narrative(run: Run, s: dict) -> list[str]:
    """Párrafos deterministas: cada cifra viene del resumen del cálculo."""
    sc, idx = run.scenario, s["index"]
    name = HAZARD_LABEL[sc.hazard].lower()
    level = LEVELS[min(int(idx["scenario"] // 20), 4)].lower()
    active = [k for k in sc.levers.active() if k in RELEVANT[sc.hazard] and k != "road_speed_pct"]
    delta = idx["scenario"] - idx["base"]
    out = []
    if not active:
        out.append(f"En {where(run)}, el índice medio de {name} con las condiciones de {sc.year} es "
                   f"{num(idx['scenario'])} de 100 (nivel {level}).")
    else:
        changes = ", ".join(change(k, getattr(sc.levers, k)) for k in active)
        verb = "no cambia de forma apreciable" if abs(delta) < 0.1 else ("sube" if delta > 0 else "baja") + f" {num(abs(delta))} puntos"
        out.append(f"Con {changes}, el índice medio de {name} en {where(run)} {verb}: pasa de "
                   f"{num(idx['base'])} a {num(idx['scenario'])} de 100 (nivel {level}).")
        causes = [e for e in s["effects"] if abs(e["points"]) >= 0.05]
        if causes:
            parts = [f"{e['label'].lower()} ({'+' if e['points'] > 0 else '−'}{num(abs(e['points']))})" for e in causes]
            out.append("Causas del cambio, en puntos: " + ", ".join(parts) + ".")
        elif abs(delta) < 0.1:
            out.append(f"Las variables que moviste casi no influyen en el riesgo de {name}.")
    f = s["factors"]
    out.append(f"Lo que más pesa es {f[0]['label'].lower()} ({num(f[0]['points'])} puntos) y "
               f"{f[1]['label'].lower()} ({num(f[1]['points'])} puntos).")
    hk, pop = s["high_km2"], s["population"]
    if hk["scenario"] > 0:
        out.append(f"Hay {num(hk['scenario'], 0 if hk['scenario'] >= 10 else 1)} km² en nivel alto o muy alto, donde viven unas {people(pop['high'])} personas"
                   + (f" ({'+' if pop['high'] >= pop['high_base'] else '−'}{people(abs(pop['high'] - pop['high_base']))} frente a la situación base)."
                      if active and abs(pop["high"] - pop["high_base"]) >= 100 else "."))
    else:
        out.append("Ninguna celda llega al nivel alto.")
    if s["top"]:
        t = s["top"][0]
        out.append(f"El punto más prioritario es {t['place']} ({t['municipality']}): índice {num(t['index'])} y unas "
                   f"{people(t['population'])} personas en la celda; pesa sobre todo {t['factors'][0]['label'].lower()}.")
    if sc.levers.road_speed_pct:
        out.append(f"El cambio de {LEVER_LABEL['road_speed_pct'].lower()} no altera la amenaza: modifica la prioridad, "
                   f"porque el hospital más cercano queda a {num(s['variables']['hospital_min'], 0)} minutos en promedio.")
    return out


# ------------------------------------------------------------------------------- modelo local
SYSTEM = ("Eres analista de riesgos. Resume los HECHOS en 3 frases claras para una autoridad municipal, en español. "
          "Usa solo las cifras dadas, sin calcular otras, y no agregues causas ni recomendaciones que no estén en los hechos.")


def stream_chat(system: str, user: str, *, num_ctx: int = 1024) -> Iterator[str]:
    """Texto del modelo por partes."""
    body = {
        "model": settings.ollama_model, "stream": True, "think": False, "keep_alive": "5m",
        "options": {"temperature": 0.2, "num_predict": 220, "num_ctx": num_ctx, "seed": 7},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    with httpx.stream("POST", f"{settings.ollama_url}/api/chat", json=body,
                      timeout=httpx.Timeout(settings.ollama_timeout, connect=3)) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line and (piece := json.loads(line).get("message", {}).get("content")):
                yield piece


def stream_llm(facts: list[str]) -> Iterator[str]:
    """Redacción de un resultado. El prompt es corto a propósito: en CPU cada token cuesta."""
    return stream_chat(SYSTEM, "HECHOS:\n- " + "\n- ".join(facts))


def ask_json(system: str, user: str, schema: dict) -> dict:
    body = {
        "model": settings.ollama_model, "stream": False, "think": False, "keep_alive": "5m", "format": schema,
        "options": {"temperature": 0, "num_predict": 120, "num_ctx": 1024, "seed": 7},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    r = httpx.post(f"{settings.ollama_url}/api/chat", json=body, timeout=httpx.Timeout(settings.ollama_timeout, connect=3))
    r.raise_for_status()
    return json.loads(r.json()["message"]["content"])


def _numbers(t: str) -> list[float]:
    t = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", t)  # separador de miles
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", t)]


def unsupported_numbers(answer: str, facts: list[str]) -> list[str]:
    """Cifras de la respuesta que no aparecen en los hechos (se acepta el redondeo a entero)."""
    known = _numbers(" ".join(facts))
    bad = []
    for v in _numbers(answer):
        if not any(abs(v - k) < 0.051 or v == round(k) for k in known):
            bad.append(f"{v:g}".replace(".", ","))
    return bad
