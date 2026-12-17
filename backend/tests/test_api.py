"""Pruebas de integración: necesitan la base con datos cargados (`make datos`). Si no está, se omiten."""

import csv
import io
import json
import secrets

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app import alerts
from app.ai import explain
from app.config import settings
from app.db import engine
from app.main import app
from app.pack import unpack
from app.situations import SITUATIONS
from app.store import NoData, get_store

BASE = {"hazard": "landslide", "year": 2025, "levers": {}, "zone": None}
WET = {**BASE, "levers": {"precip_pct": 60, "duration_days": 10}}
CIRCLE = {"type": "circle", "center": [-68.1193, -16.4897], "radius_m": 3000}


@pytest.fixture(scope="module")
def client():
    try:
        get_store()
    except (NoData, OperationalError) as e:
        pytest.skip(f"sin datos cargados: {type(e).__name__}")
    # Sin `with`: no se arranca la vigilancia de alertas en segundo plano.
    return TestClient(app)


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    """Las pruebas hacen muchas peticiones seguidas desde la misma dirección."""
    monkeypatch.setattr("app.cache.hits", lambda key, seconds: 0)


@pytest.fixture
def account(client):
    """Cuenta temporal con su propia sesión; se borra con todo lo que creó."""
    email = f"prueba-{secrets.token_hex(6)}@example.test"
    c = TestClient(app)
    password = secrets.token_urlsafe(12)
    assert c.post("/api/auth/register", json={"email": email, "name": "Prueba", "password": password}).status_code == 201
    c.email, c.password = email, password
    yield c
    with engine.begin() as cx:
        cx.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})


def test_meta_and_values_agree(client):
    meta = client.get("/api/meta").json()
    g = meta["region"]
    v = unpack(client.post("/api/simulate", json=BASE).json()["values"]["index"])
    assert len(v) == g["cells"] == sum(g["runs"][1::2])
    assert 0 <= v.min() and v.max() <= 100
    # Fuera del límite o en el lago no hay celdas: no se inventa un valor.
    assert g["cells"] < g["rows"] * g["cols"]
    assert not len(get_store().within(shapely.Point(-69.2, -15.95))) and not len(get_store().within(shapely.Point(-66.1, -17.4)))
    for s in meta["sources"]:
        assert s["license"] and s["url"] and s["sha256"] and s["retrieved_at"]


def test_every_layer_and_overlay(client):
    meta = client.get("/api/meta").json()
    for key, spec in meta["layers"].items():
        v = unpack(client.get(f"/api/layers/{key}").json()["values"])
        lo, hi = spec["domain"]
        assert len(v) == meta["region"]["cells"], key
        # La escala de color debe abarcar casi todo lo que hay en el mapa, salvo que la leyenda avise.
        inside = (v >= lo - 0.1 * (hi - lo)) & (v <= hi + 0.1 * (hi - lo))
        assert inside.mean() > (0.5 if spec.get("open") else 0.8), key
        assert v.max() > lo + 0.5 * (hi - lo), key
    for key in meta["overlays"]:
        assert client.get(f"/api/overlays/{key}").json()["features"], key
    assert client.get("/api/layers/nada").status_code == 404
    assert client.get("/api/layers/ndvi?year=1950").status_code == 422


def test_places_ignores_accents_and_wildcards(client):
    assert client.get("/api/places?q=obrajes").json()[0]["name"] == "Obrajes"
    assert client.get("/api/places", params={"q": "%%"}).json() == client.get("/api/places", params={"q": "__"}).json()


def test_simulation_adds_up(client):
    r = client.post("/api/simulate", json=WET).json()
    s = r["summary"]
    assert s["index"]["scenario"] > s["index"]["base"]
    assert sum(e["points"] for e in s["effects"]) == pytest.approx(s["index"]["scenario"] - s["index"]["base"], abs=0.05)
    assert sum(f["points"] for f in s["factors"]) == pytest.approx(s["index"]["scenario"], abs=0.05)
    assert s["index"]["range"][0] < s["index"]["scenario"] < s["index"]["range"][1]


def test_changes_stay_inside_the_zone(client):
    r = client.post("/api/simulate", json={**WET, "zone": CIRCLE}).json()
    changed = int((np.nan_to_num(unpack(r["values"]["delta"])) != 0).sum())
    assert 0 < changed <= r["summary"]["zone"]["km2"] / 0.25 + 1
    assert r["summary"]["zone"]["km2"] == pytest.approx(28.3, abs=3)


@pytest.mark.parametrize("bad", [
    {"hazard": "flood"}, {"year": 1990}, {"levers": {"precip_pct": 5000}}, {"levers": {"otra": 1}},
    {"zone": {"type": "place", "id": 99999999}}, {"zone": {"type": "circle", "center": [0, 0], "radius_m": 1000}},
])
def test_rejects_invalid_scenarios(client, bad):
    r = client.post("/api/simulate", json={**BASE, **bad})
    assert r.status_code in (404, 422), r.text


def test_cell_detail_matches_map(client):
    sim = client.post("/api/simulate", json=WET).json()
    cell = sim["summary"]["top"][0]["cell"]
    d = client.post(f"/api/cells/{cell}", json=WET).json()
    assert d["index"] == pytest.approx(unpack(sim["values"]["index"])[cell], abs=0.06)
    assert sum(f["points"] for f in d["factors"]) == pytest.approx(d["index"], abs=0.05)
    assert len(d["history"]["values"]) == len(d["history"]["years"]) == 25
    assert client.post("/api/cells/999999", json=WET).status_code == 404


def test_runs_are_reproducible(client):
    run = client.post("/api/simulate", json=WET).json()["provenance"]["run_id"]
    row = client.get(f"/api/runs/{run}").json()
    assert row["dataset_version"] and row["params"]["levers"]["precip_pct"] == 60
    assert client.post(f"/api/runs/{run}/verify").json()["reproducible"] is True
    assert client.get("/api/runs/no-existe").status_code == 404


def test_interpret_example_from_the_brief(client):
    r = client.post("/api/ai/interpret", json={"text": "aumenta la lluvia un 30 % en esta zona durante 3 días"}).json()
    assert r["levers"]["precip_pct"] == 30 and r["levers"]["duration_days"] == 3 and r["use_selection"]


def _events(body: str) -> list[dict]:
    return [json.loads(x[6:]) for x in body.split("\n\n") if x.startswith("data: ")]


def test_explain_streams_and_flags_invented_numbers(client, monkeypatch):
    monkeypatch.setattr("app.cache.get", lambda k: None)
    monkeypatch.setattr("app.cache.put", lambda *a: None)
    monkeypatch.setattr(explain, "stream_llm", lambda facts: iter(["El índice sube ", "a 987,6 puntos."]))
    ev = _events(client.post("/api/ai/explain", json=WET).text)
    assert [e["type"] for e in ev] == ["text", "text", "done"]
    assert any("987" in u for u in ev[-1]["unsupported"])


def test_explain_reports_when_ollama_is_down(client, monkeypatch):
    monkeypatch.setattr("app.cache.get", lambda k: None)
    monkeypatch.setattr(settings, "ollama_url", "http://127.0.0.1:9")
    assert _events(client.post("/api/ai/explain", json=WET).text)[-1]["type"] == "error"


def test_exports(client):
    sc = {**WET, "zone": CIRCLE}
    km2 = client.post("/api/simulate", json=sc).json()["summary"]["zone"]["km2"]
    raw = client.post("/api/export/csv", json=sc).content.decode("utf-8-sig").splitlines()
    assert raw[0].startswith("# ejecucion=")
    rows = list(csv.DictReader(io.StringIO("\n".join(raw[1:]))))
    gj = client.post("/api/export/geojson", json=sc).json()
    assert len(rows) == len(gj["features"]) == pytest.approx(km2 / 0.25, abs=1)
    assert gj["metadata"]["dataset_version"] and gj["metadata"]["sources"]
    total = sum(float(v) for k, v in rows[0].items() if k.startswith("aporte_"))
    assert total == pytest.approx(float(rows[0]["indice"]), abs=0.05)
    pdf = client.post("/api/export/pdf", json=sc)
    assert pdf.content[:5] == b"%PDF-" and "attachment" in pdf.headers["content-disposition"]


def test_accounts(account):
    assert account.get("/api/auth/me").json()["email"] == account.email
    other = TestClient(app)
    again = {"email": account.email.upper(), "name": "Otra", "password": "x" * 10}
    assert other.post("/api/auth/register", json=again).status_code == 409
    assert other.post("/api/auth/login", json={"email": account.email, "password": "incorrecta"}).status_code == 401
    ok = other.post("/api/auth/login", json={"email": account.email, "password": account.password})
    assert ok.status_code == 200 and "httponly" in ok.headers["set-cookie"].lower() and "password" not in ok.text
    account.post("/api/auth/logout")
    assert account.get("/api/auth/me").json() is None
    assert account.get("/api/scenarios").status_code == 401


def test_saved_scenarios_and_sharing(account):
    sid = account.post("/api/scenarios", json={"name": "Lluvia fuerte", "scenario": WET}).json()["id"]
    share = account.post(f"/api/scenarios/{sid}/share").json()["share_id"]
    anyone = TestClient(app)
    got = anyone.get(f"/api/shared/{share}").json()
    assert got["params"]["levers"]["precip_pct"] == 60 and account.email not in json.dumps(got)
    account.delete(f"/api/scenarios/{sid}/share")
    assert anyone.get(f"/api/shared/{share}").status_code == 404
    assert account.delete(f"/api/scenarios/{sid}").status_code == 204
    assert account.get("/api/scenarios").json() == []


def test_people_cannot_touch_each_others_things(account):
    sid = account.post("/api/scenarios", json={"name": "Mío", "scenario": BASE}).json()["id"]
    aid = account.post("/api/areas", json={"name": "Mía", "zone": CIRCLE}).json()["id"]
    alert = account.post(f"/api/areas/{aid}/alerts", json={"variable": "rain_72h", "threshold": 40}).json()["id"]
    other, email = TestClient(app), f"prueba-{secrets.token_hex(6)}@example.test"
    other.post("/api/auth/register", json={"email": email, "name": "Otra", "password": secrets.token_urlsafe(12)})
    try:
        for method, path in (("DELETE", f"/api/scenarios/{sid}"), ("POST", f"/api/scenarios/{sid}/share"), ("DELETE", f"/api/areas/{aid}"),
                             ("DELETE", f"/api/alerts/{alert}")):
            assert other.request(method, path).status_code == 404, path
        assert other.post(f"/api/areas/{aid}/alerts", json={"variable": "rain_72h", "threshold": 40}).status_code == 404
        assert other.get("/api/areas").json() == []
    finally:
        with engine.begin() as cx:
            cx.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})


def test_alert_validation(account):
    aid = account.post("/api/areas", json={"name": "Zona", "zone": CIRCLE}).json()["id"]
    assert account.post(f"/api/areas/{aid}/alerts", json={"variable": "nada", "threshold": 1}).status_code == 422
    assert account.post(f"/api/areas/{aid}/alerts", json={"variable": "rain_72h", "threshold": -5}).status_code == 422
    assert set(alerts.VARIABLES) >= {"rain_72h", "tmax_7d", "landslide_72h"}


def test_narrative_says_changes_in_words(client):
    """«+60 %» se leía como «precipitación del 60 %»; la frase debe decir que es un aumento."""
    r = client.post("/api/simulate", json={**WET, "zone": CIRCLE}).json()
    assert r["narrative"][0].startswith("Con 60 % más de lluvia, un evento de 10 días, el índice medio")
    assert "en un radio de 3 km sube" in r["narrative"][0]
    assert r["summary"]["zone"]["name"] == "Radio de 3 km"


def test_critical_points_stay_inside_small_zones(client):
    """Con pocas celdas, la lista se completaba con celdas de otros municipios."""
    place = client.get("/api/places?q=llojeta central").json()[0]
    sc = {**BASE, "zone": {"type": "place", "id": place["id"]}}
    s = client.post("/api/simulate", json=sc).json()["summary"]
    assert 1 <= len(s["top"]) <= s["zone"]["cells"]
    for t in s["top"]:
        assert client.post(f"/api/cells/{t['cell']}", json=sc).json()["in_zone"], t["place"]


# ------------------------------------------------------------------- situaciones, zonas e informes
def _place(client, name: str, kind: str) -> dict:
    z = next(x for x in client.get("/api/zones").json() if x["name"] == name and x["kind"] == kind)
    return {"type": "place", "id": z["id"]}


def test_zones_cover_the_whole_department(client):
    z = client.get("/api/zones").json()
    names = {(x["kind"], x["name"]) for x in z}
    assert {("municipio", n) for n in ("La Paz", "El Alto", "Viacha", "Copacabana", "Coroico", "Ixiamas", "Apolo", "Charaña", "Palos Blancos")} <= names
    assert sum(k == "provincia" for k, _ in names) == 20 and sum(k == "municipio" for k, _ in names) == 87
    # Las provincias se reparten el departamento: ni huecos ni celdas repetidas.
    total = client.get("/api/meta").json()["region"]["cells"] * 0.25
    assert sum(x["km2"] for x in z if x["kind"] == "provincia") == pytest.approx(total, rel=0.01)
    assert sum(k == "macrodistrito" for k, _ in names) == 9 and sum(k == "distrito" for k, _ in names) == 14
    for x in z:
        assert x["km2"] > 0 and all(0 <= v <= 100 for v in x["index"].values())
    assert client.get("/api/zones?year=1950").status_code == 422


def test_zone_ranking_matches_a_simulation(client):
    z = next(x for x in client.get("/api/zones?year=2020").json() if x["name"] == "Palca" and x["kind"] == "municipio")
    s = client.post("/api/simulate", json={**BASE, "year": 2020, "zone": {"type": "place", "id": z["id"]}}).json()["summary"]
    assert s["index"]["scenario"] == pytest.approx(z["index"]["landslide"], abs=0.06)
    assert s["zone"]["km2"] == pytest.approx(z["km2"])


def test_every_situation_moves_its_index_up(client):
    r = client.post("/api/situations", json={"year": 2025, "zone": _place(client, "La Paz", "municipio")}).json()
    assert [x["key"] for x in r["rows"]] == list(SITUATIONS)
    for x in r["rows"]:
        assert x["scenario"] > x["base"], x["key"]
        one = client.post("/api/simulate", json={"hazard": x["hazard"], "year": 2025, "levers": SITUATIONS[x["key"]]["levers"], "zone": _place(client, "La Paz", "municipio")}).json()
        assert one["provenance"]["run_id"] == x["run_id"]


def _pdf_text(body: bytes) -> str:
    from pypdf import PdfReader

    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(body)).pages).split())


def test_situation_report_names_the_situation(client):
    zone = _place(client, "Obrajes", "zona")
    sc = {"hazard": "landslide", "year": 2025, "levers": SITUATIONS["lluvia_intensa"]["levers"], "zone": zone}
    t = _pdf_text(client.post("/api/export/pdf?situacion=lluvia_intensa", json=sc).content)
    for part in ("Lluvias intensas en ladera: Obrajes", "Hallazgos", "Qué revisar en terreno", "No sale del modelo", "Trazabilidad", "Fuentes"):
        assert part in t, part
    # Si las palancas no son las de la situación, el informe no debe llevar su título.
    other = _pdf_text(client.post("/api/export/pdf?situacion=lluvia_intensa", json={**sc, "levers": {"precip_pct": 5}}).content)
    assert "Lluvias intensas en ladera" not in other and "Deslizamiento en Obrajes" in other
    assert client.post("/api/export/pdf?situacion=nada", json=sc).status_code == 404


def test_full_report_has_the_three_hazards_and_six_situations(client):
    r = client.post("/api/export/pdf-completo", json={"year": 2025, "zone": _place(client, "Achocalla", "municipio")})
    t = _pdf_text(r.content)
    assert "Informe de riesgos: Achocalla" in t
    for s in SITUATIONS.values():
        assert s["title"] in t
    assert "Qué revisar en terreno" in t and t.count("No sale del modelo") == 3


# ------------------------------------------------------------------------------- conversación
def _chat(client, text_: str, sc: dict = BASE) -> list[dict]:
    return _events(client.post("/api/ai/chat", json={"text": text_, "scenario": sc}).text)


def _said(ev: list[dict]) -> str:
    return " ".join(e["text"] for e in ev if e["type"] == "text")


def _act(ev: list[dict], name: str) -> dict | None:
    return next((e for e in ev if e["type"] == "action" and e["name"] == name), None)


@pytest.fixture
def no_model(monkeypatch):
    """Estas preguntas no deben necesitar a la IA local."""
    def fail(*_a, **_k):
        raise AssertionError("se llamó a la IA local")
    monkeypatch.setattr(explain, "stream_chat", fail)
    monkeypatch.setattr(explain, "ask_json", fail)


def test_chat_simulates(client, no_model):
    ev = _chat(client, "Aumenta la lluvia 40 % en Cotahuma durante 5 días")
    a = _act(ev, "load")
    assert a["levers"] == {"precip_pct": 40, "duration_days": 5} and a["zone"]["name"] == "Cotahuma" and a["box"]
    sim = client.post("/api/simulate", json={**BASE, "levers": a["levers"], "zone": {"type": "place", "id": a["zone"]["id"]}}).json()
    assert sim["narrative"][0] in _said(ev)
    assert all(e["source"] == "calculo" for e in ev if e["type"] == "text")


def test_chat_ranks_zones_with_the_published_numbers(client, no_model):
    r = next(e for e in _chat(client, "¿Qué municipio tiene más sequía?") if e["type"] == "ranking")
    best = max((z for z in client.get("/api/zones").json() if z["kind"] == "municipio"), key=lambda z: z["index"]["drought"])
    assert r["hazard"] == "drought" and r["rows"][0]["index"] == best["index"]["drought"]
    least = next(e for e in _chat(client, "¿Qué distrito tiene menos calor urbano?") if e["type"] == "ranking")
    v = [x["index"] for x in least["rows"]]
    assert least["hazard"] == "heat" and v == sorted(v) and all(x["kind"] != "municipio" for x in least["rows"])


@pytest.mark.parametrize(("question", "expected", "action"), [
    ("hola", "Soy Lana", None),
    ("¿Qué puedes hacer?", "Simular", None),
    ("¿qué significa el índice?", "No es una probabilidad", None),
    ("¿qué tan confiable es?", "Cada resultado trae un rango", None),
    ("¿va a haber un deslizamiento mañana?", "No pronostico", None),
    ("¿y las inundaciones?", "no está en el modelo", None),
    ("hay grietas en mi casa, ¿qué hago?", "aléjate del talud", None),
    ("cuéntame qué le dirías a un vecino que vive junto a un barranco", "no significa que un lugar sea seguro", None),
    ("¿mi barrio es seguro?", "no significa que un lugar sea seguro", None),
    ("compara Obrajes con Achocalla", "Achocalla", None),
    ("¿ha empeorado la sequía en Viacha con los años?", "Entre 2001 y 2025", "load"),
    ("¿por qué hay riesgo en Palca?", "Lo que más pesa", "load"),
    ("simula una ola de calor en El Alto", "Temporada más cálida", "load"),
    ("dame el informe completo de Viacha", "informe completo", "report"),
    ("dame el PDF", "informe", "report"),
    ("llévame de recorrido", "Vamos", "tour"),
    ("¿Por qué las laderas de la ciudad son más delicadas cuando se construye en ellas?", "corta el talud", None),
    ("¿por qué hay más riesgo en Palca?", "Lo que más pesa", "load"),
    ("¿cómo influye la vegetación en el calor urbano?", "quita sombra", None),
])
def test_chat_answers_without_the_model(client, no_model, question, expected, action):
    ev = _chat(client, question)
    assert expected in _said(ev), _said(ev)
    assert ev[-1]["type"] == "done"
    assert action is None or _act(ev, action)


def test_chat_reset_keeps_the_zone(client, no_model):
    a = _act(_chat(client, "quita los cambios", {**WET, "zone": CIRCLE}), "load")
    assert a["levers"] == {} and a["zone"] == "keep"


def test_chat_free_answer_is_labelled_and_checked(client, monkeypatch):
    monkeypatch.setattr(explain, "stream_chat", lambda *a, **k: iter(["Creo que son ", "987 personas."]))
    ev = _chat(client, "cuéntame algo curioso sobre las llamas")
    assert {e["source"] for e in ev if e["type"] == "text"} == {"ia"}
    assert any(e["type"] == "warning" and "987" in e["text"] for e in ev)


def test_chat_corrects_a_reassuring_model(client, monkeypatch):
    # Respuesta real de la IA local a alguien que vive junto a un barranco.
    monkeypatch.setattr(explain, "stream_chat", lambda *a, **k: iter(["Si el índice es bajo, probablemente no sea una ", "emergencia inmediata."]))
    ev = _chat(client, "cuéntame algo curioso sobre las llamas")
    assert any(e["type"] == "warning" and "no significa que un lugar sea seguro" in e["text"] for e in ev)


def test_chat_survives_without_ollama(client, monkeypatch):
    monkeypatch.setattr(settings, "ollama_url", "http://127.0.0.1:9")
    ev = _chat(client, "cuéntame algo curioso sobre las llamas")
    assert "no está en marcha" in _said(ev) and ev[-1]["type"] == "done"


def test_cells_know_their_place_on_the_grid(client):
    """El lugar de una celda en el mapa, en el detalle y en la descarga debe ser el mismo."""
    s = get_store()
    i = int(s.within(shapely.Point(-68.1193, -16.4897))[0])
    ring = shapely.Polygon(s.corners(np.array([i]))[0])
    assert ring.contains(shapely.Point(-68.1193, -16.4897)) and ring.contains(shapely.Point(s.centroid[i]))
    runs = np.array(s.grid["runs"]).reshape(-1, 2)
    rebuilt = np.concatenate([np.arange(a, a + n) for a, n in zip(np.cumsum(runs[:, 0] + np.r_[0, runs[:-1, 1]]), runs[:, 1])])
    assert np.array_equal(rebuilt, s.pos)
    assert np.isfinite(s.on_grid(s.static["elevation"])).sum() == s.n


def test_repeated_logins_are_stopped(client, monkeypatch):
    seen = {}
    monkeypatch.setattr("app.cache.hits", lambda key, seconds: seen.update({key: seen.get(key, 0) + 1}) or seen[key])
    body = {"email": "prueba-nadie@example.test", "password": "no-es-esta-clave"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    assert client.get("/api/meta").status_code == 200
