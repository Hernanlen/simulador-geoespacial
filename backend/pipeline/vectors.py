"""Fuentes vectoriales: OpenStreetMap (Overpass) y capas oficiales del municipio (WFS)."""

from __future__ import annotations

import logging
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from rasterio.features import rasterize
from shapely.geometry import shape
from skimage.graph import MCP_Geometric

from .fetch import Client, Source
from .region import Region, block_reduce

log = logging.getLogger("pipeline")
# Extracto de Bolivia con fecha: un solo archivo, en vez de consultas a un servidor compartido.
OSM_URL = "https://download.geofabrik.de/south-america/bolivia-latest.osm.pbf"
# Nombres de uso común en lugar del oficial o del abreviado en la fuente.
MUNICIPAL_NAME = {
    "Nuestra Señora de La Paz": "La Paz", "Villa Ancoraimes": "Ancoraimes", "Puerto Mayor de Guaqui": "Guaqui",
    "Puerto Mayor de Carabuco": "Puerto Carabuco", "Jesús de Machaka": "Jesús de Machaca",
    "La (Marka) San Andrés de Mach": "San Andrés de Machaca", "Villa Libertad Licoma": "Licoma Pampa", "Waldo Ballivian": "Waldo Ballivián",
}
ADM_URL = "https://www.geoboundaries.org/api/current/gbOpen/BOL/{level}/"
PROVINCE_NAME = {"General José Manuel Pando": "José Manuel Pando", "Gualberto Villarroe": "Gualberto Villarroel"}
CERTS = Path(__file__).parent / "certs"

# Velocidad media (km/h) supuesta por tipo de vía para estimar tiempos de viaje.
SPEED = {"motorway": 70, "trunk": 55, "primary": 40, "secondary": 32, "tertiary": 27,
         "unclassified": 22, "residential": 18, "living_street": 12, "road": 18, "track": 12}
MAIN = ("motorway", "trunk", "primary", "secondary", "tertiary")


def _extract(region: Region) -> Path:
    dest = region.raw.parent / "osm" / "bolivia.osm.pbf"  # sirve para cualquier encuadre
    if not dest.exists():
        log.info("descargando OpenStreetMap (Bolivia)")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(Client(timeout=600).request("GET", OSM_URL).content)
        tmp.replace(dest)
    return dest


def osm(region: Region) -> dict[str, gpd.GeoDataFrame]:
    """Vías, ríos, salud, lugares y límites dentro del encuadre. Filtrar el país tarda minutos: se guarda."""
    folder = region.raw / "osm"
    if not (folder / "boundary.gpkg").exists():
        folder.mkdir(parents=True, exist_ok=True)
        for k, v in _filter_osm(region).items():
            v.to_file(folder / f"{k}.gpkg", engine="pyogrio")
    Source(
        "osm", "OpenStreetMap", "Colaboradores de OpenStreetMap (extracto de Geofabrik)", "https://www.openstreetmap.org/copyright",
        "ODbL 1.0", "extracto de Bolivia", "vectorial", "actual",
        "Vías, ríos, centros de salud, lugares y límite del departamento.",
    ).save(region.raw, *folder.glob("*.gpkg"))
    return {k: gpd.read_file(folder / f"{k}.gpkg", engine="pyogrio")
            for k in ("roads", "rivers", "health", "places", "boundary")}


def _filter_osm(region: Region) -> dict[str, gpd.GeoDataFrame]:
    src, box_ = _extract(region), region.bbox

    def read(layer: str, where: str, kind: str) -> gpd.GeoDataFrame:
        out = gpd.read_file(src, layer=layer, where=where, bbox=box_, engine="pyogrio")
        tags = out.get("other_tags", pd.Series("", index=out.index)).fillna("")
        if kind not in out:
            out[kind] = tags.str.extract(rf'"{kind}"=>"([^"]*)"')[0]
        return gpd.GeoDataFrame({"name": out["name"], "kind": out[kind], "tags": tags}, geometry=out.geometry, crs=4326)

    def one_of(values) -> str:
        return "(" + ", ".join(f"'{v}'" for v in values) + ")"

    highways = one_of([*SPEED, *(f"{k}_link" for k in SPEED)])
    roads = read("lines", f"highway IN {highways}", "highway")
    roads["kind"] = roads["kind"].str.removesuffix("_link")
    rivers = read("lines", "waterway IN ('river', 'stream', 'canal')", "waterway")
    places = read("points", "name IS NOT NULL AND place IN ('city', 'town', 'village', 'suburb', 'neighbourhood', 'quarter', 'hamlet')", "place")
    node = read("points", """other_tags LIKE '%"amenity"=>"hospital"%' OR other_tags LIKE '%"amenity"=>"clinic"%'""", "amenity")
    area = read("multipolygons", "amenity IN ('hospital', 'clinic')", "amenity")
    area["geometry"] = area.representative_point()
    health = pd.concat([node, area], ignore_index=True)
    health["name"] = health["name"].fillna("Centro de salud sin nombre")
    states = read("multipolygons", "boundary = 'administrative' AND admin_level = '4'", "boundary")
    limit = states[states["tags"].str.contains(f'"ISO3166-2"=>"{region.cfg["boundary_iso"]}"', regex=False)]
    if limit.empty:
        raise RuntimeError("No se encontró el límite administrativo de la región")
    log.info("  OSM: %d vías, %d cursos de agua, %d centros de salud, %d lugares", len(roads), len(rivers), len(health), len(places))
    out = {"roads": roads, "rivers": rivers, "health": health, "places": places, "boundary": limit}
    return {k: v[["name", "kind", "geometry"]].reset_index(drop=True) for k, v in out.items()}


def divisions(region: Region, limit) -> gpd.GeoDataFrame:
    """Provincias y municipios de GeoBolivia. OpenStreetMap no tiene todos (falta Copacabana, por ejemplo)."""
    client, out, raws = Client(timeout=300), [], []
    for level, kind, names in (("ADM2", "provincia", PROVINCE_NAME), ("ADM3", "municipio", MUNICIPAL_NAME)):
        raw = region.raw.parent / "osm" / f"bolivia_{level.lower()}.geojson"
        if not raw.exists():
            meta = client.request("GET", ADM_URL.format(level=level)).json()
            client.cached(raw, "GET", meta["gjDownloadURL"])
        raws.append(raw)
        gdf = gpd.read_file(raw, bbox=region.bbox, engine="pyogrio").to_crs(region.grid.epsg)
        gdf["geometry"] = gdf.geometry.make_valid()
        # Las dos fuentes trazan el límite del departamento con pequeñas diferencias.
        gdf = gdf[gdf.geometry.intersection(limit).area > 0.5 * gdf.geometry.area]
        gdf["name"] = gdf["shapeName"].replace(names)
        if kind == "provincia":  # Caranavi e Inquisivi son a la vez provincia y municipio
            gdf["name"] = "Provincia " + gdf["name"]
        out.append(gdf[["name", "geometry"]].dissolve("name").reset_index().assign(kind=kind))
    Source(
        "municipios", "Provincias y municipios de Bolivia", "GeoBolivia, distribuido por geoBoundaries", "https://www.geoboundaries.org/",
        "Dominio público", "2015", "vectorial", "2015",
        "Solo orientan la lectura del mapa: no definen límites legales, y algunos están en disputa.",
    ).save(region.raw, *raws)
    return gpd.GeoDataFrame(pd.concat(out, ignore_index=True), crs=region.grid.epsg)


def accessibility(region: Region, limit, layers: dict[str, gpd.GeoDataFrame], slope: np.ndarray) -> dict[str, np.ndarray]:
    """Minutos hasta el hospital más cercano y densidad vial (km/km²) por celda.

    Superficie de costo a 100 m: por vía si existe; si no, a pie con velocidad reducida por la
    pendiente. Solo cuenta hospitales, no clínicas pequeñas.
    """
    g, res = region.grid, 100.0
    transform, shp, k = g.fine(res)
    near = rasterize([limit.buffer(15_000)], out_shape=shp, transform=transform, dtype="u1") == 1
    walk = 4.5 * np.exp(-3.5 * np.tan(np.radians(np.nan_to_num(slope, nan=10))))  # Tobler simplificado
    speed = np.maximum(walk, 0.6)
    roads = layers["roads"].to_crs(g.epsg)
    for kind, kmh in sorted(SPEED.items(), key=lambda x: x[1]):
        sel = roads.geometry[roads["kind"] == kind]
        if len(sel):
            mask = rasterize(sel, out_shape=shp, transform=transform, all_touched=True, dtype="u1")
            speed = np.where(mask == 1, np.maximum(speed, kmh), speed)
    minutes_per_m = np.where(near, 60 / (speed * 1000), -1)  # negativo: no se recorre
    hosp = layers["health"][layers["health"]["kind"] == "hospital"].to_crs(g.epsg)
    starts = []
    for p in hosp.geometry:
        r, c = int((g.y1 - p.y) // res), int((p.x - g.x0) // res)
        if 0 <= r < shp[0] and 0 <= c < shp[1] and near[r, c]:
            starts.append((r, c))
    cost, _ = MCP_Geometric(minutes_per_m, fully_connected=True, sampling=(res, res)).find_costs(starts)
    cost = np.where(near, cost, np.nan).astype("f4")
    # Longitud vial: se parte cada vía en tramos de 50 m como máximo y cada uno se asigna a su celda.
    xy, line = shapely.get_coordinates(shapely.segmentize(roads.geometry.values, 50), return_index=True)
    same = line[1:] == line[:-1]
    step, mid = np.hypot(*(xy[1:] - xy[:-1]).T)[same], ((xy[1:] + xy[:-1]) / 2)[same]
    c, r = ((mid[:, 0] - g.x0) // g.cell).astype(int), ((g.y1 - mid[:, 1]) // g.cell).astype(int)
    ok = (r >= 0) & (r < g.rows) & (c >= 0) & (c < g.cols)
    km = np.bincount(r[ok] * g.cols + c[ok], weights=step[ok] / 1000, minlength=g.n).reshape(g.rows, g.cols)
    return {"hospital_min": block_reduce(cost, k), "road_density": km / (g.cell / 1000) ** 2}


# ------------------------------------------------------------------------ capas municipales
def _wfs_layer(client: Client, url: str, layer: str, epsg: int, bounds, limit: int = 5000) -> list[dict]:
    """Baja una capa completa. El servidor corta en 5.000 registros, así que divide por zonas."""
    x0, y0, x1, y1 = bounds
    feats = client.request("GET", url, params=dict(
        service="WFS", version="1.0.0", request="GetFeature", typeName=layer, srsName=f"EPSG:{epsg}",
        outputFormat="application/json", bbox=f"{x0},{y0},{x1},{y1},EPSG:{epsg}")).json()["features"]
    if len(feats) < limit:
        return feats
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    if x1 - x0 < 100:
        raise RuntimeError(f"{layer}: demasiados registros en {bounds}")
    out = []
    for b in ((x0, y0, mx, my), (mx, y0, x1, my), (x0, my, mx, y1), (mx, my, x1, y1)):
        out += _wfs_layer(client, url, layer, epsg, b, limit)
    return out


def municipal(region: Region) -> dict[str, gpd.GeoDataFrame]:
    cfg = region.cfg.get("municipal_wfs")
    if not cfg:
        return {}
    client = Client(ca_extra=CERTS / cfg["ca_extra"] if cfg.get("ca_extra") else None)
    folder = region.raw / "municipal"
    folder.mkdir(exist_ok=True)
    out, files = {}, []
    for key, layer in cfg["layers"].items():
        dest = folder / f"{key}.parquet"
        if not dest.exists():
            feats = _wfs_layer(client, cfg["url"], layer, region.grid.epsg, region.grid.bounds)
            gdf = gpd.GeoDataFrame(
                [f["properties"] for f in feats],
                geometry=[shape(f["geometry"]) if f["geometry"] else None for f in feats], crs=region.grid.epsg)
            gdf = gdf[gdf.geometry.notna()]
            # Los polígonos que cruzan el corte entre zonas llegan repetidos.
            gdf = gdf.loc[~pd.Series(gdf.geometry.to_wkb(), index=gdf.index).duplicated()].reset_index(drop=True)
            gdf["geometry"] = gdf.geometry.make_valid()
            gdf.to_parquet(dest)
            log.info("  %s: %d registros", layer, len(gdf))
        out[key] = gpd.read_parquet(dest)
        files.append(dest)
    Source(
        "municipal", "Mapa de riesgos 2025, geología 2025 y división territorial", cfg["provider"], cfg["url"],
        "Servicio WFS público sin licencia explícita: confirmar con el municipio antes de redistribuir",
        "2025", "vectorial", "2020-2025",
        "La geología alimenta el modelo; el mapa de riesgos solo se usa para validarlo.",
    ).save(region.raw, *files)
    return out
