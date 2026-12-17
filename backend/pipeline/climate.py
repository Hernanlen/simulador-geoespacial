"""Clima: lluvia CHIRPS (~5 km), temperatura y evaporación TerraClimate (~4 km) y lluvia diaria ERA5.

La lluvia no sale de TerraClimate porque en La Paz la sobrestima cerca de 80 % frente a la
estación de El Alto: extiende hacia la ciudad la humedad de los Yungas.
"""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
from netCDF4 import Dataset
from rasterio.windows import from_bounds
from scipy.interpolate import RegularGridInterpolator
from shapely.geometry import Point

from .fetch import Client, Source
from .rasters import GDAL_ENV
from .region import Region, fill_nearest

log = logging.getLogger("pipeline")
VARS = ("tmax", "tmin", "pet", "PDSI")
LAPSE = -6.5 / 1000  # °C por metro
DURATIONS = (1, 2, 3, 5, 7, 10, 15, 30)


def _interp(lat: np.ndarray, lon: np.ndarray, field: np.ndarray, glat: np.ndarray, glon: np.ndarray) -> np.ndarray:
    """Interpolación bilineal de (..., lat, lon) a los centros de celda (vectores): devuelve (..., n)."""
    if lat[0] > lat[-1]:
        lat, field = lat[::-1], field[..., ::-1, :]
    moved = np.moveaxis(field, (-2, -1), (0, 1))
    f = RegularGridInterpolator((lat, lon), moved, bounds_error=False, fill_value=None)
    out = f(np.stack([glat, glon], axis=-1))
    return np.moveaxis(out, 0, -1).astype("f4")


def terraclimate(region: Region) -> dict[int, dict[str, np.ndarray]]:
    """Campos mensuales nativos por año: {año: {var: (12, lat, lon), lat, lon}}."""
    y0 = min(region.cfg["climatology"][0], region.years[0])
    years = range(y0, region.years[-1] + 1)
    w, s, e, n = region.padded_bbox(0.1)
    folder = region.raw / "terraclimate"
    client = Client()

    def one(job):
        var, y = job
        url = f"https://thredds.northwestknowledge.net/thredds/ncss/grid/TERRACLIMATE_ALL/data/TerraClimate_{var}_{y}.nc"
        params = dict(var=var, north=n, south=s, west=w, east=e, horizStride=1, accept="netcdf",
                      time_start=f"{y}-01-01T00:00:00Z", time_end=f"{y}-12-01T00:00:00Z")
        return client.cached(folder / f"{var}_{y}.nc", "GET", url, params=params)

    with ThreadPoolExecutor(6) as ex:
        files = list(ex.map(one, [(v, y) for v in VARS for y in years]))
    out = {}
    for y in years:
        rec = {}
        for v in VARS:
            with Dataset(folder / f"{v}_{y}.nc") as ds:
                a = np.ma.filled(ds[v][:].astype("f8"), np.nan)
                if a.shape[0] != 12:
                    raise RuntimeError(f"TerraClimate {v} {y}: {a.shape[0]} meses")
                rec[v] = np.stack([fill_nearest(m) for m in a])
                rec["lat"], rec["lon"] = np.asarray(ds["lat"][:]), np.asarray(ds["lon"][:])
        out[y] = rec
    Source(
        "terraclimate", "TerraClimate", "University of Idaho / Climatology Lab",
        "https://www.climatologylab.org/terraclimate.html", "CC0 1.0", str(years[-1]), "~4 km, mensual",
        f"{years[0]}-{years[-1]}",
        "Temperatura, evapotranspiración y PDSI. Ajuste por altitud con gradiente de -6,5 °C/km.",
    ).save(region.raw, *files)
    return out


def chirps(region: Region) -> tuple[dict[str, dict[int, np.ndarray]], np.ndarray, np.ndarray]:
    """Lluvia anual y de diciembre-marzo por año, en la malla original de CHIRPS."""
    root = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0"
    y0, y1 = min(region.cfg["climatology"][0], region.years[0]), region.years[-1]
    folder = region.raw / "chirps"
    folder.mkdir(exist_ok=True)
    bounds = region.padded_bbox(0.1)

    def one(job):
        kind, y = job
        dest = folder / f"{kind}_{y}.npz"
        if not dest.exists():
            # El acumulado diciembre-marzo lleva en el nombre el año en que empieza.
            url = (f"{root}/annual/latam/tifs/chirps-v3.0.{y}.tif" if kind == "year"
                   else f"{root}/4-monthly/global/tifs/chirps-v3.0.{y - 1}.12010203.tif")
            with rasterio.Env(**GDAL_ENV), rasterio.open(url) as src:
                win = from_bounds(*bounds, src.transform).round_offsets().round_lengths()
                a, tr = src.read(1, window=win).astype("f8"), src.window_transform(win)
            a = np.where(a < 0, np.nan, a)
            if (missing := np.isnan(a).mean()) > 0.15:
                raise RuntimeError(f"CHIRPS {kind} {y}: {missing:.0%} de píxeles sin dato")
            a = fill_nearest(a)  # CHIRPS no cubre el interior del lago
            lon = tr.c + (np.arange(a.shape[1]) + 0.5) * tr.a
            lat = tr.f + (np.arange(a.shape[0]) + 0.5) * tr.e
            np.savez(dest, a=a, lat=lat, lon=lon)
            log.info("  CHIRPS %s %d", kind, y)
        return kind, y, dest

    out: dict[str, dict[int, np.ndarray]] = {"year": {}, "wet": {}}
    files, lat, lon = [], None, None
    with ThreadPoolExecutor(2) as ex:  # el servidor limita la velocidad
        for kind, y, dest in ex.map(one, [(k, y) for k in out for y in range(y0, y1 + 1)]):
            with np.load(dest) as z:
                out[kind][y], lat, lon = z["a"], z["lat"], z["lon"]
            files.append(dest)
    Source(
        "chirps", "CHIRPS v3.0", "Climate Hazards Center, UC Santa Barbara", "https://www.chc.ucsb.edu/data/chirps3",
        "CC BY 4.0", "3.0", "~5 km", f"{y0}-{y1}",
        "Lluvia anual y de diciembre a marzo. Frente a la estación El Alto (NOAA GHCN BLM00085201) el error medio es "
        "12 % en los cuatro años comparables (1981, 1988, 1991 y 1997).",
    ).save(region.raw, *files)
    return out, lat, lon


def _coarse_elevation(lat, lon, glat, glon, elevation) -> np.ndarray:
    """Altitud media del DEM dentro de cada píxel de TerraClimate."""
    i, j = (np.abs(g[:, None] - axis).argmin(-1) for g, axis in ((glat, lat), (glon, lon)))
    at, size = i * len(lon) + j, len(lat) * len(lon)
    count = np.bincount(at, minlength=size)
    with np.errstate(invalid="ignore"):
        z = np.bincount(at, weights=elevation, minlength=size) / np.where(count, count, np.nan)
    # Píxeles del borde sin celdas debajo: se completan con el vecino más cercano.
    return fill_nearest(z.reshape(len(lat), len(lon)))


def climate_by_year(region: Region, glon: np.ndarray, glat: np.ndarray, elevation: np.ndarray) -> dict[str, np.ndarray]:
    """Variables anuales por celda (n_años, n) y su climatología."""
    tc = terraclimate(region)
    rec0 = next(iter(tc.values()))
    lat, lon = rec0["lat"], rec0["lon"]
    # La diferencia entre la altitud real y la que "ve" TerraClimate corrige la temperatura.
    rain, rlat, rlon = chirps(region)
    dz = elevation - _interp(lat, lon, _coarse_elevation(lat, lon, glat, glon, elevation), glat, glon)

    def annual(y: int) -> dict[str, np.ndarray]:
        a = tc[y]
        native = {
            "pet_year": a["pet"].sum(0),
            "tmax_hot": np.sort(a["tmax"], axis=0)[-3:].mean(0),  # tres meses más cálidos
            "tmean": ((a["tmax"] + a["tmin"]) / 2).mean(0),
            "pdsi": a["PDSI"].mean(0),
        }
        out = {k: _interp(lat, lon, v, glat, glon) for k, v in native.items()}
        for k in ("tmax_hot", "tmean"):
            out[k] = out[k] + LAPSE * dz
        out["ppt_year"] = _interp(rlat, rlon, rain["year"][y], glat, glon)
        out["ppt_wet"] = _interp(rlat, rlon, rain["wet"][y], glat, glon)
        return out

    c0, c1 = region.cfg["climatology"]
    keep: dict[str, list] = {}
    normal: dict[str, np.ndarray] = {}
    for y in range(min(c0, region.years[0]), region.years[-1] + 1):
        for k, v in annual(y).items():
            if y in region.years:
                keep.setdefault(k, []).append(v)
            if c0 <= y <= c1:
                normal[k] = normal.get(k, 0) + v.astype("f8") / (c1 - c0 + 1)
    return {**{k: np.stack(v) for k, v in keep.items()}, **{f"{k}_clim": v for k, v in normal.items()}}


def daily_rain(region: Region, limit) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(latitudes, longitudes, máximos por duración, lluvia anual) de ERA5. `limit` en grados."""
    w, s, e, n = region.bbox
    # Un punto cada medio grado: la malla propia de ERA5 es de 0,25°.
    ny, nx = max(2, round((n - s) / 0.5)), max(2, round((e - w) / 0.5))
    lats, lons = s + (n - s) * (np.arange(ny) + 0.5) / ny, w + (e - w) * (np.arange(nx) + 0.5) / nx
    near = limit.buffer(0.1)
    todo = [(i, j) for i in range(ny) for j in range(nx) if near.contains(Point(lons[j], lats[i]))]
    y0, y1 = region.years[-1] - 19, region.years[-1]
    client = Client()
    files, maxima, annual = [], np.full((len(DURATIONS), ny, nx), np.nan), np.full((ny, nx), np.nan)
    for m, (i, j) in enumerate(todo):
        dest = region.raw / "openmeteo" / f"era5_{i}_{j}_{y0}_{y1}.json"
        if not dest.exists():
            client.cached(
                dest, "GET", "https://archive-api.open-meteo.com/v1/archive", wait=30,
                params=dict(latitude=round(lats[i], 3), longitude=round(lons[j], 3), start_date=f"{y0}-01-01",
                            end_date=f"{y1}-12-31", daily="precipitation_sum", models="era5", timezone="America/La_Paz"),
            )
            log.info("  lluvia diaria punto %d/%d", m + 1, len(todo))
            time.sleep(55)  # Open-Meteo limita por minuto y cuenta el periodo pedido
        files.append(dest)
        d = json.loads(dest.read_text())["daily"]
        p = np.array([np.nan if v is None else v for v in d["precipitation_sum"]], "f8")
        if (missing := np.isnan(p).mean()) > 0.01:
            # Nunca tratar un hueco como «no llovió».
            raise RuntimeError(f"{dest.name}: {missing:.0%} de días sin dato")
        p = np.nan_to_num(p)
        yr = np.array([int(t[:4]) for t in d["time"]])
        annual[i, j] = p.sum() / (y1 - y0 + 1)
        for k, dur in enumerate(DURATIONS):
            acc = np.convolve(p, np.ones(dur))[: len(p)]
            maxima[k, i, j] = np.median([acc[yr == y].max() for y in range(y0, y1 + 1)])
    Source(
        "rain_daily", "ERA5, precipitación diaria", "ECMWF / Copernicus C3S vía Open-Meteo",
        "https://open-meteo.com/en/docs/historical-weather-api", "CC BY 4.0", "ERA5", "~25 km, diaria",
        f"{y0}-{y1}", f"Máximos anuales por duración (mediana) en {len(todo)} puntos, corregidos con el volumen de CHIRPS.",
    ).save(region.raw, *files)
    return lats, lons, np.stack([fill_nearest(m) for m in maxima]), fill_nearest(annual)


def event_rain(region: Region, limit, glon: np.ndarray, glat: np.ndarray, ppt_year_clim: np.ndarray) -> np.ndarray:
    """Lluvia acumulada (mm) de un evento con retorno de 2 años, por duración y celda.

    ERA5 aporta la estructura diaria, pero su malla de 25 km no resuelve los valles. Por eso se
    escala con la razón entre la lluvia anual de CHIRPS (5 km) y la suya.
    """
    lats, lons, maxima, annual = daily_rain(region, limit)
    glon, glat = np.clip(glon, lons[0], lons[-1]), np.clip(glat, lats[0], lats[-1])
    ratio = ppt_year_clim / _interp(lats, lons, annual, glat, glon)
    log.info("  razón CHIRPS/ERA5: %.2f (%.2f-%.2f)", ratio.mean(), ratio.min(), ratio.max())
    return _interp(lats, lons, maxima, glat, glon) * ratio


def soil_moisture(region: Region) -> np.ndarray:
    """Humedad de la zona de raíces (0-1) por año, MERRA-2. Solo para validar el índice de sequía."""
    lon, lat = region.cfg["center"]
    y0, y1 = region.years[0], region.years[-1]
    dest = Client().cached(
        region.raw / "soil_moisture.json", "GET", "https://power.larc.nasa.gov/api/temporal/monthly/point",
        params=dict(parameters="GWETROOT", community="AG", longitude=round(lon, 2), latitude=round(lat, 2),
                    start=y0, end=y1, format="JSON"),
    )
    v = json.loads(dest.read_text())["properties"]["parameter"]["GWETROOT"]
    out = np.array([v.get(f"{y}13", -999) for y in region.years], "f8")  # el mes 13 es la media anual
    Source(
        "soil_moisture", "MERRA-2, humedad del suelo en la zona de raíces", "NASA POWER", "https://power.larc.nasa.gov",
        "Dominio público", "MERRA-2", "~50 km, mensual", f"{y0}-{y1}", "Un punto central. Solo se usa para validar el índice de sequía.",
    ).save(region.raw, dest)
    return np.where(out < 0, np.nan, out)
