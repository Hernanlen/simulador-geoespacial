"""Construye la rejilla de datos, la valida y la carga en PostGIS.

Uso:  python -m pipeline.build [--solo-validar]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import time
import unicodedata

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt
from scipy.stats import rankdata, spearmanr

from app.db import SCHEMA, engine
from app.engine.model import Cells, Levers, index, priority, simulate_state

from . import climate, rasters, vectors
from .region import Grid, Region, block_reduce

log = logging.getLogger("pipeline")
LC_NAMES = {"tree": "Bosque", "shrub": "Matorral", "grass": "Pastizal", "crop": "Cultivo", "built": "Urbano",
            "bare": "Suelo desnudo", "snow": "Nieve o hielo", "water": "Agua", "wetland": "Humedal", "moss": "Musgo"}
YEARLY = ("ndvi", "built", "ppt_year", "ppt_wet", "pet_year", "tmax_hot", "tmean")


def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()


def title(s: str) -> str:
    small = {"de", "del", "la", "las", "el", "los", "y"}
    words = s.strip().lower().split()
    return " ".join(w if w in small and i else w.capitalize() for i, w in enumerate(words))


# ------------------------------------------------------------------------------- geología
class Soil:
    """Resistencia del terreno, calculada a 25 m a partir de la geología donde existe.

    `stress_blind` ignora los depósitos de deslizamientos ya cartografiados: permite validar
    contra ellos sin que el modelo conozca la respuesta.
    """

    def __init__(self, region: Region, muni: dict[str, gpd.GeoDataFrame]) -> None:
        cfg = region.cfg["geology_friction"]
        self.default = float(cfg["default"])
        self.gdf = muni.get("geology")
        self.names: list[str] = []
        if self.gdf is not None:
            self.units = self.gdf["unidad"].fillna("").map(str.strip)
            self.names = sorted(self.units.unique())
        rules = [next((r for r in cfg["rules"] if fold(r["match"]) in fold(n)), {"deg": self.default}) for n in self.names]
        self.deg = np.array([self.default, *(float(r["deg"]) for r in rules)])
        self.deposit = np.array([False, *(bool(r.get("deposit")) for r in rules)])
        self.sliding = np.array([False, *(fold(n) == "deslizamiento activo" for n in self.names)])
        # Si cambian las reglas o la geología, los trozos guardados dejan de servir.
        self.tag = hashlib.sha256(json.dumps([cfg, self.names], ensure_ascii=False).encode()).hexdigest()[:6]

    def __call__(self, g: Grid, tan: np.ndarray) -> dict[str, np.ndarray]:
        transform, shp, k = g.fine(25)
        stress = lambda deg: block_reduce(tan / np.tan(np.radians(deg)), k).astype("f4")  # noqa: E731
        flat = lambda v: np.full((g.rows, g.cols), v, "f4")  # noqa: E731
        inside = [] if self.gdf is None else self.gdf.sindex.query(shapely.box(*g.bounds))
        if not len(inside):
            plain = stress(self.default)
            return {"stress": plain, "stress_blind": plain, "friction": flat(self.default), "unit": flat(0), "sliding": flat(np.nan)}
        code = {n: i + 1 for i, n in enumerate(self.names)}
        uni = rasterize(zip(self.gdf.geometry, self.units.map(code)), out_shape=shp, transform=transform, fill=0, dtype="i4")
        deg, deposit = self.deg[uni], self.deposit[uni]
        # Bajo un depósito oculto se supone el material vecino más cercano que sí se conoce.
        nearest = distance_transform_edt(deposit | (uni == 0), return_distances=False, return_indices=True)
        blind = np.where(deposit, deg[tuple(nearest)], deg)
        dominant = block_reduce(uni, k, lambda a, axis: np.apply_along_axis(lambda v: np.bincount(v).argmax(), axis, a))
        covered = block_reduce((uni > 0).astype("f4"), k) > 0.5
        return {"stress": stress(deg), "stress_blind": stress(blind), "friction": block_reduce(deg, k).astype("f4"), "unit": dominant.astype("f4"),
                "sliding": np.where(covered, block_reduce(self.sliding[uni].astype("f4"), k), np.nan).astype("f4")}


def share_above(region: Region, gdf: gpd.GeoDataFrame | None, low: int, high: int, cut: int) -> np.ndarray:
    """Fracción de la celda cuyo `gridcode` es >= cut (NaN donde el mapa no cubre la celda)."""
    g = region.grid
    out = np.full((g.rows, g.cols), np.nan)
    if gdf is None:
        return out
    x0, y0, x1, y1 = gdf.total_bounds
    r0, c0 = max(int((g.y1 - y1) // g.cell), 0), max(int((x0 - g.x0) // g.cell), 0)
    w = g.window(r0, c0, int((g.y1 - y0) // g.cell) + 1 - r0, int((x1 - g.x0) // g.cell) + 1 - c0)
    transform, shp, k = w.fine(25)
    r = rasterize(zip(gdf.geometry, gdf["gridcode"].astype(int)), out_shape=shp, transform=transform, fill=0, dtype="i4")
    valid = block_reduce(((r >= low) & (r <= high)).astype("f4"), k)
    out[r0: r0 + w.rows, c0: c0 + w.cols] = np.where(
        valid > 0.5, block_reduce(((r >= cut) & (r <= high)).astype("f4"), k) / np.maximum(valid, 1e-6), np.nan)
    return out


# -------------------------------------------------------------------------------- nombres
def gazetteer(region: Region, limit, osm: dict, muni: dict, towns: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Lugares que el usuario puede nombrar al describir un escenario."""
    epsg = region.grid.epsg
    rows = [(m.name, m.kind, m.geometry) for m in towns.itertuples()]
    if "zones" in muni:
        rows += [(title(z.GDBSNOMB), "zona", z.geometry) for z in muni["zones"].itertuples()]
    if "macrodistricts" in muni:
        rows += [(title(z.macro_vige), "macrodistrito", z.geometry) for z in muni["macrodistricts"].itertuples()]
    if "districts_el_alto" in muni:
        rows += [(f"Distrito {z.distrito} El Alto", "distrito", z.geometry) for z in muni["districts_el_alto"].itertuples()]
    known = {fold(r[0]) for r in rows}
    radius = {"neighbourhood": 600, "quarter": 900, "suburb": 1200, "village": 1200, "town": 2000, "hamlet": 700, "city": 4000}
    spots = osm["places"].to_crs(epsg)
    for p in spots[spots.within(limit)].itertuples():
        if fold(p.name) not in known:
            rows.append((p.name, "lugar", p.geometry.buffer(radius[p.kind])))
    return gpd.GeoDataFrame(rows, columns=["name", "kind", "geometry"], geometry="geometry", crs=epsg)


def name_cells(x: np.ndarray, y: np.ndarray, places: gpd.GeoDataFrame, osm: dict, towns: gpd.GeoDataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Nombre del lugar y del municipio de cada celda."""
    points = gpd.GeoDataFrame(geometry=gpd.points_from_xy(x, y), crs=places.crs)

    def inside(sel: gpd.GeoDataFrame) -> np.ndarray:
        if sel.empty:
            return np.full(len(points), None, object)
        j = gpd.sjoin(points, sel[["name", "geometry"]], predicate="within", how="left")
        v = j[~j.index.duplicated()]["name"].reindex(points.index).to_numpy(object)
        return np.where(pd.isna(v), None, v)

    zone, district = (inside(places[places["kind"] == k]) for k in ("zona", "distrito"))
    muni = inside(towns[towns["kind"] == "municipio"])
    near = gpd.sjoin_nearest(points, osm["places"].to_crs(places.crs)[["name", "geometry"]], distance_col="d")
    near = near[~near.index.duplicated()].reindex(points.index)
    n, d = near["name"].to_numpy(object), near["d"].to_numpy()
    names = [z if z else a if m <= 900 else q if q else f"A {m / 1000:.0f} km de {a}" for z, a, m, q in zip(zone, n, d, district)]
    return np.array(names, object), np.where(muni == None, "Sin municipio", muni)  # noqa: E711


# ----------------------------------------------------------------------------- validación
def auc(score: np.ndarray, positive: np.ndarray) -> float:
    """Probabilidad de que una celda positiva puntúe más que una negativa (0,5 = azar)."""
    r = rankdata(score)
    n1, n0 = positive.sum(), (~positive).sum()
    return float((r[positive].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def block_interval(stat, pos: np.ndarray, cols: int, ok: np.ndarray, draws: int = 400) -> list[float]:
    """Intervalo del 90 % remuestreando bloques de 4 km, porque las celdas vecinas no son independientes."""
    r, c = np.divmod(pos, cols)
    block, chosen = (r // 8) * 1000 + c // 8, np.flatnonzero(ok)
    chosen = chosen[np.argsort(block[chosen], kind="stable")]
    groups = np.split(chosen, np.flatnonzero(np.diff(block[chosen])) + 1)
    rng, out = np.random.default_rng(0), []
    for _ in range(draws):
        v = stat(np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))]))
        if np.isfinite(v):
            out.append(v)
    return [float(x) for x in np.percentile(out, [5, 95])]


def make_cells(static: dict, yearly: dict, i: int, grid: Grid, pos: np.ndarray) -> Cells:
    f = lambda a: np.asarray(a, "f8")  # noqa: E731
    return Cells(
        rows=grid.rows, cols=grid.cols, pos=pos,
        **{k: f(static[k]) for k in ("slope", "elevation", "stress", "water", "wetland", "ppt_wet_clim",
                                     "population", "hospital_min")},
        rain_event=f(static["rain_event"]),
        **{k: f(yearly[k][i]) for k in YEARLY},
    )


def validate(region: Region, pos: np.ndarray, lon: np.ndarray, lat: np.ndarray, static: dict, yearly: dict, checks: dict) -> list[dict]:
    """Compara los índices con datos que el modelo no usa como entrada."""
    years, g = list(region.years), region.grid
    active = np.ones(len(pos), bool)
    last = make_cells(static, yearly, -1, g, pos)
    blind = make_cells({**static, "stress": checks["stress_blind"]}, yearly, -1, g, pos)
    out = []

    def state_index(hazard, c):
        s = simulate_state(c, Levers(), active)
        return index(hazard, c, s), s

    w, so, e, no = region.cfg["city_bbox"]
    city_area = (lon >= w) & (lon <= e) & (lat >= so) & (lat <= no)

    def add_auc(name, score, ref, cut, baseline, note, within=active):
        ok = np.isfinite(ref) & within
        hit = ref >= cut
        if ok.sum() < 100 or hit[ok].sum() < 20:
            return
        stat = lambda i: auc(score[i], hit[i]) if 0 < hit[i].sum() < len(i) else np.nan  # noqa: E731
        out.append({"hazard": "landslide", "reference": name, "metric": "AUC", "value": stat(np.flatnonzero(ok)),
                    "interval": block_interval(stat, pos, g.cols, ok), "chance": 0.5, "cells": int(ok.sum()),
                    "baseline": {"label": baseline[0], "value": auc(baseline[1][ok], hit[ok])}, "note": note})

    ls, s = state_index("landslide", last)
    ls_blind, _ = state_index("landslide", blind)
    add_auc("Mapa municipal de amenaza", ls, checks["hazard"], 0.5, ("solo pendiente", last.slope),
            "Celdas con amenaza alta o muy alta en más de la mitad de su área. Este mapa se consultó al diseñar el factor de terreno, "
            "así que la prueba no es del todo independiente.")
    add_auc("Mapa municipal de riesgos 2025", priority(ls, s), checks["risk"], 0.5, ("solo población", last.population),
            "Se compara con la prioridad, porque ese mapa también incluye la vulnerabilidad urbana. "
            "La población por sí sola ya acierta casi lo mismo: aporta poca evidencia a favor del modelo.")
    add_auc("Deslizamientos activos cartografiados, entorno de la ciudad", ls_blind, checks["active"], 0.25, ("solo pendiente", last.slope),
            "El modelo se evaluó sin conocer esos depósitos, para no validar con su propia entrada. El acierto es modesto.", city_area)
    mapped = active & (np.nan_to_num(checks["active"]) >= 0.25)
    add_auc("Deslizamientos activos cartografiados, todo el municipio de La Paz", ls_blind, checks["active"], 0.25, ("solo pendiente", last.slope),
            f"Al mezclar la ciudad con Zongo y Hampaturi acierta como el azar: da valores más altos a montañas empinadas y lluviosas donde el mapa solo registra "
            f"{int((mapped & ~city_area).sum())} celdas con deslizamientos, frente a {int((mapped & city_area).sum())} en el entorno de la ciudad. Puede que allí falte cartografiarlos, "
            "pero no está comprobado. No uses este índice para comparar la ciudad con la cordillera.")

    # Las referencias de sequía describen el entorno de la ciudad: se comparan sobre la celda de MERRA-2 que la contiene.
    near = (np.abs(lon - region.cfg["center"][0]) <= 0.3125) & (np.abs(lat - region.cfg["center"][1]) <= 0.25)
    dr = np.array([state_index("drought", make_cells(static, yearly, i, g, pos))[0][near].mean() for i in range(len(years))])
    driest = sorted(years[i] for i in np.argsort(-dr)[:5])
    agree = len(set(driest) & {years[i] for i in np.argsort(np.nan_to_num(checks["soil"], nan=9))[:5]})
    for name, ref, note in (
        ("Humedad del suelo (MERRA-2)", checks["soil"],
         f"Un solo punto y {len(years)} años. Se añadió después de ver el resultado débil con Palmer, así que no es una prueba "
         f"a ciegas. De los cinco años más secos del índice ({', '.join(map(str, driest))}), {agree} también lo son aquí."),
        ("Índice de Palmer (TerraClimate)", checks["pdsi"][:, near].mean(1),
         "Este índice se calcula con una lluvia que sobrestima la de La Paz, así que comparte poco con la que usa el modelo. La relación no es estadísticamente clara."),
    ):
        ok = np.isfinite(ref)
        rho, p = spearmanr(dr[ok], -ref[ok])
        out.append({"hazard": "drought", "reference": name, "metric": "Spearman", "value": float(rho), "p_value": float(p),
                    "chance": 0, "cells": int(ok.sum()), "note": note})

    heat, _ = state_index("heat", last)
    city = last.built > 0.2
    for name, key, where, note in (
        ("Temperatura superficial nocturna (MODIS)", "lst_night", active,
         "En toda la región manda la altitud: por sí sola predice la temperatura nocturna mejor que este índice, que no es un mapa de temperatura "
         "sino de calor en lugares construidos y sin sombra. La referencia nocturna se eligió después de ver que la diurna no coincidía."),
        ("Temperatura nocturna (MODIS), solo en zonas urbanas", "lst_night", active & city,
         "La misma referencia, solo en celdas con más del 20 % construido, que es donde el índice pretende servir."),
        ("Temperatura superficial diurna (MODIS)", "lst_day", active,
         "En el conjunto del departamento coincide a medias. Dentro de las zonas urbanas no coincide, como muestra la fila siguiente."),
        ("Temperatura diurna (MODIS), solo en zonas urbanas", "lst_day", active & city,
         "El índice no sirve para decir qué parte de una ciudad tiene el suelo más caliente de día."),
    ):
        ref = checks[key]
        ok = np.isfinite(ref) & where & (last.water < 0.2)
        if ok.sum() > 100_000:  # una de cada cuatro celdas basta: las vecinas repiten casi la misma información
            r, c = np.divmod(pos, g.cols)
            ok &= (r % 2 == 0) & (c % 2 == 0)
        stat = lambda i, ref=ref: float(spearmanr(heat[i], ref[i])[0])  # noqa: E731
        out.append({"hazard": "heat", "reference": name, "metric": "Spearman", "value": stat(np.flatnonzero(ok)),
                    "interval": block_interval(stat, pos, g.cols, ok, 200), "chance": 0, "cells": int(ok.sum()), "note": note,
                    "baseline": {"label": "solo altitud", "value": float(spearmanr(-last.elevation[ok], ref[ok])[0])}})
    return out


# ----------------------------------------------------------------------------------- carga
def ewkb(gdf: gpd.GeoDataFrame) -> list[str]:
    geoms = shapely.set_srid(gdf.to_crs(4326).geometry.values, 4326)
    return shapely.to_wkb(geoms, hex=True, include_srid=True).tolist()


def load(region: Region, pos: np.ndarray, text: dict, numeric: dict, places, overlays, validation, version) -> None:
    g, years = region.grid, list(region.years)
    with engine.begin() as cx, cx.connection.cursor() as cur:
        # Son datos derivados: se rehacen completos en cada carga, dentro de la misma transacción.
        cur.execute("DROP TABLE IF EXISTS cell_years, cells, grids CASCADE")
        cur.execute(SCHEMA.read_text("utf-8"))
        cur.execute("TRUNCATE overlays, places RESTART IDENTITY")
        with cur.copy("COPY cells (id, place, municipality, landcover, geology_unit) FROM STDIN") as cp:
            for row in zip(pos.tolist(), text["place"], text["municipality"], text["landcover"], text["geology_unit"]):
                cp.write_row(row)
        for key, v in numeric.items():
            lead = np.asarray(v, "<f4").reshape(-1, len(pos))
            cur.execute("INSERT INTO grids VALUES (%s, %s, %s)", (key, list(lead.shape), lead.tobytes()))
        with cur.copy("COPY overlays (layer, name, kind, geom) FROM STDIN") as cp:
            for layer, gdf in overlays.items():
                for name, kind, geom in zip(gdf["name"], gdf["kind"], ewkb(gdf)):
                    cp.write_row([layer, name, kind, geom])
        with cur.copy("COPY places (name, kind, geom) FROM STDIN") as cp:
            for name, kind, geom in zip(places["name"], places["kind"], ewkb(places)):
                cp.write_row([name, kind, geom])
        meta = {"rows": g.rows, "cols": g.cols, "cell_m": g.cell, "x0": g.x0, "y1": g.y1, "epsg": g.epsg, "years": years,
                "name": region.cfg["name"], "bbox": list(region.bbox), "center": region.cfg["center"], "city_bbox": region.cfg["city_bbox"],
                "climatology": region.cfg["climatology"], "cells": len(pos)}
        cur.execute("UPDATE releases SET is_current = false")
        cur.execute(
            "INSERT INTO releases (version, region, grid, validation, is_current) VALUES (%s, %s, %s, %s, true) "
            "ON CONFLICT (version) DO UPDATE SET is_current = true, validation = excluded.validation, grid = excluded.grid",
            (version, region.id, json.dumps(meta), json.dumps(validation)))
        for f in sorted(region.raw.glob("*.source.json")):
            m = json.loads(f.read_text("utf-8"))
            cur.execute("INSERT INTO datasets VALUES (%s, %s, %s) ON CONFLICT (version, key) DO UPDATE SET meta = excluded.meta",
                        (version, m["key"], json.dumps(m)))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--solo-validar", action="store_true", help="calcula y valida sin tocar la base de datos")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "rasterio"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    t0 = time.time()
    region = Region.load()
    g = region.grid
    log.info("%s: %d x %d celdas de %.0f m", region.cfg["name"], g.rows, g.cols, g.cell)

    log.info("límites, vías y capas municipales")
    osm, muni = vectors.osm(region), vectors.municipal(region)
    degrees = osm["boundary"].geometry.iloc[0]
    limit = osm["boundary"].to_crs(g.epsg).geometry.iloc[0]
    log.info("relieve y geología")
    soil = Soil(region, muni)
    ground = rasters.terrain(region, limit, f"terrain-{soil.tag}", soil)
    log.info("cobertura, población, superficie urbana y vegetación")
    lc, pop = rasters.worldcover(region, limit), rasters.population(region)
    built, nd = rasters.built(region, limit), rasters.ndvi(region)
    log.info("tiempos de viaje")
    acc = vectors.accessibility(region, limit, osm, ground.pop("slope100"))

    # Fuera del límite o en agua abierta no hay riesgo que calcular. A partir de aquí solo viajan las celdas activas.
    xx, yy = (a.ravel() for a in g.centers())
    shapely.prepare(limit)
    pos = np.flatnonzero(shapely.contains_xy(limit, xx, yy) & (lc["lc_water"].ravel() < 0.9))
    x, y = xx[pos], yy[pos]
    lon, lat = Transformer.from_crs(g.epsg, 4326, always_xy=True).transform(x, y)
    pick = lambda a: np.asarray(a).reshape(*np.shape(a)[:-2], -1)[..., pos]  # noqa: E731
    log.info("  %d de %d celdas activas (%.0f km²)", len(pos), g.n, len(pos) * (g.cell / 1000) ** 2)

    ground, lc, acc = ({k: pick(v) for k, v in d.items()} for d in (ground, lc, acc))
    log.info("clima")
    cl = climate.climate_by_year(region, lon, lat, ground["elevation"])
    event = climate.event_rain(region, degrees, lon, lat, cl["ppt_year_clim"])
    log.info("nombres")
    towns = vectors.divisions(region, limit)
    places = gazetteer(region, limit, osm, muni, towns)
    names, municipality = name_cells(x, y, places, osm, towns)
    shares = np.stack([lc[f"lc_{k}"] for k in LC_NAMES])
    static = {
        **{k: ground[k] for k in ("elevation", "slope", "stress", "friction")}, **acc, "population": pick(pop),
        "water": np.clip(lc["lc_water"] + lc["lc_snow"], 0, 1), "wetland": lc["lc_wetland"],
        "ppt_wet_clim": cl["ppt_wet_clim"], "rain_event": event,
    }
    text = {"place": names, "municipality": municipality, "landcover": np.array(list(LC_NAMES.values()), object)[shares.argmax(0)],
            "geology_unit": np.array([None, *soil.names], object)[ground["unit"].astype(int)]}
    # El agua no puede estar construida: los productos discrepan en algunas orillas.
    yearly = {"ndvi": pick(nd), "built": np.minimum(pick(built), 1 - static["water"]), **{k: cl[k] for k in YEARLY if k in cl}}
    for k, v in {**static, **yearly}.items():
        if not np.isfinite(v).all():
            raise RuntimeError(f"{k} tiene {np.mean(~np.isfinite(v)):.2%} de valores no válidos")

    log.info("validación")
    lst = rasters.surface_temperature(region)
    checks = {
        "hazard": pick(share_above(region, muni.get("hazard"), 1, 255, 204)), "risk": pick(share_above(region, muni.get("risk"), 1, 5, 4)),
        "active": ground["sliding"], "stress_blind": ground["stress_blind"], "pdsi": cl["pdsi"], "soil": climate.soil_moisture(region),
        "lst_day": pick(lst["day"]), "lst_night": pick(lst["night"]),
    }
    report = validate(region, pos, lon, lat, static, yearly, checks)
    (region.processed / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.solo_validar:
        return

    h = hashlib.sha256(pos.astype("<i4").tobytes())
    for k, v in sorted({**static, **yearly}.items()):
        h.update(k.encode() + np.round(np.asarray(v, "f4"), 4).tobytes())
    for k, v in sorted(text.items()):
        h.update((k + "|".join(map(str, v))).encode())
    version = f"{region.id}-{h.hexdigest()[:10]}"
    roads = osm["roads"][osm["roads"]["kind"].isin(vectors.MAIN)]
    inside = lambda d: d[d.to_crs(g.epsg).intersects(limit)]  # noqa: E731
    rivers = osm["rivers"][(osm["rivers"]["kind"] == "river") & osm["rivers"]["name"].notna()]
    overlays = {"roads": inside(roads), "rivers": inside(rivers), "health": inside(osm["health"]),
                "municipalities": towns[towns["kind"] == "municipio"], "provinces": towns[towns["kind"] == "provincia"]}
    if "geology" in muni:
        act = muni["geology"][muni["geology"]["unidad"].map(lambda u: "deslizamiento" in fold(u or ""))]
        overlays["landslides"] = act.assign(name=act["unidad"], kind="deslizamiento")[["name", "kind", "geometry"]]
    log.info("cargando PostGIS, versión %s", version)
    load(region, pos, text, {**static, **yearly}, places, overlays, report, version)
    log.info("listo en %.0f s", time.time() - t0)


if __name__ == "__main__":
    main()
