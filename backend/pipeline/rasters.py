"""Fuentes ráster: se leen por ventana desde COG remotos, sin bajar el archivo completo."""

from __future__ import annotations

import logging
import time
import warnings
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds

from .fetch import Client, Source
from .region import Grid, Region, block_reduce, fill_nearest

log = logging.getLogger("pipeline")
PC = "https://planetarycomputer.microsoft.com/api"
GDAL_ENV = dict(
    GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
    GDAL_HTTP_MAX_RETRY="8", GDAL_HTTP_RETRY_DELAY="5", GDAL_HTTP_RETRY_CODES="429,500,502,503,504", GDAL_HTTP_TIMEOUT="120",
    VSI_CACHE="TRUE", GDAL_NUM_THREADS="2",
)


def read_to_grid(url: str, grid: Grid, res: float, resampling=Resampling.nearest, nodata=None, pad: int = 0) -> np.ndarray:
    """Lee un COG remoto reproyectado a la rejilla fina, con `pad` píxeles de más en cada borde."""
    transform, (h, w), _ = grid.fine(res)
    transform = transform * transform.translation(-pad, -pad)
    for left in (2, 1, 0):
        try:
            return _read(url, grid, transform, w + 2 * pad, h + 2 * pad, resampling, nodata)
        except rasterio.errors.RasterioError as e:
            if not left:
                raise
            log.warning("  lectura cortada (%s); se repite", type(e).__name__)
            time.sleep(5)


def _read(url: str, grid: Grid, transform, w: int, h: int, resampling, nodata) -> np.ndarray:
    with rasterio.Env(**GDAL_ENV), rasterio.open(url) as src:
        nd = src.nodata if nodata is None else nodata
        with WarpedVRT(
            src, crs=f"EPSG:{grid.epsg}", transform=transform, width=w, height=h,
            resampling=resampling, src_nodata=nd, nodata=nd, dtype=None,
        ) as vrt:
            return vrt.read(1)


def lonlat(grid: Grid) -> tuple[float, float, float, float]:
    """Encuadre del trozo en grados, con un pequeño margen."""
    w, s, e, n = transform_bounds(f"EPSG:{grid.epsg}", "EPSG:4326", *grid.bounds)
    return w - 0.01, s - 0.01, e + 0.01, n + 0.01


def tiles(grid: Grid, step: int) -> list[tuple[int, int]]:
    """Esquinas (lat, lon) suroeste de las teselas de `step` grados que tocan el trozo."""
    w, s, e, n = lonlat(grid)
    lo = lambda v: int(np.floor(v / step) * step)  # noqa: E731
    return [(a, b) for a in range(lo(s), lo(n) + 1, step) for b in range(lo(w), lo(e) + 1, step)]


def by_block(region: Region, limit, name: str, fn: Callable[[Grid], dict[str, np.ndarray]], workers: int = 4) -> dict[str, np.ndarray]:
    """Aplica `fn` a cada trozo y une los resultados por celda. Guarda cada trozo: si se corta, sigue donde iba."""
    folder = region.raw / name
    folder.mkdir(parents=True, exist_ok=True)
    blocks = region.blocks(limit)
    rows = {(r, c): g.rows for r, c, g in blocks}

    def one(job):
        r, c, g = job
        path = folder / f"{r}_{c}.npz"
        if not path.exists():
            out = fn(g)
            tmp = path.with_suffix(".tmp.npz")
            np.savez_compressed(tmp, **out)
            tmp.rename(path)
            log.info("  %s: trozo %d_%d (%d en total)", name, r, c, len(blocks))
        with np.load(path) as z:
            return r, c, {k: z[k] for k in z.files}

    full: dict[str, np.ndarray] = {}
    with ThreadPoolExecutor(workers) as ex:
        for r, c, part in ex.map(one, blocks):
            for k, a in part.items():
                f = a.shape[-2] // rows[r, c]  # píxeles por celda: 1 en casi todo
                if k not in full:
                    full[k] = np.full((*a.shape[:-2], region.grid.rows * f, region.grid.cols * f), np.nan, "f4")
                full[k][..., r * f: r * f + a.shape[-2], c * f: c * f + a.shape[-1]] = a
    return full


def files(region: Region, name: str) -> list[Path]:
    return [f for f in sorted((region.raw / name).glob("*.npz")) if ".tmp" not in f.name]


def cached_npz(region: Region, name: str, build) -> dict[str, np.ndarray]:
    path = region.raw / f"{name}.npz"
    if not path.exists():
        log.info("descargando %s", name)
        np.savez_compressed(path.with_suffix(".tmp.npz"), **build())
        path.with_suffix(".tmp.npz").rename(path)
    with np.load(path) as z:
        return {k: z[k] for k in z.files}


# --------------------------------------------------------------------------- relieve
def dem_block(grid: Grid) -> np.ndarray:
    """Elevación a 25 m con un píxel de margen, para que la pendiente no tenga costuras entre trozos."""
    out = None
    for lat, lon in tiles(grid, 1):
        tile = f"Copernicus_DSM_COG_10_{'S' if lat < 0 else 'N'}{abs(lat):02d}_00_{'W' if lon < 0 else 'E'}{abs(lon):03d}_00_DEM"
        a = read_to_grid(f"https://copernicus-dem-30m.s3.amazonaws.com/{tile}/{tile}.tif", grid, 25, Resampling.bilinear,
                         nodata=-9999, pad=1).astype("f4")
        a[a == -9999] = np.nan
        out = a if out is None else np.where(np.isnan(out), a, out)
    if np.isnan(out).mean() > 0.001:
        raise RuntimeError("El DEM tiene huecos")
    return fill_nearest(out)


def terrain(region: Region, limit, name: str, soil: Callable[[Grid, np.ndarray], dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
    """Elevación, pendiente y resistencia por celda. `soil` recibe la tangente de la pendiente a 25 m."""
    def one(g: Grid) -> dict[str, np.ndarray]:
        z = dem_block(g)
        gy, gx = np.gradient(z, 25.0)
        tan = np.hypot(gx, gy)[1:-1, 1:-1]
        slope = np.degrees(np.arctan(tan))
        _, _, k = g.fine(25)
        return {"elevation": block_reduce(z[1:-1, 1:-1], k).astype("f4"), "slope": block_reduce(slope, k).astype("f4"),
                "slope100": block_reduce(slope, 4).astype("f2"), **soil(g, tan)}

    out = by_block(region, limit, name, one, workers=3)
    Source(
        "dem", "Copernicus DEM GLO-30", "ESA / Copernicus (AWS Open Data)",
        "https://registry.opendata.aws/copernicus-dem/", "Copernicus DEM License (uso libre con atribución)",
        "GLO-30 2021", "30 m", "2011-2015", "Elevación y pendiente a 25 m, agregadas por celda.",
    ).save(region.raw, *files(region, name))
    return out


# --------------------------------------------------------------------- cobertura del suelo
WC_CLASSES = {10: "tree", 20: "shrub", 30: "grass", 40: "crop", 50: "built", 60: "bare",
              70: "snow", 80: "water", 90: "wetland", 100: "moss"}


def worldcover(region: Region, limit) -> dict[str, np.ndarray]:
    def one(g: Grid) -> dict[str, np.ndarray]:
        out, (_, _, k) = None, g.fine(25)
        for lat, lon in tiles(g, 3):
            tile = f"{'S' if lat < 0 else 'N'}{abs(lat):02d}{'W' if lon < 0 else 'E'}{abs(lon):03d}"
            a = read_to_grid("https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                             f"ESA_WorldCover_10m_2021_v200_{tile}_Map.tif", g, 25, nodata=0)
            out = a if out is None else np.where(out == 0, a, out)
        return {f"lc_{name}": block_reduce((out == code).astype("f4"), k) for code, name in WC_CLASSES.items()}

    out = by_block(region, limit, "worldcover", one)
    Source(
        "worldcover", "ESA WorldCover 2021 v200", "ESA / VITO (AWS Open Data)",
        "https://esa-worldcover.org", "CC BY 4.0", "v200", "10 m", "2021",
        "Fracción de cada clase de cobertura por celda.",
    ).save(region.raw, *files(region, "worldcover"))
    return out


# ------------------------------------------------------------------------- superficie urbana
def _pc_search(client: Client, **body) -> list[dict]:
    return client.request("POST", f"{PC}/stac/v1/search", json=body).json()["features"]


class _Signer:
    """Firma anónima de Planetary Computer, una por contenedor. Caduca a la hora: se renueva antes."""

    def __init__(self, client: Client) -> None:
        self.client, self.query, self.lock = client, {}, Lock()

    def __call__(self, href: str) -> str:
        container = "/".join(href.split("/")[:4])
        with self.lock:
            signed_at, query = self.query.get(container, (0, ""))
            if time.time() - signed_at > 1500:
                signed = self.client.request("GET", f"{PC}/sas/v1/sign", params={"href": href}).json()["href"]
                signed_at, query = self.query[container] = (time.time(), signed.split("?", 1)[1])
        return f"{href}?{query}"


def built(region: Region, limit) -> np.ndarray:
    """Fracción construida por año (n_años, filas, cols).

    1985-2015 WSF Evolution; 2019 WSF 2019; 2016-2018 interpolado; desde 2020 se suma el
    incremento observado por IO-LULC, que llega a 2023. Después se mantiene el último valor.
    """
    base = "https://download.geoservice.dlr.de"
    client = Client()
    sign = _Signer(client)
    early = [y for y in region.years if y <= 2015]
    items: list[dict] = []
    if len(files(region, "built")) < len(region.blocks(limit)):
        items = [f for f in _pc_search(client, collections=["io-lulc-annual-v02"], bbox=region.bbox, limit=200)
                 if int(f["properties"]["start_datetime"][:4]) >= 2019]

        # Teselas de 1 a 3 MB guardadas en tiras: se bajan enteras, porque leerlas por partes son miles de peticiones.
        for lat, lon in sorted({t for _, _, g in region.blocks(limit) for t in tiles(g, 2)}):
            for name in ("WSF_EVO/files/WSFevolution_v1_{0}/WSFevolution_v1_{0}.tif", "WSF2019/files/WSF2019_v1_{0}.tif"):
                path = name.format(f"{lon}_{lat}")
                client.cached(region.raw / "wsf" / path.rsplit("/", 1)[1], "GET", f"{base}/{path}")

    def one(g: Grid) -> dict[str, np.ndarray]:
        evo = w19 = 0
        _, _, k = g.fine(25)
        wsf = region.raw / "wsf"
        for lat, lon in tiles(g, 2):
            evo = np.maximum(evo, read_to_grid(str(wsf / f"WSFevolution_v1_{lon}_{lat}.tif"), g, 25, nodata=0))
            w19 = np.maximum(w19, read_to_grid(str(wsf / f"WSF2019_v1_{lon}_{lat}.tif"), g, 25, nodata=0))
        io: dict[str, np.ndarray] = {}
        w, s, e, n = lonlat(g)
        for f in items:
            a, b, c, d = f["bbox"]
            if a < e and c > w and b < n and d > s:
                key = f"io{f['properties']['start_datetime'][:4]}"
                v = read_to_grid(sign(f["assets"]["data"]["href"]), g, 25, nodata=0) == 7
                io[key] = io[key] | v if key in io else v
        share = lambda m: block_reduce(m.astype("f4"), k)  # noqa: E731
        return {"early": np.stack([share((evo > 0) & (evo <= y)) for y in early]), "w19": share(w19 == 255),
                **{key: share(v) for key, v in io.items()}}

    z = {k: np.nan_to_num(v) for k, v in by_block(region, limit, "built", one).items()}
    io = {int(k[2:]): v for k, v in z.items() if k.startswith("io")}
    f15 = z["early"][-1]
    # La mancha urbana no se contrae: evita saltos falsos entre productos distintos.
    f19 = np.maximum(z["w19"], f15)
    layers = []
    for y in region.years:
        if y <= 2015:
            a = z["early"][early.index(y)]
        elif y < 2019:
            a = f15 + (f19 - f15) * (y - 2015) / 4
        else:
            a = np.clip(f19 + np.maximum(io[min(y, max(io))] - io[2019], 0), 0, 1)
        layers.append(a)
    Source(
        "built", "World Settlement Footprint (Evolution + 2019) e IO-LULC anual",
        "DLR; Impact Observatory / Esri (Planetary Computer)", "https://geoservice.dlr.de/web/datasets/wsf_evo",
        "CC BY 4.0", "WSF-Evo v1, WSF2019 v1, IO-LULC v02", "10-30 m", "2001-2023",
        "2016-2018 interpolado; 2020-2023 por incremento de IO-LULC; 2024-2025 se mantiene 2023.",
    ).save(region.raw, *files(region, "built"))
    return np.maximum.accumulate(np.stack(layers), axis=0)


# ------------------------------------------------------------------------------- población
def population(region: Region) -> np.ndarray:
    """Habitantes por celda. Suma píxel a píxel para conservar el total."""
    g = region.grid
    root = "https://dataforgood-fb-data.s3.amazonaws.com/hrsl-cogs/hrsl_general"

    def build():
        from pyproj import Transformer
        from rasterio.windows import Window, from_bounds

        to_utm = Transformer.from_crs(4326, g.epsg, always_xy=True)
        pop = np.zeros((g.rows, g.cols))
        with rasterio.Env(**{**GDAL_ENV, "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.vrt"}):
            with rasterio.open(f"/vsicurl/{root}/hrsl_general-latest.vrt") as src:
                win = from_bounds(*region.padded_bbox(0.02), src.transform).round_offsets().round_lengths()
                for top in range(0, int(win.height), 2048):  # por franjas: entero no cabe en memoria
                    part = Window(win.col_off, win.row_off + top, win.width, min(2048, win.height - top))
                    a = src.read(1, window=part)
                    r, c = np.nonzero(np.isfinite(a) & (a > 0))
                    lon, lat = src.window_transform(part) * (c + 0.5, r + 0.5)
                    x, y = to_utm.transform(lon, lat)
                    col, row = np.floor((x - g.x0) / g.cell).astype(int), np.floor((g.y1 - y) / g.cell).astype(int)
                    ok = (row >= 0) & (row < g.rows) & (col >= 0) & (col < g.cols)
                    np.add.at(pop, (row[ok], col[ok]), a[r[ok], c[ok]].astype("f8"))
        return {"pop": pop}

    pop = cached_npz(region, "population", build)["pop"]
    Source(
        "population", "High Resolution Settlement Layer", "Meta / CIESIN, Columbia University (AWS Open Data)",
        "https://registry.opendata.aws/dataforgood-fb-hrsl/", "CC BY 4.0", "v1.5", "30 m", "2020 (aprox.)",
        "Estimación modelada, no es un censo.",
    ).save(region.raw, region.raw / "population.npz")
    return pop


# ------------------------------------------------------------------------------ vegetación
def ndvi(region: Region) -> np.ndarray:
    """NDVI de la temporada verde (febrero-abril) por año, MODIS Terra 250 m."""
    res = 250.0
    _, _, k = region.grid.fine(res)

    def build():
        client = Client()
        sign = _Signer(client)

        def one(year: int) -> tuple[str, np.ndarray]:
            return f"y{year}", cached_npz(region, f"ndvi_{year}", lambda: {"v": season(year)})["v"]

        def season(year: int) -> np.ndarray:
            feats = _pc_search(
                client, collections=["modis-13Q1-061"], bbox=region.bbox, limit=100,
                datetime=f"{year}-02-01/{year}-04-30",
            )
            stack = []
            for f in feats:
                if not f["id"].startswith("MOD13Q1"):
                    continue
                assets = f["assets"]
                v = read_to_grid(sign(assets["250m_16_days_NDVI"]["href"]), region.grid, res, nodata=-3000).astype("f4")
                q = read_to_grid(sign(assets["250m_16_days_pixel_reliability"]["href"]), region.grid, res)
                stack.append(np.where((v > -2000) & np.isin(q, (0, 1)), v * 1e-4, np.nan).astype("f4"))
            log.info("  NDVI %d: %d compuestos", year, len(stack))
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                return block_reduce(np.nanmedian(np.stack(stack), axis=0), k).astype("f4")

        with ThreadPoolExecutor(4) as ex:
            return dict(ex.map(one, region.years))

    z = cached_npz(region, "ndvi", build)
    out = np.stack([z[f"y{y}"] for y in region.years])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        # Sin observación válida (nubes o nieve): mediana de la celda en los demás años.
        out = np.where(np.isnan(out), np.nanmedian(out, axis=0), out)
    Source(
        "ndvi", "MODIS MOD13Q1 v6.1 NDVI", "NASA LP DAAC (Planetary Computer)",
        "https://lpdaac.usgs.gov/products/mod13q1v061/", "Dominio público", "6.1", "250 m",
        f"{region.years[0]}-{region.years[-1]}", "Mediana febrero-abril con filtro de confiabilidad del píxel.",
    ).save(region.raw, region.raw / "ndvi.npz")
    return np.where(np.isnan(out), 0.0, out)


# ------------------------------------------------- temperatura superficial (solo validación)
def surface_temperature(region: Region) -> dict[str, np.ndarray]:
    """Media de LST diurna (~13:30) y nocturna (~1:30) de MODIS Aqua, 1 km. No alimenta el modelo.

    La isla de calor urbana se mide de noche: de día, el suelo seco del altiplano se calienta
    más que la ciudad.
    """
    def build():
        client = Client()
        sign = _Signer(client)
        feats = [
            f for y in (2023, 2024, 2025)
            for f in _pc_search(client, collections=["modis-11A2-061"], bbox=region.bbox, limit=100,
                                datetime=f"{y}-09-01/{y}-11-30")
            if f["id"].startswith("MYD11A2")
        ]
        g, out = region.grid, {}
        for key, asset in (("night", "LST_Night_1km"), ("day", "LST_Day_1km")):
            total, count = np.zeros((g.rows, g.cols)), np.zeros((g.rows, g.cols))
            read = lambda f: read_to_grid(sign(f["assets"][asset]["href"]), g, g.cell, Resampling.bilinear, nodata=0)  # noqa: B023, E731
            with ThreadPoolExecutor(4) as ex:
                for a in ex.map(read, feats):
                    total += np.where(a > 0, a * 0.02 - 273.15, 0)
                    count += a > 0
            out[key] = np.where(count > 0, total / np.maximum(count, 1), np.nan).astype("f4")
        return {**out, "n": np.array(len(feats))}

    z = cached_npz(region, "lst", build)
    Source(
        "lst", "MODIS MYD11A2 v6.1 (temperatura superficial)", "NASA LP DAAC (Planetary Computer)",
        "https://lpdaac.usgs.gov/products/myd11a2v061/", "Dominio público", "6.1", "1 km", "2023-2025",
        f"Media sep-nov de {int(z['n'])} compuestos, de día y de noche. Solo se usa para validar el índice de calor.",
    ).save(region.raw, region.raw / "lst.npz")
    return z
