"""Traduce una petición en español a parámetros del simulador.

Primero se aplican reglas: son instantáneas y no inventan cifras. El modelo local solo se
consulta cuando las reglas no encuentran ningún cambio que simular, y su respuesta se valida
contra los mismos rangos y contra los números que el usuario escribió.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Literal

from ..engine.model import HAZARD_LABEL, LEVER_LABEL, Hazard, Levers

DEFAULT_CHANGE = 20.0     # % si la persona no dice cuánto
DEFAULT_DEGREES = 1.5     # °C si la persona no dice cuánto

UNITS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
         "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "veinte": 20,
         "veinticinco": 25, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
         "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100}

VARIABLES: tuple[tuple[str, str], ...] = (
    # El orden importa: «velocidad» o «tráfico» antes que «urbano», etc.
    ("road_speed_pct", r"\b(trafico|transito|congestion\w*|trancadera\w*|bloqueo\w*|velocidad|accesibilidad|movilidad|vial\w*|vias|carreteras?)\b"),
    ("precip_pct", r"\b(lluvi\w*|llueve\w*|llover|lloviera|precipitaci\w*|aguacero\w*|tormenta\w*)\b"),
    ("veg_pct", r"\b(vegetaci\w*|vegetal|arbol\w*|bosque\w*|areas? verdes?|reforest\w*|deforest\w*|forestal\w*|plantas)\b"),
    ("urban_pct", r"\b(urban\w*|ciudad|construcci\w*|construy\w*|edific\w*|mancha|asentamiento\w*|loteamiento\w*)\b"),
    ("temp_delta", r"\b(temperatura\w*|grados?|calentamiento|calient\w*|calido|calor|enfri\w*|frio)\b|°|º"),
)
UP = r"\b(aument\w*|sub\w*|increment\w*|mas|crec\w*|crezc\w*|mayor\w*|elev\w*|expan\w*|gan\w*|reforest\w*|plant\w*|mejor\w*|amplia\w*|agreg\w*|anad\w*|calient\w*|calentamiento|calido)\b"
DOWN = r"\b(reduc\w*|reduz\w*|baj\w*|dismin\w*|menos|cae\w*|caiga\w*|pierd\w*|perdid\w*|perder|deforest\w*|quit\w*|menor\w*|recort\w*|empeor\w*|elimin\w*|tala\w*|enfri\w*|frio)\b"
CONGESTION = r"\b(trafico|transito|congestion\w*|trancadera\w*|bloqueo\w*)\b"

HAZARDS: tuple[tuple[Hazard, str], ...] = (
    ("landslide", r"\b(desliz\w*|derrumb\w*|mazamorra\w*|remocion en masa|ladera\w*)\b"),
    ("drought", r"\b(sequia\w*|hidric\w*|escasez|falta de agua|desabastecimiento)\b"),
    ("heat", r"\b(calor urbano|isla\w* de calor|ola\w* de calor|riesgo de calor|indice de calor)\b"),
)
EXPLAIN = r"^\W*(por ?que|explica\w*|que factor\w*|cual\w* (es|son)|donde|que zona\w*|que tan|como (afecta|influye)|resum\w*|analiza\w*)\b"
HYPOTHETICAL = r"\b(si|que pasa\w*|simul\w*|supon\w*|imagin\w*)\b"
SELECTION = r"\b(est[ae] (zona|area|poligono|sector|lugar|circulo|region)|aqui|(zona|area) (dibujada|seleccionada|marcada|actual))\b"
PLACE_PREFIX = (r"(?:\b(?:en|de|del|para|por|sobre|hacia|a)\s+(?:la\s+|el\s+|los\s+|las\s+)?"
                r"(?:(?:zona|barrio|distrito|municipio|macrodistrito|sector|area)\s+(?:de\s+|del\s+)?(?:la\s+|el\s+)?)?)")


def fold(s: str) -> str:
    """Minúsculas y sin tildes; conserva el símbolo de grado."""
    parts = unicodedata.normalize("NFKD", s.replace("º", "°"))
    return "".join(ch for ch in parts if not unicodedata.combining(ch)).lower()


@dataclass
class Place:
    id: int
    name: str
    kind: str


@dataclass
class Interpretation:
    intent: Literal["simulate", "explain", "unknown"] = "unknown"
    hazard: Hazard | None = None
    year: int | None = None
    levers: dict[str, float] = field(default_factory=dict)
    place: Place | None = None
    use_selection: bool = False
    understood: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source: Literal["reglas", "ia"] = "reglas"


def _digits(t: str) -> str:
    """«treinta y cinco por ciento» -> «35 %»; «3,5» -> «3.5»."""
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    tens = "treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa"
    ones = "un|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve"
    t = re.sub(rf"\b({tens}) y ({ones})\b", lambda m: str(UNITS[m[1]] + UNITS[m[2]]), t)
    unit = r"(?=\s*(?:%|por ciento|grados?|°|dias?|semanas?|mes(?:es)?)\b|\s*[%°])"
    t = re.sub(rf"\b({'|'.join(UNITS)})\b{unit}", lambda m: str(UNITS[m[1]]), t)
    return re.sub(r"\bpor ciento\b", "%", t)


def province(t: str) -> str:
    """«la provincia de Murillo» -> «la provincia murillo», como figura en la lista de lugares."""
    return re.sub(r"\bprovincia (?:de |del )(?!la paz)", "provincia ", t)


def find_place(t: str, places: list[Place]) -> tuple[Place | None, str | None]:
    """(lugar encontrado, sugerencia si el nombre no existe)."""
    rank = {"zona": 0, "macrodistrito": 1, "municipio": 1, "distrito": 1, "lugar": 2, "provincia": 3}
    t = province(t)
    best: tuple[tuple, Place] | None = None
    for p in places:
        name = fold(p.name).strip()
        if len(name) < 4:
            continue
        if p.kind == "provincia" and name not in t:
            name = name.removeprefix("provincia ")  # «en Pacajes» basta si no hay otro lugar con ese nombre
            if name == "los andes":  # casi siempre es la cordillera
                continue
        m = re.search(PLACE_PREFIX + re.escape(name) + r"\b", t)
        if not m and (" " in name and len(name) > 7):
            m = re.search(rf"\b{re.escape(name)}\b", t)
        if m:
            key = (-len(name), rank.get(p.kind, 4))
            if best is None or key < best[0]:
                best = (key, p)
    if best:
        return best[1], None
    m = re.search(r"\ben (?:la zona de |el barrio |la zona |el distrito )?([a-z][a-z ]{3,30}?)(?=$|[,.;?]|\s(?:durante|con|si|por|y|el|la|un|una|de|para)\b)", t)
    if m and not re.search(SELECTION, m[0]):
        names = {fold(p.name): p.name for p in places}
        close = get_close_matches(m[1].strip(), names, n=1, cutoff=0.82)
        if close:
            return next(p for p in places if p.name == names[close[0]]), None
        if not re.match(r"(verano|invierno|otono|primavera|total|general|toda|todo|ladera|epoca|temporada|los proximos|ell[oa]s?\b|est[aeo]s?\b|es[aeo]s?\b|aquell|cada|cual|que\b|mi\b|el mapa)", m[1]):
            return None, m[1].strip()
    return None, None


def _direction(clause: str) -> int:
    up, down = re.search(UP, clause), re.search(DOWN, clause)
    if up and down:
        return 1 if up.start() < down.start() else -1
    return 1 if up else -1 if down else 0


def _clamp(key: str, value: float, out: Interpretation) -> float:
    f = Levers.model_fields[key]
    lo = next(m.ge for m in f.metadata if hasattr(m, "ge"))
    hi = next(m.le for m in f.metadata if hasattr(m, "le"))
    clipped = min(max(value, lo), hi)
    if clipped != value:
        out.warnings.append(f"{LEVER_LABEL[key]}: {value:g} está fuera del rango del modelo; usé {clipped:g}.")
    return clipped


def describe(key: str, v: float, *, lower: bool = False) -> str:
    unit = {"temp_delta": " °C", "duration_days": " días"}.get(key, " %")
    sign = "" if key == "duration_days" else "+" if v > 0 else "−" if v < 0 else ""
    label = LEVER_LABEL[key].lower() if lower else LEVER_LABEL[key]
    return f"{label} {sign}{abs(v):g}{unit}".replace(".", ",")


def by_rules(text: str, places: list[Place], years: list[int]) -> Interpretation:
    out = Interpretation()
    raw = _digits(re.sub(r"\s+", " ", fold(text)).strip())

    for h, pat in HAZARDS:
        if re.search(pat, raw):
            out.hazard = h
            break
    # El nombre del riesgo no debe confundirse con una orden («calor urbano» no es expansión).
    t = raw
    for _, pat in HAZARDS:
        t = re.sub(pat, " ", t)

    out.use_selection = bool(re.search(SELECTION, t))
    if not out.use_selection:
        out.place, missing = find_place(t, places)
        if missing:
            out.warnings.append(f"No encontré el lugar «{missing}»; uso la zona que está en el mapa.")
        if out.place:
            t = re.sub(PLACE_PREFIX + "?" + re.escape(fold(out.place.name)), " ", t)

    if m := re.search(r"\b(?:19|20)\d\d\b", t):
        y = int(m[0])
        if y in years:
            out.year = y
        else:
            out.warnings.append(f"No hay datos del año {y}; están disponibles de {years[0]} a {years[-1]}.")
        t = t.replace(m[0], " ")

    if m := re.search(r"\b(\d+)\s*(dia|semana|mes)", t):
        days = int(m[1]) * {"dia": 1, "semana": 7, "mes": 30}[m[2]]
        out.levers["duration_days"] = _clamp("duration_days", days, out)
        t = t[: m.start()] + " " + re.sub(r"^\w*", "", t[m.end():])

    # «¿Por qué es peor cuando se construye?» pregunta; «¿qué pasa si se construye más?» pide simular.
    asks = bool(re.search(EXPLAIN, raw))
    only_asks = asks and not re.search(HYPOTHETICAL, raw)
    previous = 0
    for clause in re.split(r"[,;?!]|\.(?!\d)|\by\b|\be\b|\bpero\b|\bmientras\b|\bjunto con\b|\bcon (?=un |una |mas |menos )", t):
        key = next((k for k, pat in VARIABLES if re.search(pat, clause)), None)
        if not key:
            continue
        sign = _direction(clause) or previous
        previous = sign or previous
        if key == "veg_pct" and (m := re.search(r"\b(de|re)forest", clause)):
            sign = -1 if m[1] == "de" else 1
        if key == "road_speed_pct" and re.search(CONGESTION, clause):
            sign = -(sign or 1)  # más tráfico significa menos velocidad

        if key == "temp_delta":
            m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:°|grados?|c\b)", clause)
            size = float(m[1]) if m else None
        else:
            m = re.search(r"(-?\d+(?:\.\d+)?)\s*%", clause)
            size = float(m[1]) if m else None
            if size is None:
                if re.search(r"\b(duplic\w*|doble)\b", clause):
                    size, sign = 100, 1
                elif re.search(r"\btriplic\w*\b", clause):
                    size, sign = 200, 1
                elif re.search(r"\bmitad\b", clause):
                    size, sign = 50, -1
                elif re.search(r"\b(sin|nada de|cero|toda la)\b", clause) and key in ("precip_pct", "veg_pct"):
                    size, sign = (80, -1) if key == "precip_pct" else (100, -1)
        if size is None:
            if not sign or only_asks:
                continue  # solo se menciona la variable, no se pide cambiarla
            size, amount = (DEFAULT_DEGREES, "1,5 °C") if key == "temp_delta" else (DEFAULT_CHANGE, "20 %")
            out.warnings.append(f"No indicaste cuánto cambia {LEVER_LABEL[key].lower()}; usé {amount}.")
        if size < 0:
            size, sign = -size, -1
        value = size * (sign or 1)
        if key == "urban_pct" and value < 0:
            out.warnings.append("El modelo no simula reducción de la superficie urbana; ignoré ese cambio.")
            continue
        out.levers[key] = _clamp(key, value, out)

    changes = {k for k in out.levers if k != "duration_days"}
    if changes or (out.levers and not asks):
        out.intent = "simulate"
    elif asks:
        out.intent = "explain"
        out.levers.clear()
    elif out.hazard or out.year or out.place:
        out.intent = "simulate"
    _summarize(out)
    return out


def _summarize(out: Interpretation) -> None:
    out.understood = [describe(k, v) for k, v in out.levers.items()]
    if out.hazard:
        out.understood.append(f"Riesgo: {HAZARD_LABEL[out.hazard]}")
    if out.year:
        out.understood.append(f"Año base: {out.year}")
    if out.place:
        out.understood.append(f"Lugar: {out.place.name}")
    elif out.use_selection:
        out.understood.append("Lugar: zona seleccionada")


# ------------------------------------------------------------------------------- modelo local
LLM_SYSTEM = (
    "Conviertes una petición en cambios para un simulador de riesgos. Responde solo JSON. "
    "Cada campo es el cambio pedido, en porcentaje (30 significa +30 %, -20 significa -20 %); "
    "temp_delta en grados Celsius; duration_days en días. Usa 0 en lo que no se mencione. "
    "hazard: landslide=deslizamiento, drought=sequía, heat=calor, none=no se menciona."
)
LLM_FIELDS = ("precip_pct", "temp_delta", "veg_pct", "urban_pct", "road_speed_pct", "duration_days")
LLM_SCHEMA = {
    "type": "object",
    "properties": {**{k: {"type": "number"} for k in LLM_FIELDS},
                   "hazard": {"type": "string", "enum": ["landslide", "drought", "heat", "none"]}},
    "required": [*LLM_FIELDS, "hazard"],
}


def merge_llm(text: str, base: Interpretation, data: dict) -> Interpretation:
    """Incorpora la respuesta del modelo sin confiar en ella: rangos, signo y cifras se revisan."""
    said = {abs(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", _digits(fold(text)))}
    for k in LLM_FIELDS:
        try:
            v = float(data.get(k) or 0)
        except (TypeError, ValueError):
            continue
        if v == 0 or k in base.levers or (k == "urban_pct" and v < 0):
            continue
        # Con frecuencia el modelo devuelve 0,3 o 1,3 cuando se pidió 30 %.
        if k.endswith("_pct") and abs(v) not in said:
            fixed = next((s for s in said if s and (abs(abs(v) * 100 - s) < 0.5 or abs((abs(v) - 1) * 100 - s) < 0.5)), None)
            if fixed:
                v = fixed if v > 0 else -fixed
        v = _clamp(k, v, base)
        if k == "duration_days":
            v = round(v)
        base.levers[k] = v
        if abs(v) not in said:
            base.warnings.append(f"{describe(k, v)} es una suposición de la IA local: tu texto no da esa cifra.")
    if not base.hazard and data.get("hazard") in ("landslide", "drought", "heat"):
        base.hazard = data["hazard"]
    if base.levers:
        base.intent, base.source = "simulate", "ia"
    _summarize(base)
    return base
