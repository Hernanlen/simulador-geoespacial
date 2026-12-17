"""Ejecuta un escenario completo: índice, causas del cambio, incertidumbre y resumen."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property, lru_cache
from itertools import combinations
from math import factorial

import numpy as np

from .model import (
    DURATIONS, HAZARDS, LEVEL_EDGES, NEUTRAL, RELEVANT, WEIGHTS, Cells, Hazard, Levers, Perturb,
    contributions, expand_urban, factors, index, level_of, priority, ramp, simulate_state, vegetation_cover,
)

DRAWS = 80
SEED = 20250101
CHUNK = 32_000  # celdas


@lru_cache(maxsize=1)
def _pool() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(min(4, os.cpu_count() or 1))  # con más hilos se estorban entre sí


def scenario_index(hazard: Hazard, c: Cells, lv: Levers, mask: np.ndarray, p: Perturb = NEUTRAL,
                   built: np.ndarray | None = None) -> np.ndarray:
    return index(hazard, c, simulate_state(c, lv, mask, p, built), p)


def lever_effects(hazard: Hazard, c: Cells, lv: Levers, mask: np.ndarray) -> dict[str, np.ndarray]:
    """Cuánto del cambio se debe a cada palanca, por celda (valores de Shapley exactos).

    Promedia el efecto de cada palanca en todos los órdenes posibles, de modo que la suma de
    efectos coincide con (escenario - base) aunque las palancas interactúen entre sí.
    """
    active = [k for k in lv.active() if k in RELEVANT[hazard] and k != "road_speed_pct"]
    n = len(active)
    if not n:
        return {}
    default = Levers()
    # Fuera de la zona no cambia nada: basta calcular dentro. La expansión sí necesita a las vecinas.
    idx = np.flatnonzero(mask)
    grown, here = expand_urban(c, lv.urban_pct, mask)[idx], c.subset(idx)
    inside = np.ones(len(idx), bool)
    value: dict[frozenset, np.ndarray] = {}
    for r in range(n + 1):
        for combo in combinations(active, r):
            on = set(combo)
            partial = Levers(**{k: getattr(lv if k in on else default, k) for k in Levers.model_fields})
            value[frozenset(on)] = scenario_index(
                hazard, here, partial, inside, built=grown if "urban_pct" in on else here.built)
    out = {}
    for k in active:
        rest = [a for a in active if a != k]
        total = np.zeros(len(idx))
        for r in range(n):
            weight = factorial(r) * factorial(n - r - 1) / factorial(n)
            for combo in combinations(rest, r):
                s = frozenset(combo)
                total += weight * (value[s | {k}] - value[s])
        out[k] = np.zeros(c.n)
        out[k][idx] = total
    return out


def perturbed_index(hazard: Hazard, c: Cells, lv: Levers, built: np.ndarray):
    """Función que recalcula el índice para un desvío, repitiendo solo lo que ese desvío cambia.

    Da lo mismo que `scenario_index(..., p, built)` con toda la zona seleccionada, varias veces más rápido.
    """
    st = simulate_state(c, lv, np.ones(c.n, bool), built=built)
    gate, fixed = factors(hazard, c, st)
    gate = 100 * gate
    keep = (1 - built) / np.maximum(1 - c.built, 0.05) * (1 + lv.veg_pct / 100)
    room = np.maximum(1 - built - c.water, 0)

    def bare(p: Perturb) -> np.ndarray:
        return 1 - np.minimum(vegetation_cover(c.ndvi + p.ndvi) * keep, room)

    if hazard == "landslide":
        def parts(p):
            return {"terrain": ramp(c.stress * p.strength, 0.2, 1.0), "rain": ramp(st.rain_ratio * p.rain, 0.5, 4.0),
                    "bare": bare(p), "built": fixed["built"]}
    elif hazard == "drought":
        warm = c.pet_year / (c.tmean + 17.8)

        def parts(p):
            pet = warm * p.pet * (c.tmean + p.temp + lv.temp_delta + 17.8)
            return {"deficit": 1 - ramp(st.ppt * p.rain / np.maximum(pet, 1), 0.20, 1.0), "evaporation": ramp(pet, 800, 1600),
                    "retention": np.maximum(bare(p) - c.wetland, 0), "demand": fixed["demand"]}
    else:
        def parts(p):
            return {"temperature": ramp(st.tmax + p.temp, 8, 30), "built": fixed["built"], "bare": bare(p)}

    def run(p: Perturb) -> np.ndarray:
        w = p.weights or WEIGHTS[hazard]
        total = np.zeros(c.n, gate.dtype)
        for k, v in parts(p).items():
            total += w[k] * v
        return total * gate

    return run


@dataclass
class Uncertainty:
    sd: np.ndarray            # desviación del índice por celda
    mean_range: tuple[float, float]   # p10-p90 del índice medio en la zona
    high_km2_range: tuple[float, float]


def draw_perturbations() -> dict[Hazard, list[Perturb]]:
    """Los mismos desvíos en todos los riesgos y zonas: los rangos son comparables y reproducibles."""
    out = {}
    for hazard, w in WEIGHTS.items():
        rng = np.random.default_rng(SEED)
        draws = []
        for _ in range(DRAWS):
            raw = {k: v * np.exp(rng.normal(0, 0.20)) for k, v in w.items()}
            total = sum(raw.values())
            draws.append(Perturb(
                rain=float(np.exp(rng.normal(0, 0.15))), temp=float(rng.normal(0, 0.8)),
                pet=float(np.exp(rng.normal(0, 0.08))), ndvi=float(rng.normal(0, 0.03)),
                strength=float(np.exp(rng.normal(0, 0.15))), weights={k: v / total for k, v in raw.items()},
            ))
        out[hazard] = draws
    return out


PERTURBATIONS = draw_perturbations()


def uncertainty(hazard: Hazard, c: Cells, lv: Levers, mask: np.ndarray, cell_km2: float) -> Uncertainty:
    """Monte Carlo sobre los pesos y los datos de entrada. `sd` es 0 fuera de la zona."""
    idx = np.flatnonzero(mask)
    built = expand_urban(c, lv.urban_pct, mask)
    draws = PERTURBATIONS[hazard]

    def part(i: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        run = perturbed_index(hazard, c.subset(i), lv, built[i])
        mean, m2 = np.zeros(len(i), c.slope.dtype), np.zeros(len(i), c.slope.dtype)
        total, high = np.zeros(len(draws)), np.zeros(len(draws))
        for k, p in enumerate(draws):
            x = run(p)
            d = x - mean
            mean += d / (k + 1)
            m2 += d * (x - mean)
            total[k], high[k] = x.sum(), (x >= LEVEL_EDGES[2]).sum()
        return m2, total, high

    # Trozos que caben en la caché del procesador, repartidos entre los núcleos: varias veces más rápido.
    c.urban_density  # se calcula una vez, antes de repartir  # noqa: B018
    pieces = np.array_split(idx, max(1, round(len(idx) / CHUNK)))
    done = list(_pool().map(part, pieces)) if len(pieces) > 1 else [part(idx)]
    sd = np.zeros(c.n)
    sd[idx] = np.sqrt(np.concatenate([d[0] for d in done]) / (DRAWS - 1))
    q = lambda a: tuple(float(v) for v in np.percentile(a, [10, 90]))  # noqa: E731
    return Uncertainty(sd, q(sum(d[1] for d in done) / len(idx)), q(sum(d[2] for d in done) * cell_km2))


@dataclass
class Result:
    """Resultado de un escenario, con todo lo necesario para explicarlo."""

    hazard: Hazard
    levers: Levers
    cells: Cells
    mask: np.ndarray
    cell_km2: float

    @cached_property
    def base_state(self):
        return simulate_state(self.cells, Levers(), self.mask)

    @cached_property
    def state(self):
        return simulate_state(self.cells, self.levers, self.mask)

    @cached_property
    def base(self) -> np.ndarray:
        return index(self.hazard, self.cells, self.base_state)

    @cached_property
    def index(self) -> np.ndarray:
        return index(self.hazard, self.cells, self.state)

    @cached_property
    def delta(self) -> np.ndarray:
        return self.index - self.base

    @cached_property
    def priority(self) -> np.ndarray:
        return priority(self.index, self.state)

    @cached_property
    def contributions(self) -> dict[str, np.ndarray]:
        return contributions(self.hazard, self.cells, self.state)

    @cached_property
    def effects(self) -> dict[str, np.ndarray]:
        return lever_effects(self.hazard, self.cells, self.levers, self.mask)

    @cached_property
    def uncertainty(self) -> Uncertainty:
        return uncertainty(self.hazard, self.cells, self.levers, self.mask, self.cell_km2)

    def by_level(self, idx: np.ndarray, pop: np.ndarray) -> list[dict]:
        lv = level_of(idx[self.mask])
        people = pop[self.mask]
        return [{"level": i, "km2": float((lv == i).sum() * self.cell_km2), "population": float(people[lv == i].sum())}
                for i in range(5)]


def trend(years: list[int], values: np.ndarray) -> dict:
    """Pendiente de Theil-Sen por década y prueba de Mann-Kendall."""
    from scipy.stats import kendalltau, theilslopes

    if np.ptp(values) < 1e-9:
        return {"per_decade": 0.0, "p_value": 1.0, "significant": False}
    slope = theilslopes(values, years)[0]
    p = kendalltau(years, values).pvalue
    return {"per_decade": float(slope * 10), "p_value": float(p), "significant": bool(p < 0.05)}


__all__ = ["DURATIONS", "HAZARDS", "Result", "Uncertainty", "lever_effects", "scenario_index", "trend", "uncertainty"]
