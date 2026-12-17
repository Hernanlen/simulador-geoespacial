"""Región de estudio y rejilla regular en UTM sobre la que trabaja todo el sistema."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
import yaml
from pyproj import Transformer
from rasterio.transform import Affine, from_origin
from scipy.ndimage import distance_transform_edt
from shapely import box

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("GEO_DATA_DIR", ROOT / "data"))


@dataclass(frozen=True)
class Grid:
    """Rejilla de celdas cuadradas. La fila 0 es la del norte."""

    epsg: int
    x0: float
    y1: float
    cell: float
    rows: int
    cols: int

    @property
    def n(self) -> int:
        return self.rows * self.cols

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y1 - self.rows * self.cell, self.x0 + self.cols * self.cell, self.y1)

    def window(self, r: int, c: int, rows: int, cols: int) -> Grid:
        """Recorte alineado a las mismas celdas."""
        rows, cols = min(rows, self.rows - r), min(cols, self.cols - c)
        return Grid(self.epsg, self.x0 + c * self.cell, self.y1 - r * self.cell, self.cell, rows, cols)

    def fine(self, res: float) -> tuple[Affine, tuple[int, int], int]:
        """Rejilla fina alineada: cada celda contiene exactamente k x k píxeles."""
        k = round(self.cell / res)
        if abs(k * res - self.cell) > 1e-6:
            raise ValueError(f"{res} m no divide a la celda de {self.cell} m")
        return from_origin(self.x0, self.y1, res, res), (self.rows * k, self.cols * k), k

    def centers(self) -> tuple[np.ndarray, np.ndarray]:
        xs = self.x0 + (np.arange(self.cols) + 0.5) * self.cell
        ys = self.y1 - (np.arange(self.rows) + 0.5) * self.cell
        xx, yy = np.meshgrid(xs, ys)
        return xx, yy

    def centers_lonlat(self) -> tuple[np.ndarray, np.ndarray]:
        t = Transformer.from_crs(self.epsg, 4326, always_xy=True)
        return t.transform(*self.centers())


def fill_nearest(a: np.ndarray) -> np.ndarray:
    """Completa los huecos (NaN) con el valor válido más cercano. Para píxeles de lago sin dato."""
    bad = np.isnan(a)
    if not bad.any():
        return a
    idx = distance_transform_edt(bad, return_distances=False, return_indices=True)
    return a[tuple(idx)]


def block_reduce(a: np.ndarray, k: int, fn=np.nanmean) -> np.ndarray:
    """Agrega una matriz fina (filas*k, cols*k) a la rejilla de celdas."""
    r, c = a.shape[0] // k, a.shape[1] // k
    blocks = a.reshape(r, k, c, k).transpose(0, 2, 1, 3).reshape(r, c, k * k)
    return fn(blocks, axis=2)


@dataclass(frozen=True)
class Region:
    cfg: dict

    @classmethod
    def load(cls, region_id: str | None = None) -> Region:
        region_id = region_id or os.environ.get("REGION", "la_paz")
        return cls(yaml.safe_load((ROOT / "regions" / f"{region_id}.yaml").read_text("utf-8")))

    @property
    def id(self) -> str:
        return self.cfg["id"]

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return tuple(self.cfg["bbox"])

    @property
    def years(self) -> range:
        a, b = self.cfg["years"]
        return range(a, b + 1)

    @property
    def raw(self) -> Path:
        # La caché depende del encuadre: si cambia, los recortes anteriores no sirven.
        tag = "_".join(f"{abs(v):.2f}" for v in self.bbox)
        p = DATA / "raw" / f"{self.id}_{tag}"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def processed(self) -> Path:
        p = DATA / "processed" / self.id
        p.mkdir(parents=True, exist_ok=True)
        return p

    @cached_property
    def grid(self) -> Grid:
        w, s, e, n = self.bbox
        cell = float(self.cfg["cell_size_m"])
        t = Transformer.from_crs(4326, self.cfg["epsg"], always_xy=True)
        x, y = t.transform([w, e, w, e], [s, s, n, n])
        x0, x1 = np.floor(min(x) / cell) * cell, np.ceil(max(x) / cell) * cell
        y0, y1 = np.floor(min(y) / cell) * cell, np.ceil(max(y) / cell) * cell
        return Grid(
            epsg=self.cfg["epsg"], x0=float(x0), y1=float(y1), cell=cell,
            rows=round((y1 - y0) / cell), cols=round((x1 - x0) / cell),
        )

    def blocks(self, limit, size: int = 160, margin: float = 20_000) -> list[tuple[int, int, Grid]]:
        """Trozos de la rejilla que tocan el límite (en UTM). Los píxeles de 25 m de toda la región no caben en memoria."""
        near, g = limit.buffer(margin), self.grid
        out = [(r, c, g.window(r, c, size, size)) for r in range(0, g.rows, size) for c in range(0, g.cols, size)]
        return [(r, c, w) for r, c, w in out if near.intersects(box(*w.bounds))]

    def padded_bbox(self, pad: float) -> tuple[float, float, float, float]:
        w, s, e, n = self.bbox
        return (w - pad, s - pad, e + pad, n + pad)
