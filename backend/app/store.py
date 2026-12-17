"""Datos en memoria. Se leen de PostGIS al arrancar; los cálculos no tocan la base de datos."""

from __future__ import annotations

import json
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import cached_property, lru_cache

import numpy as np
import shapely
from pyproj import Transformer
from sqlalchemy import text

from .db import engine
from .engine.model import HAZARDS, Cells, Hazard, Levers, index, simulate_state
from .engine.simulate import Uncertainty, uncertainty
from .pack import runs

STATIC = ("slope", "elevation", "stress", "water", "wetland", "ppt_wet_clim", "population", "hospital_min")
YEARLY = ("ndvi", "built", "ppt_year", "ppt_wet", "pet_year", "tmax_hot", "tmean")
# Divisiones que se pueden recorrer y comparar, de la más amplia a la más detallada.
ZONE_KINDS = ("provincia", "municipio", "macrodistrito", "distrito", "zona")


class NoData(RuntimeError):
    pass


@dataclass(frozen=True)
class ZoneInfo:
    id: int
    name: str
    kind: str
    cells: np.ndarray
    box: dict


@dataclass
class Store:
    """Solo guarda las celdas con datos. Una celda es su posición en estos vectores; `pos`, su lugar en la rejilla."""

    version: str
    grid: dict
    validation: dict
    sources: list[dict]
    pos: np.ndarray
    static: dict[str, np.ndarray]
    yearly: dict[str, np.ndarray]   # (años, n)
    place: np.ndarray
    municipality: np.ndarray
    landcover: np.ndarray
    geology_unit: np.ndarray
    rain_event: np.ndarray
    _cells: OrderedDict[int, Cells] = field(default_factory=OrderedDict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def n(self) -> int:
        return len(self.pos)

    @property
    def years(self) -> list[int]:
        return self.grid["years"]

    @property
    def cell_km2(self) -> float:
        return (self.grid["cell_m"] / 1000) ** 2

    @cached_property
    def active(self) -> np.ndarray:
        """Máscara de toda la región."""
        return np.ones(self.n, bool)

    @cached_property
    def slot(self) -> np.ndarray:
        """Celda que ocupa cada lugar de la rejilla, o -1."""
        out = np.full(self.grid["rows"] * self.grid["cols"], -1, "i4")
        out[self.pos] = np.arange(self.n)
        return out

    def on_grid(self, values: np.ndarray) -> np.ndarray:
        """Valores colocados en la rejilla (filas, columnas), con NaN donde no hay celda."""
        out = np.full(len(self.slot), np.nan, "f4")
        out[self.pos] = values
        return out.reshape(self.grid["rows"], self.grid["cols"])

    @cached_property
    def _to_grid(self) -> Transformer:
        return Transformer.from_crs(4326, self.grid["epsg"], always_xy=True)

    def corners(self, idx: np.ndarray) -> np.ndarray:
        """Contorno lon/lat de cada celda: (n, 5, 2)."""
        g = self.grid
        r, c = np.divmod(self.pos[idx][:, None], g["cols"])
        x = g["x0"] + (c + np.array([0, 1, 1, 0, 0])) * g["cell_m"]
        y = g["y1"] - (r + np.array([0, 0, 1, 1, 0])) * g["cell_m"]
        return np.stack(self._to_grid.transform(x, y, direction="INVERSE"), axis=-1)

    @cached_property
    def centroid(self) -> np.ndarray:
        """(n, 2) lon, lat."""
        g = self.grid
        r, c = np.divmod(self.pos, g["cols"])
        return np.column_stack(self._to_grid.transform(
            g["x0"] + (c + 0.5) * g["cell_m"], g["y1"] - (r + 0.5) * g["cell_m"], direction="INVERSE"))

    def within(self, geom: shapely.Geometry) -> np.ndarray:
        """Celdas cuyo centro cae en la geometría (lon/lat). Si es menor que una celda, la celda que la contiene."""
        g = self.grid
        project = lambda p: np.column_stack(self._to_grid.transform(p[:, 0], p[:, 1]))  # noqa: E731
        z = shapely.transform(geom, project)
        if z.is_empty:
            return np.empty(0, "i8")
        x0, y0, x1, y1 = z.bounds
        cell = g["cell_m"]
        cols = np.arange(max(int((x0 - g["x0"]) // cell), 0), min(int((x1 - g["x0"]) // cell) + 1, g["cols"]))
        rows = np.arange(max(int((g["y1"] - y1) // cell), 0), min(int((g["y1"] - y0) // cell) + 1, g["rows"]))
        c, r = (a.ravel() for a in np.meshgrid(cols, rows))
        shapely.prepare(z)
        inside = shapely.contains_xy(z, g["x0"] + (c + 0.5) * cell, g["y1"] - (r + 0.5) * cell)
        found = self.slot[r[inside] * g["cols"] + c[inside]]
        if not inside.any():
            p = z.representative_point()
            c, r = int((p.x - g["x0"]) // cell), int((g["y1"] - p.y) // cell)
            found = self.slot[[r * g["cols"] + c]] if 0 <= c < g["cols"] and 0 <= r < g["rows"] else np.empty(0, "i4")
        return found[found >= 0].astype("i8")

    def cells(self, year: int) -> Cells:
        with self._lock:
            if year not in self._cells:
                i = self.years.index(year)
                self._cells[year] = Cells(
                    rows=self.grid["rows"], cols=self.grid["cols"], pos=self.pos, rain_event=self.rain_event,
                    **{k: self.static[k] for k in STATIC}, **{k: self.yearly[k][i] for k in YEARLY},
                )
            return self._cells[year]

    @cached_property
    def near_city(self) -> np.ndarray:
        """Entorno de La Paz y El Alto, donde está casi toda la cartografía de deslizamientos usada para validar."""
        w, s, e, n = self.grid["city_bbox"]
        lon, lat = self.centroid.T
        return (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)

    @lru_cache(maxsize=8)  # noqa: B019 - el almacén vive tanto como el proceso
    def history(self, hazard: Hazard) -> np.ndarray:
        """Índice base de cada año (años, n)."""
        out = np.zeros((len(self.years), self.n), "f4")
        for i, y in enumerate(self.years):
            c = self.cells(y)
            out[i] = index(hazard, c, simulate_state(c, Levers(), self.active))
        return out

    @lru_cache(maxsize=12)  # noqa: B019
    def base_uncertainty(self, hazard: Hazard, year: int) -> Uncertainty:
        """Incertidumbre sin cambios de toda la región: vale también fuera de la zona elegida."""
        return uncertainty(hazard, self.cells(year), Levers(), self.active, self.cell_km2)

    @cached_property
    def zones(self) -> dict[int, ZoneInfo]:
        """Provincias, municipios, macrodistritos, distritos y barrios, con las celdas que los forman."""
        with engine.connect() as cx:
            rows = cx.execute(text("SELECT id, name, kind, ST_AsBinary(geom) AS g, ST_AsGeoJSON(ST_Envelope(geom), 5) AS box "
                                   "FROM places WHERE kind = ANY(:k) ORDER BY id"), {"k": list(ZONE_KINDS)}).all()
        found = ((r, self.within(shapely.from_wkb(bytes(r.g)))) for r in rows)
        return {r.id: ZoneInfo(r.id, r.name, r.kind, ids, json.loads(r.box)) for r, ids in found if len(ids)}

    def warm(self) -> None:
        _ = self.zones, self.near_city
        for h in HAZARDS:
            self.history(h)
            self.base_uncertainty(h, self.years[-1])

    __hash__ = object.__hash__


def load_store() -> Store:
    with engine.connect() as cx:
        rel = cx.execute(text("SELECT version, grid, validation FROM releases WHERE is_current")).first()
        if rel is None:
            raise NoData("La base de datos está vacía. Ejecuta primero: make datos")
        if cx.execute(text("SELECT to_regclass('grids')")).scalar() is None:
            raise NoData("Los datos cargados son de una versión anterior del programa. Ejecuta: make datos")
        sources = [r.meta for r in cx.execute(text("SELECT meta FROM datasets WHERE version = :v ORDER BY key"), {"v": rel.version})]
        grids = {r.key: np.frombuffer(r.data, "<f4").reshape(r.shape) for r in cx.execute(text("SELECT key, shape, data FROM grids"))}
        # Por partes y con textos compartidos: medio millón de filas sueltas ocuparían cientos de MB.
        pos, words = [], [[], [], [], []]
        stream = cx.execution_options(yield_per=20_000).execute(
            text("SELECT id, place, municipality, landcover, geology_unit FROM cells ORDER BY id"))
        for r in stream:
            pos.append(r[0])
            for column, v in zip(words, r[1:]):
                column.append(sys.intern(v) if v else None)
    if not pos or grids["slope"].shape[1] != len(pos):
        raise NoData("Los datos cargados están incompletos o son de otra versión. Ejecuta: make datos")
    place, municipality, landcover, geology_unit = (np.array(w, object) for w in words)
    return Store(
        version=rel.version, grid={**rel.grid, "runs": runs(np.array(pos))}, validation=rel.validation, sources=sources, pos=np.array(pos),
        static={k: v[0] for k, v in grids.items() if k not in YEARLY and k != "rain_event"},
        yearly={k: grids[k] for k in YEARLY}, rain_event=grids["rain_event"],
        place=place, municipality=municipality, landcover=landcover, geology_unit=geology_unit,
    )


_store: Store | None = None
_guard = threading.Lock()


def get_store() -> Store:
    global _store
    with _guard:
        if _store is None:
            _store = load_store()
            for h in HAZARDS:
                _store.history(h)
        return _store
