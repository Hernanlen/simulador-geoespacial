"""Modelos de riesgo. Funciones puras sobre vectores de celdas: mismos datos y parámetros,
mismo resultado.

Cada índice va de 0 a 100 y tiene la forma

    índice = 100 · compuerta · Σ peso_i · factor_i        (factor_i en 0-1, pesos suman 1)

Así, el aporte de cada factor es compuerta · peso_i · factor_i y la suma de aportes es
exactamente el índice: la explicación no es una aproximación del modelo, es el modelo.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy.ndimage import gaussian_filter

MODEL_VERSION = "1.1.0"

Hazard = Literal["landslide", "drought", "heat"]
HAZARDS: tuple[Hazard, ...] = ("landslide", "drought", "heat")
HAZARD_LABEL = {"landslide": "Deslizamiento", "drought": "Sequía", "heat": "Calor urbano"}

LEVELS = ("Muy bajo", "Bajo", "Medio", "Alto", "Muy alto")
LEVEL_EDGES = np.array([20.0, 40.0, 60.0, 80.0])

DURATIONS = np.array([1, 2, 3, 5, 7, 10, 15, 30], "f8")


class Levers(BaseModel):
    """Palancas del simulador. Cero (o 3 días) significa «sin cambio»."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    precip_pct: float = Field(0, ge=-80, le=150, description="Cambio de precipitación, %")
    duration_days: int = Field(3, ge=1, le=30, description="Días de lluvia acumulada del evento")
    temp_delta: float = Field(0, ge=-3, le=6, description="Cambio de temperatura, °C")
    veg_pct: float = Field(0, ge=-100, le=100, description="Cambio de cobertura vegetal, %")
    urban_pct: float = Field(0, ge=0, le=150, description="Crecimiento de superficie urbana, %")
    road_speed_pct: float = Field(0, ge=-90, le=50, description="Cambio de velocidad vial, %")

    def active(self) -> list[str]:
        """Palancas que se apartan de la situación base."""
        default = Levers()
        return [k for k in type(self).model_fields if getattr(self, k) != getattr(default, k)]


LEVER_LABEL = {
    "precip_pct": "Precipitación", "duration_days": "Duración de la lluvia", "temp_delta": "Temperatura",
    "veg_pct": "Cobertura vegetal", "urban_pct": "Expansión urbana", "road_speed_pct": "Velocidad vial",
}

# ------------------------------------------------------------------ pesos y su justificación
WEIGHTS: dict[Hazard, dict[str, float]] = {
    "landslide": {"terrain": 0.50, "rain": 0.25, "bare": 0.15, "built": 0.10},
    "drought": {"deficit": 0.45, "evaporation": 0.20, "retention": 0.20, "demand": 0.15},
    "heat": {"temperature": 0.50, "built": 0.25, "bare": 0.25},
}
FACTOR_LABEL = {
    "landslide": {
        "terrain": "Pendiente y tipo de suelo", "rain": "Lluvia acumulada",
        "bare": "Falta de vegetación", "built": "Urbanización en ladera",
    },
    "drought": {
        "deficit": "Déficit de lluvia", "evaporation": "Demanda de evaporación",
        "retention": "Poca retención de agua", "demand": "Consumo urbano",
    },
    "heat": {
        "temperature": "Temperatura máxima", "built": "Superficie construida", "bare": "Falta de vegetación",
    },
}

# Palancas que intervienen en cada índice. La velocidad vial solo cambia la prioridad.
RELEVANT: dict[Hazard, tuple[str, ...]] = {
    "landslide": ("precip_pct", "duration_days", "veg_pct", "urban_pct", "road_speed_pct"),
    "drought": ("precip_pct", "temp_delta", "veg_pct", "urban_pct", "road_speed_pct"),
    "heat": ("temp_delta", "veg_pct", "urban_pct", "road_speed_pct"),
}


def ramp(x, lo: float, hi: float) -> np.ndarray:
    """Normalización lineal a 0-1 entre dos valores físicos fijos. Conserva la precisión de entrada."""
    return np.minimum(np.maximum((np.asarray(x) - lo) * (1 / (hi - lo)), 0.0), 1.0)


def level_of(index: np.ndarray) -> np.ndarray:
    return np.digitize(index, LEVEL_EDGES)


@dataclass
class Cells:
    """Estado de las celdas para un año base. Todos los campos son vectores de longitud n.

    Solo se guardan las celdas con datos; `pos` dice dónde cae cada una en la rejilla de rows × cols
    (None = la rejilla completa, en orden).
    """

    rows: int
    cols: int
    slope: np.ndarray           # grados
    elevation: np.ndarray       # m
    stress: np.ndarray          # media de tan(pendiente) / tan(ángulo de fricción)
    water: np.ndarray           # fracción de agua, nieve o hielo
    wetland: np.ndarray         # fracción de humedal o bofedal
    ndvi: np.ndarray
    built: np.ndarray           # fracción construida
    ppt_year: np.ndarray        # mm
    ppt_wet: np.ndarray         # mm, diciembre-marzo
    ppt_wet_clim: np.ndarray    # mm, media 1991-2020
    pet_year: np.ndarray        # mm
    tmax_hot: np.ndarray        # °C, tres meses más cálidos
    tmean: np.ndarray           # °C
    rain_event: np.ndarray      # (duraciones, n) mm con retorno de 2 años
    population: np.ndarray
    hospital_min: np.ndarray    # minutos
    pos: np.ndarray | None = None
    density: float | None = None  # habitantes por unidad construida en la ciudad; None = calcularla

    @property
    def n(self) -> int:
        return len(self.slope)

    @property
    def urban_density(self) -> float:
        if self.density is None:
            urban = self.built > 0.2
            self.density = float(self.population[urban].sum() / max(self.built[urban].sum(), 1e-9)) if urban.any() else 0.0
        return self.density

    def subset(self, idx: np.ndarray) -> Cells:
        """Solo las celdas `idx`. Sirve para todo lo que no depende de las vecinas."""
        arrays = {f.name: getattr(self, f.name)[..., idx] for f in fields(self) if f.name not in ("rows", "cols", "pos", "density")}
        return Cells(rows=1, cols=len(idx), density=self.urban_density, **arrays)


@dataclass
class Perturb:
    """Desvíos para el análisis de incertidumbre. Los valores por defecto son neutros."""

    rain: float = 1.0
    temp: float = 0.0
    pet: float = 1.0
    ndvi: float = 0.0
    strength: float = 1.0
    weights: dict[str, float] | None = None


NEUTRAL = Perturb()


# ------------------------------------------------------------------------- estado simulado
def vegetation_cover(ndvi: np.ndarray) -> np.ndarray:
    """Fracción vegetal a partir de NDVI (suelo desnudo 0,10; vegetación densa 0,70)."""
    return ramp(ndvi, 0.10, 0.70)


def expand_urban(c: Cells, pct: float, mask: np.ndarray) -> np.ndarray:
    """Reparte `pct` % más de superficie construida dentro de la zona.

    Crece primero donde ya hay ciudad cerca, con menos preferencia por laderas muy inclinadas.
    """
    if pct <= 0:
        return c.built
    capacity = np.clip(0.95 - c.water - c.wetland, c.built, None)
    grid = np.zeros(c.rows * c.cols)
    grid[slice(None) if c.pos is None else c.pos] = c.built
    near = gaussian_filter(grid.reshape(c.rows, c.cols), sigma=1.5, mode="nearest").ravel()
    near = near if c.pos is None else near[c.pos]
    # En La Paz se construye en ladera, así que la pendiente frena pero no impide.
    suitability = near * (1.0 - 0.75 * ramp(c.slope, 10, 35)) * mask
    built = c.built.copy()
    pending = c.built[mask].sum() * pct / 100
    for _ in range(25):
        weight = suitability * (capacity - built)
        total = weight.sum()
        if pending < 1e-6 or total < 1e-9:
            break
        add = np.minimum(pending * weight / total, capacity - built)
        built += add
        pending -= add.sum()
    return built


@dataclass
class State:
    """Condiciones físicas de las celdas después de aplicar las palancas."""

    built: np.ndarray
    veg: np.ndarray
    rain_ratio: np.ndarray   # lluvia del evento / umbral de activación
    rain_mm: np.ndarray
    ppt: np.ndarray
    pet: np.ndarray
    tmax: np.ndarray
    population: np.ndarray
    hospital_min: np.ndarray


def rain_threshold(days: float) -> float:
    """Lluvia mínima (mm) que activa deslizamientos, Guzzetti et al. (2008): I = 2,20·D^-0,44."""
    hours = days * 24
    return 2.20 * hours**-0.44 * hours


def simulate_state(c: Cells, lv: Levers, mask: np.ndarray, p: Perturb = NEUTRAL,
                   built: np.ndarray | None = None) -> State:
    """`mask` limita las palancas a la zona elegida; `built` permite reutilizar la expansión."""
    if built is None:
        built = expand_urban(c, lv.urban_pct, mask)
    kind = c.slope.dtype  # 32 bits con los datos reales: la mitad de memoria y más rápido
    m = mask.astype(kind)
    rain_factor = 1 + m * lv.precip_pct / 100
    dt = m * lv.temp_delta

    veg = vegetation_cover(c.ndvi + p.ndvi)
    # Lo que se construye reemplaza vegetación en la misma proporción.
    veg = veg * (1 - built) / np.maximum(1 - c.built, 0.05)
    veg = np.clip(veg * (1 + m * lv.veg_pct / 100), 0, np.maximum(1 - built - c.water, 0))

    # Evento: lluvia de retorno 2 años para la duración pedida, según lo húmedo del año base.
    def event(days: float) -> np.ndarray:
        x = np.log(DURATIONS)
        i = int(np.clip(np.searchsorted(x, np.log(days)) - 1, 0, len(x) - 2))
        t = float((np.log(days) - x[i]) / (x[i + 1] - x[i]))
        return np.exp((1 - t) * np.log(c.rain_event[i]) + t * np.log(c.rain_event[i + 1]))

    base_days = Levers().duration_days
    anomaly = c.ppt_wet / np.maximum(c.ppt_wet_clim, 1)
    mm = np.where(mask, event(lv.duration_days), event(base_days)) * anomaly * rain_factor * p.rain
    thr = np.where(mask, rain_threshold(lv.duration_days), rain_threshold(base_days)).astype(kind)

    tmean = c.tmean + p.temp
    # Hargreaves-Samani: la evapotranspiración potencial es proporcional a (T + 17,8).
    pet = c.pet_year * p.pet * (tmean + dt + 17.8) / (c.tmean + 17.8)

    added = np.maximum(built - c.built, 0)
    return State(
        built=built, veg=veg, rain_ratio=mm / thr, rain_mm=mm,
        ppt=c.ppt_year * rain_factor * p.rain, pet=pet, tmax=c.tmax_hot + dt + p.temp,
        population=c.population + added * c.urban_density,
        hospital_min=c.hospital_min / (1 + m * lv.road_speed_pct / 100),
    )


# ------------------------------------------------------------------------------- factores
def factors(hazard: Hazard, c: Cells, s: State, p: Perturb = NEUTRAL) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Devuelve (compuerta, factores 0-1)."""
    if hazard == "landslide":
        # Sin pendiente no hay deslizamiento, por mucha lluvia que caiga.
        gate = ramp(c.slope, 2, 8) * (1 - c.water)
        return gate, {
            # Talud infinito: la ladera está al límite cuando tan(pendiente) = tan(fricción).
            # Por eso 12° en arcilla pesa más que 25° en roca.
            "terrain": ramp(c.stress * p.strength, 0.2, 1.0),
            "rain": ramp(s.rain_ratio, 0.5, 4.0),
            "bare": np.clip(1 - s.veg, 0, 1),
            "built": s.built,
        }
    if hazard == "drought":
        gate = 1 - c.water
        balance = s.ppt / np.maximum(s.pet, 1)  # índice de aridez de UNEP
        return gate, {
            "deficit": 1 - ramp(balance, 0.20, 1.0),
            "evaporation": ramp(s.pet, 800, 1600),
            "retention": np.clip(1 - s.veg - c.wetland, 0, 1),
            "demand": ramp(np.log1p(s.population), 0, np.log1p(3000)),
        }
    gate = 1 - c.water
    return gate, {
        "temperature": ramp(s.tmax, 8, 30),
        "built": s.built,
        "bare": np.clip(1 - s.veg, 0, 1),
    }


def contributions(hazard: Hazard, c: Cells, s: State, p: Perturb = NEUTRAL) -> dict[str, np.ndarray]:
    """Puntos que aporta cada factor. Su suma es el índice."""
    gate, f = factors(hazard, c, s, p)
    w = p.weights or WEIGHTS[hazard]
    return {k: 100 * gate * w[k] * f[k] for k in f}


def index(hazard: Hazard, c: Cells, s: State, p: Perturb = NEUTRAL) -> np.ndarray:
    return sum(contributions(hazard, c, s, p).values())


def priority(idx: np.ndarray, s: State) -> np.ndarray:
    """Prioridad de atención 0-100: amenaza donde hay gente, más urgente si está aislada."""
    exposed = ramp(np.log1p(s.population), 0, np.log1p(3000))
    isolated = ramp(s.hospital_min, 5, 60)
    return np.where(s.population >= 1, idx * (0.75 * exposed + 0.25 * isolated), 0.0)
