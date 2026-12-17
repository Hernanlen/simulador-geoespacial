import pytest

from app.ai.interpret import Interpretation, Place, by_rules, merge_llm

YEARS = list(range(2001, 2026))
PLACES = [Place(1, "Obrajes", "zona"), Place(2, "El Alto", "municipio"), Place(3, "Villa Fátima", "zona"),
          Place(4, "Distrito 8 El Alto", "distrito"), Place(5, "Achocalla", "municipio"), Place(6, "Central", "lugar"),
          Place(7, "Llojeta", "lugar")]


def parse(text: str) -> Interpretation:
    return by_rules(text, PLACES, YEARS)


@pytest.mark.parametrize(("text", "levers"), [
    # El ejemplo del documento de requisitos.
    ("aumenta la lluvia un 30 % en esta zona durante 3 días", {"precip_pct": 30, "duration_days": 3}),
    ("¿Qué pasa si llueve 50% más por una semana?", {"precip_pct": 50, "duration_days": 7}),
    ("reduce la precipitación treinta y cinco por ciento", {"precip_pct": -35}),
    ("sube la temperatura 2,5 grados y baja la lluvia 20%", {"temp_delta": 2.5, "precip_pct": -20}),
    ("que la temperatura suba 2°", {"temp_delta": 2}),
    ("la ciudad crece 40 % y se pierde el 25% de la vegetación", {"urban_pct": 40, "veg_pct": -25}),
    ("deforestación del 30 %", {"veg_pct": -30}),
    ("aumenta la deforestación 30 %", {"veg_pct": -30}),
    ("reforestar 20% en Achocalla", {"veg_pct": 20}),
    ("se duplica la lluvia", {"precip_pct": 100}),
    ("la lluvia cae a la mitad", {"precip_pct": -50}),
    ("el tráfico aumenta 40%", {"road_speed_pct": -40}),
    ("mejora la velocidad de las vías 15 %", {"road_speed_pct": 15}),
    ("-15 % de lluvia", {"precip_pct": -15}),
    ("aumenta la expansión urbana en 10 por ciento", {"urban_pct": 10}),
])
def test_levers(text, levers):
    r = parse(text)
    assert r.levers == levers
    assert r.intent == "simulate" and r.source == "reglas"


def test_selected_zone_place_hazard_and_year():
    assert parse("aumenta la lluvia 30% en esta zona").use_selection
    r = parse("riesgo de deslizamiento en Villa Fatima con 60 % más lluvia sobre el año 2016")
    assert (r.hazard, r.year, r.place.name, r.levers) == ("landslide", 2016, "Villa Fátima", {"precip_pct": 60})
    assert parse("sequía en el distrito 8 el alto").place.id == 4
    assert parse("calor urbano en El Alto").levers == {}


def test_misspelled_and_unknown_places():
    assert parse("sube la lluvia 10% en Obrages").place.name == "Obrajes"
    r = parse("sube la lluvia 10% en Cochabamba")
    assert r.place is None and any("cochabamba" in w for w in r.warnings)


def test_missing_amount_is_never_silent():
    r = parse("aumenta la lluvia")
    assert r.levers == {"precip_pct": 20} and any("No indicaste" in w for w in r.warnings)


def test_out_of_range_is_clamped_with_a_warning():
    r = parse("aumenta la lluvia 400 %")
    assert r.levers == {"precip_pct": 150} and r.warnings
    assert parse("simula el año 1985").warnings


@pytest.mark.parametrize("text", ["¿Por qué subió el riesgo en Obrajes?", "explica el resultado", "¿Cuáles son las zonas más críticas?",
                                  "¿Por qué las laderas son más delicadas cuando se construye en ellas?"])
def test_questions_do_not_change_parameters(text):
    r = parse(text)
    assert r.intent == "explain" and not r.levers and not r.warnings


def test_a_hypothetical_question_is_a_simulation():
    assert parse("¿cómo afecta si aumenta la lluvia 30 %?").levers == {"precip_pct": 30}
    assert parse("explica qué pasa si sube la lluvia").levers == {"precip_pct": 20}


def test_unrelated_text_is_unknown():
    assert parse("hola, buenos días").intent == "unknown"


def test_llm_fraction_is_corrected_using_the_users_number():
    # Respuesta real de qwen3.5:4b a «aumenta la lluvia un 30 %»: precip_pct = 1.3
    r = merge_llm("que caiga un 30 % extra de agua del cielo", Interpretation(), {"precip_pct": 1.3, "hazard": "none"})
    assert r.levers == {"precip_pct": 30} and not r.warnings and r.source == "ia"


def test_llm_numbers_the_user_never_gave_are_flagged():
    r = merge_llm("que diluvie muchísimo", Interpretation(), {"precip_pct": 90, "veg_pct": "x", "hazard": "landslide"})
    assert r.levers == {"precip_pct": 90} and "suposición" in r.warnings[0] and r.hazard == "landslide"


def test_provinces():
    """Caranavi es provincia y municipio: solo es la provincia si se dice."""
    places = [*PLACES, Place(20, "Caranavi", "municipio"), Place(21, "Provincia Caranavi", "provincia"), Place(22, "Provincia Pacajes", "provincia"),
              Place(23, "Provincia Los Andes", "provincia")]
    place = lambda t: getattr(by_rules(t, places, YEARS).place, "id", None)  # noqa: E731
    assert place("aumenta la lluvia 20 % en Caranavi") == 20
    assert place("aumenta la lluvia 20 % en la provincia de Caranavi") == 21
    assert place("aumenta la lluvia 20 % en Pacajes") == 22
    assert place("aumenta la lluvia 20 % en la provincia Los Andes") == 23
    assert place("aumenta la lluvia 20 % en los Andes") is None
