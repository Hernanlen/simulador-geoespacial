"""Situaciones listas para usar: un riesgo, unos cambios concretos y qué revisar en terreno."""

from __future__ import annotations

from .engine.model import LEVELS, Levers
from .scenario import Scenario, execute
from .store import Store

# Los cambios son supuestos para explorar, no pronósticos. Se eligieron dentro del rango del modelo.
SITUATIONS: dict[str, dict] = {
    "lluvia_intensa": {
        "hazard": "landslide", "title": "Lluvias intensas en ladera",
        "text": "Una semana de lluvia con 40 % más de agua que el evento habitual.",
        "levers": {"precip_pct": 40, "duration_days": 7},
    },
    "ladera_ocupada": {
        "hazard": "landslide", "title": "Ladera urbanizada sin vegetación",
        "text": "La ciudad crece 30 % y se pierde 40 % de la vegetación, con la lluvia de siempre.",
        "levers": {"urban_pct": 30, "veg_pct": -40},
    },
    "ano_seco": {
        "hazard": "drought", "title": "Año muy seco",
        "text": "Llueve 40 % menos durante todo el año.",
        "levers": {"precip_pct": -40},
    },
    "sequia_calida": {
        "hazard": "drought", "title": "Sequía con más calor",
        "text": "Llueve 25 % menos y la temperatura sube 2 °C, así que se evapora más agua.",
        "levers": {"precip_pct": -25, "temp_delta": 2},
    },
    "ola_de_calor": {
        "hazard": "heat", "title": "Temporada más cálida",
        "text": "Las máximas suben 3 °C en los meses más cálidos.",
        "levers": {"temp_delta": 3},
    },
    "ciudad_densa": {
        "hazard": "heat", "title": "Ciudad más densa y con menos verde",
        "text": "La superficie construida crece 40 % y se pierde 30 % de la vegetación.",
        "levers": {"urban_pct": 40, "veg_pct": -30},
    },
}

# Listas generales de verificación. No salen del modelo y así se indica donde se muestran.
CHECKLIST: dict[str, list[str]] = {
    "landslide": [
        "Grietas nuevas en el suelo, los muros o el pavimento.",
        "Puertas y ventanas que dejaron de cerrar, postes o árboles inclinados.",
        "Agua que brota donde antes no había, o fugas de tuberías en la ladera.",
        "Cunetas, sumideros y canales tapados.",
        "Cortes verticales sin muro, rellenos sueltos y escombros al borde del talud.",
    ],
    "drought": [
        "Nivel de las represas y pozos que abastecen a la zona.",
        "Fugas en la red y conexiones sin medidor.",
        "Hospitales y escuelas sin tanque de reserva.",
        "Barrios que dependen de una sola fuente o de camión cisterna.",
        "Estado de bofedales y humedales aguas arriba.",
    ],
    "heat": [
        "Paradas, ferias y plazas sin sombra ni punto de agua.",
        "Viviendas, escuelas y centros de salud con techo de calamina sin aislar.",
        "Personas mayores que viven solas y trabajadores al aire libre.",
        "Árboles perdidos o secos en calles muy construidas.",
        "Horas de mayor sol: a esta altitud la radiación ultravioleta también es un riesgo.",
    ],
}


def scenario_for(key: str, year: int, zone) -> Scenario:
    s = SITUATIONS[key]
    return Scenario(hazard=s["hazard"], year=year, levers=Levers(**s["levers"]), zone=zone)


def overview(store: Store, year: int, zone) -> dict:
    """Las seis situaciones calculadas para una misma zona."""
    rows, name, km2 = [], "", 0.0
    for key, spec in SITUATIONS.items():
        run, s = execute(store, scenario_for(key, year, zone))
        name, km2 = s["zone"]["name"], s["zone"]["km2"]
        idx, pop = s["index"], s["population"]
        rows.append({
            "key": key, "hazard": spec["hazard"], "base": idx["base"], "scenario": idx["scenario"], "range": idx["range"],
            "level": LEVELS[min(int(idx["scenario"] // 20), 4)], "high_km2": s["high_km2"]["scenario"], "high_km2_base": s["high_km2"]["base"],
            "people": pop["high"], "people_base": pop["high_base"], "confidence": s["confidence"]["level"],
            "top": s["top"][0]["place"] if s["top"] else None, "run_id": run.id,
        })
    return {"zone": {"name": name, "km2": km2}, "year": year, "rows": rows}
