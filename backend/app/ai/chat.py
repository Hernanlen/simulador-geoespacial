"""Conversación con Lana. Responde, por este orden: cálculo, guía escrita y, solo si no queda otra, IA local.

Cada respuesta dice de dónde viene (`source`): «calculo», «guia» o «ia». Las acciones (cargar un
escenario, preparar un informe, iniciar el recorrido) viajan aparte para que la interfaz las aplique.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator

import httpx
import numpy as np

from .. import cache
from ..config import settings
from ..engine.model import HAZARD_LABEL, LEVELS, Hazard, Levers
from ..engine.simulate import trend
from ..fmt import num, people
from ..scenario import PlaceZone, Scenario, execute
from ..situations import SITUATIONS
from ..store import Store, ZoneInfo
from . import explain, guide, interpret
from .interpret import Interpretation, Place, fold

log = logging.getLogger(__name__)

RANK = (r"\b(ranking|que|cual\w*|donde|en que)\b.*\b(mas|mayor|menos|menor|peor(es)?|mejor(es)?)\b"
        r"|\b(zonas?|barrios?|distritos?|municipios?|provincias?|lugares?) (mas|menos|con (mas|mayor|menos|menor))\b|\branking\b")
COMPARE = r"\b(compar\w*|versus|vs|diferencia entre)\b"
REPORT = r"\b(pdf|informe|reporte|documento)\b"
FULL = r"\b(complet\w*|tres riesgos|todos los riesgos|todo)\b"
RESET = r"\b(reinici\w*|quita\w* (los |todos los )?cambios|sin cambios|vuelve (al inicio|a empezar|a la base)|empezar de nuevo|limpia\w*|resete\w*)\b"
TREND = r"\b(tendencia|evolucion\w*|histori(a|co|cos)|con los anos|en los ultimos anos|ha (subido|bajado|cambiado|empeorado|mejorado|aumentado))\b"
WHOLE = r"\b(toda la region|todo el (mapa|departamento)|toda la paz|departamento de la paz|en general)\b"
CHANGE = r"\b(que pasa(ria)? si|y si|simula\w*|imagina\w*|prueba|supon\w*|escenario)\b"
SITUATION = (
    ("lluvia_intensa", r"\blluvias? (fuertes?|intensas?|torrencial\w*)\b|\bepoca de lluvias?\b"),
    ("ladera_ocupada", r"\bladeras? (urbanizad\w*|ocupad\w*|construid\w*)\b"),
    ("sequia_calida", r"\bsequia (con (mas )?calor|calid\w*)\b"),
    ("ano_seco", r"\bano (muy )?seco\b|\bsequia (fuerte|severa|extrema|grave)\b"),
    ("ola_de_calor", r"\bolas? de calor\b|\btemporada (mas )?calid\w*\b"),
    ("ciudad_densa", r"\bciudad (mas )?densa\b|\bmenos (areas? )?verdes?\b"),
)
KINDS = (("zona", ("zona",), r"\b(zonas?|barrios?)\b"), ("distrito", ("macrodistrito", "distrito"), r"\b(macro)?distritos?\b"),
         ("provincia", ("provincia",), r"\bprovincias?\b"),
         ("municipio", ("municipio",), r"\b(municipios?|pueblos?|localidad\w*|donde|lugar\w*)\b"))
PLURAL = {"zona": "barrios", "distrito": "distritos", "municipio": "municipios", "provincia": "provincias"}
WHAT = {"zona": "el barrio", "distrito": "el distrito", "municipio": "el municipio", "provincia": "la provincia"}

SYSTEM = ("Eres Lana, una ovejita que guía un observatorio de riesgos de La Paz, Bolivia. Responde en español, con calidez y en 3 frases como máximo. "
          "Usa solo la GUÍA y los DATOS. Si la respuesta no está ahí, di con franqueza que no lo sabes y sugiere qué sí puedes calcular. "
          "No inventes cifras, teléfonos ni nombres de instituciones. Nunca digas que un lugar es seguro ni que no hay emergencia: un índice bajo no lo demuestra.")

# La IA local a veces tranquiliza aunque se le pida que no. Si ocurre, se corrige a la vista.
REASSURES = (r"\bno (\w+ ){0,3}(emergencia|peligro|riesgo)\b|\b(sin|fuera de) (peligro|riesgo)\b|\b(es|son|esta|estas|estan|sea|estara) (\w+ )?(segur[oa]s?|a salvo)\b"
             r"|\bno (te|se) preocup\w*|\btranquil[oa]s?\b|\bno (tienes|tiene|hay) (por ?que|de que) preocupar\w*")


def say(text: str, source: str = "calculo") -> dict:
    return {"type": "text", "text": text, "source": source}


def act(name: str, **data) -> dict:
    return {"type": "action", "name": name, **data}


def done(*ask: str) -> dict:
    return {"type": "done", "ask": list(ask)}


def in_text(name: str) -> str:
    return f"la p{name[1:]}" if name.startswith("Provincia ") else name


def level(v: float) -> str:
    return LEVELS[min(int(v // 20), 4)].lower()


def _mentioned(t: str, zones: list[ZoneInfo]) -> list[ZoneInfo]:
    """Zonas nombradas en el texto, en orden, sin solaparse (gana el nombre más largo)."""
    order = {"municipio": 0, "macrodistrito": 1, "distrito": 2, "zona": 3, "provincia": 4}
    t = interpret.province(t)
    out, taken = [], np.zeros(len(t), bool)
    for z in sorted(zones, key=lambda z: (-len(z.name), order[z.kind])):
        name = fold(z.name)
        if len(name) > 3 and (m := re.search(rf"\b{re.escape(name)}\b", t)) and not taken[m.start():m.end()].any():
            taken[m.start():m.end()] = True
            out.append((m.start(), z))
    return [z for _, z in sorted(out, key=lambda x: x[0])]


def _view(sc: Scenario, *, hazard: Hazard | None = None, year: int | None = None, levers: dict | None = None,
          place: Place | ZoneInfo | None = None, whole: bool = False) -> Scenario:
    return Scenario(hazard=hazard or sc.hazard, year=year or sc.year,
                    levers=sc.levers if levers is None else Levers(**levers),
                    zone=PlaceZone(type="place", id=place.id) if place else None if whole else sc.zone)


def _load(store: Store, sc: Scenario, place: Place | ZoneInfo | None) -> dict:
    """Acción que pone el escenario en el mapa. Solo viajan las palancas que cambian."""
    out = act("load", hazard=sc.hazard, year=sc.year, levers={k: getattr(sc.levers, k) for k in sc.levers.active()},
              zone="keep" if sc.zone is not None and place is None else None)
    if place:
        z = store.zones.get(place.id)
        out["zone"] = {"type": "place", "id": place.id, "name": place.name}
        out["box"] = z.box if z else None
    return out


def _ranking(t: str, sc: Scenario, store: Store, hazard: Hazard, year: int) -> Iterator[dict]:
    word, kinds = next(((w, k) for w, k, pat in KINDS if re.search(pat, t)), ("municipio", ("municipio",)))
    least = bool(re.search(r"\b(menos|menor|mejor(es)?)\b", t))
    values = store.history(hazard)[store.years.index(year)]
    rows = sorted(((float(values[z.cells].mean()), z) for z in store.zones.values() if z.kind in kinds), key=lambda x: x[0], reverse=not least)
    if not rows:
        yield say("No tengo esa división en los datos cargados.")
        return
    name = HAZARD_LABEL[hazard].lower()
    v, first = rows[0]
    yield say(f"Con las condiciones de {year}, {first.name.removeprefix('Provincia ')} es {WHAT[word]} con "
              f"{'menor' if least else 'mayor'} índice medio de {name}: {num(v)} de 100 (nivel {level(v)}).")
    yield {"type": "ranking", "hazard": hazard, "title": f"{HAZARD_LABEL[hazard]} por {word}, {year}",
           "rows": [{"id": z.id, "name": z.name, "kind": z.kind, "index": round(x, 1), "box": z.box} for x, z in rows[:6]]}
    if hazard == "landslide":
        yield say("Ojo: casi solo el municipio de La Paz tiene mapa geológico, y al mezclar ciudad y cordillera este índice no acertó más que el azar frente a los deslizamientos cartografiados. Toma este orden como una pista, no como un veredicto.")
    yield _load(store, _view(sc, hazard=hazard, year=year, levers={}, whole=True), None)
    yield done(f"¿Cómo está {in_text(first.name)}?", f"¿Qué {PLURAL[word]} tienen menos {name}?" if not least else f"¿Qué {PLURAL[word]} tienen más {name}?", "Dame el PDF")


def _compare(found: list[ZoneInfo], store: Store, year: int) -> Iterator[dict]:
    i = store.years.index(year)
    found = found[:3]
    parts = []
    for h in HAZARD_LABEL:
        v = [(float(store.history(h)[i][z.cells].mean()), z.name) for z in found]
        parts.append(f"{HAZARD_LABEL[h]}: " + ", ".join(f"{n} {num(x)}" for x, n in v) + f". Más alto en {max(v)[1]}.")
    yield say(f"Índice medio en {year}, sobre 100. " + " ".join(parts))
    yield done(*[f"¿Por qué hay riesgo en {in_text(z.name)}?" for z in found[:2]])


def _trend(run_zone, store: Store, hazard: Hazard) -> dict:
    v = store.history(hazard)[:, run_zone.mask].mean(1)
    t = trend(store.years, v)
    name, where = HAZARD_LABEL[hazard].lower(), explain.where(run_zone)
    span = f"Entre {store.years[0]} y {store.years[-1]}"
    if not t["significant"]:
        return say(f"{span}, el índice de {name} en {where} varió entre {num(v.min())} y {num(v.max())}, sin una tendencia que se distinga de la variación normal de un año a otro.")
    return say(f"{span}, el índice de {name} en {where} {'sube' if t['per_decade'] > 0 else 'baja'} unos {num(abs(t['per_decade']))} puntos por década. "
               f"Pasó de {num(v[0])} a {num(v[-1])}, y la tendencia es estadísticamente significativa.")


def ask_model(text: str, out: Interpretation) -> Interpretation:
    """Pide a la IA local que convierta la frase en cambios; la respuesta se valida en `merge_llm`."""
    key = f"interpret:{settings.ollama_model}:{text.strip().lower()}"
    try:
        data = cache.get(key) or explain.ask_json(interpret.LLM_SYSTEM, text, interpret.LLM_SCHEMA)
        cache.put(key, data, 7 * 86400)
        return interpret.merge_llm(text, out, data)
    except (httpx.HTTPError, ValueError, KeyError) as e:
        log.warning("IA local no disponible: %s", e)
        out.warnings.append("No entendí la petición y la IA local no respondió. Prueba: «aumenta la lluvia 30 % en Obrajes durante 3 días».")
        return out


def _free_answer(text: str, sc: Scenario, store: Store) -> Iterator[dict]:
    """Respuesta redactada por la IA local con la guía y los datos a la vista."""
    run, s = execute(store, sc)
    facts = explain.narrative(run, s)
    notes = [t.text for t in guide.nearest(text)] or [guide.TOPICS[1].text]
    yield {"type": "status", "text": "Lo pienso con la IA local. En este equipo puede tardar un minuto."}
    answer = ""
    try:
        for piece in explain.stream_chat(SYSTEM, "GUÍA:\n- " + "\n- ".join(notes) + "\n\nDATOS DE LO QUE SE VE AHORA:\n- " + "\n- ".join(facts)
                                         + f"\n\nPREGUNTA: {text}", num_ctx=2048):
            answer += piece
            yield say(piece, "ia")
    except httpx.HTTPError as e:
        log.warning("IA local no disponible: %s", e)
        yield say("No supe responder eso y la IA local no está en marcha. Sí puedo simular, comparar zonas o explicarte un resultado.", "guia")
        yield done("¿Qué puedes hacer?")
        return
    if bad := explain.unsupported_numbers(answer, [*facts, *notes, text]):
        yield {"type": "warning", "text": f"Estas cifras no salen del cálculo: {', '.join(bad)}. No las uses."}
    if re.search(REASSURES, fold(answer)):
        yield {"type": "warning", "text": "Un índice bajo no significa que un lugar sea seguro. Si hay grietas, agua que brota o tierra que se mueve, aléjate y avisa a tu municipio."}
    yield done("¿Qué puedes hacer?", "¿Qué tan confiable es?")


def reply(text: str, sc: Scenario, store: Store, places: list[Place]) -> Iterator[dict]:
    t = fold(text)
    zones = list(store.zones.values())
    parsed = interpret.by_rules(text, places, store.years)
    hazard, year = parsed.hazard or sc.hazard, parsed.year or sc.year
    asks_change = {k for k in parsed.levers if k != "duration_days"}

    if re.search(RESET, t) and not asks_change:
        yield say("Listo, quité los cambios. Ahora ves las condiciones observadas.")
        yield _load(store, _view(sc, levers={}), None)
        yield done("¿Dónde hay más riesgo?")
        return
    if re.search(REPORT, t) and not re.match(r"^\W*(como|donde)\b", t):
        full = bool(re.search(FULL, t))
        target = _view(sc, hazard=hazard, year=year, place=parsed.place)
        place = parsed.place.name if parsed.place else "la zona que se ve en el mapa"
        yield say(f"Aquí tienes el informe completo de {place}: los tres riesgos y las seis situaciones." if full else
                  f"Aquí tienes el informe de {HAZARD_LABEL[hazard].lower()} de {place}.")
        if parsed.place or parsed.hazard or parsed.year:
            yield _load(store, target, parsed.place)
        yield act("report", full=full)
        yield done() if full else done("Dame el informe completo")
        return
    if re.search(COMPARE, t) and len(found := _mentioned(t, zones)) > 1:
        yield from _compare(found, store, year)
        return
    if not asks_change and not parsed.place and guide.about_factors(text):
        yield say(guide.FACTORS[hazard], "guia")
        yield done(f"¿Dónde hay más {HAZARD_LABEL[hazard].lower()}?", "¿Qué tan confiable es?")
        return
    if not asks_change and re.search(RANK, t) and not re.match(r"^\W*(y )?por ?que\b", t):
        yield from _ranking(t, sc, store, hazard, year)
        return

    # Una situación con nombre propio, salvo que la persona haya dado sus propias cifras.
    key = next((k for k, pat in SITUATION if re.search(pat, t)), None)
    if key and not asks_change and not re.search(r"^\W*(que es|por ?que)\b", t):
        spec = SITUATIONS[key]
        target = _view(sc, hazard=spec["hazard"], year=year, levers=spec["levers"], place=parsed.place, whole=bool(re.search(WHOLE, t)))
        run, s = execute(store, target)
        yield say(f"{spec['title']}. {spec['text']}")
        yield say(" ".join(explain.narrative(run, s)[:2]))
        yield _load(store, target, parsed.place)
        yield act("report", full=False, situation=key)
        yield done("¿Por qué?", "Quita los cambios")
        return

    topic = guide.lookup(text)
    # Un cambio con cifra o un lugar pesan más que una palabra suelta de la guía («niveles», «datos»).
    if topic and not asks_change and not parsed.place and not re.match(r"^\W*(por ?que|explica)", t):
        yield say(topic.text, "guia")
        if topic.key == "recorrido":
            yield act("tour")
        yield done(*topic.ask)
        return

    if re.search(TREND, t) and not asks_change:
        target = _view(sc, hazard=hazard, levers={}, place=parsed.place)
        run, _ = execute(store, target)
        yield _trend(run, store, hazard)
        yield _load(store, target, parsed.place)
        yield done("¿Por qué?")
        return

    if parsed.intent == "unknown" and re.search(CHANGE, t):
        yield {"type": "status", "text": "Lo interpreto con la IA local. En este equipo puede tardar un minuto."}
        parsed = ask_model(text, parsed)
    if parsed.intent == "unknown":
        yield from _free_answer(text, sc, store)
        return

    keep = {k: getattr(sc.levers, k) for k in sc.levers.active()}
    target = _view(sc, hazard=parsed.hazard, year=parsed.year, levers={**keep, **parsed.levers} if parsed.intent == "simulate" and parsed.levers else
                   {} if parsed.place and parsed.intent == "simulate" else keep, place=parsed.place, whole=bool(re.search(WHOLE, t)))
    run, s = execute(store, target)
    lines = explain.narrative(run, s)
    for w in parsed.warnings:
        yield {"type": "warning", "text": w}
    if parsed.use_selection and sc.zone is None:
        yield {"type": "warning", "text": "No hay ninguna zona seleccionada, así que tomé toda la región. Dibuja un área para acotarla."}
    if parsed.source == "ia":
        yield say("Entendí: " + "; ".join(parsed.understood) + ".", "ia")
    yield say(" ".join(lines if parsed.intent == "explain" else lines[:2]))
    if parsed.intent == "simulate":
        hi = s["population"]["high"]
        if hi >= 100 and not any("nivel alto" in x for x in lines[:2]):
            yield say(f"En nivel alto o muy alto viven unas {people(hi)} personas.")
        yield _load(store, target, parsed.place)
        yield act("report", full=False)
        yield done("¿Por qué?", "¿Ha cambiado con los años?", "Quita los cambios" if target.levers.active() else "Dame el informe completo")
    else:
        yield _load(store, target, parsed.place)
        yield done("Dame el PDF", "¿Qué tan confiable es?")
