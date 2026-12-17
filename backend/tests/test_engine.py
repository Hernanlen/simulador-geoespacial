from dataclasses import replace

import numpy as np
import pytest

from app.engine.model import (
    HAZARDS, RELEVANT, WEIGHTS, Levers, contributions, expand_urban, index, rain_threshold, simulate_state,
)
from app.engine.simulate import PERTURBATIONS, Result, lever_effects, perturbed_index, scenario_index, trend, uncertainty

MIXED = Levers(precip_pct=40, duration_days=7, temp_delta=2, veg_pct=-30, urban_pct=25)


def run(hazard, cells, mask, **kw):
    return scenario_index(hazard, cells, Levers(**kw), mask)


@pytest.mark.parametrize("hazard", HAZARDS)
def test_weights_sum_to_one_and_index_in_range(hazard, cells, everywhere):
    assert sum(WEIGHTS[hazard].values()) == pytest.approx(1)
    for lv in (Levers(), MIXED, Levers(precip_pct=150, veg_pct=-100, urban_pct=150, temp_delta=6)):
        x = scenario_index(hazard, cells, lv, everywhere)
        assert np.isfinite(x).all() and x.min() >= 0 and x.max() <= 100


@pytest.mark.parametrize("hazard", HAZARDS)
def test_contributions_add_up_to_index(hazard, cells, everywhere):
    s = simulate_state(cells, MIXED, everywhere)
    assert np.allclose(sum(contributions(hazard, cells, s).values()), index(hazard, cells, s))


@pytest.mark.parametrize("hazard", HAZARDS)
def test_lever_effects_explain_the_whole_change(hazard, cells, everywhere):
    effects = lever_effects(hazard, cells, MIXED, everywhere)
    delta = scenario_index(hazard, cells, MIXED, everywhere) - scenario_index(hazard, cells, Levers(), everywhere)
    assert set(effects) == set(RELEVANT[hazard]) - {"road_speed_pct"}
    assert np.allclose(sum(effects.values()), delta, atol=1e-9)


@pytest.mark.parametrize(("hazard", "lever", "worse", "better"), [
    ("landslide", "precip_pct", 50, -50), ("landslide", "veg_pct", -60, 60),
    ("drought", "precip_pct", -40, 40), ("drought", "temp_delta", 4, -2), ("drought", "veg_pct", -60, 60),
    ("heat", "temp_delta", 3, -2), ("heat", "veg_pct", -60, 60),
])
def test_each_lever_moves_risk_in_the_expected_direction(hazard, lever, worse, better, cells, everywhere):
    base = run(hazard, cells, everywhere)
    up, down = run(hazard, cells, everywhere, **{lever: worse}), run(hazard, cells, everywhere, **{lever: better})
    assert (up >= base - 1e-9).all() and up.mean() > base.mean()
    assert (down <= base + 1e-9).all() and down.mean() < base.mean()


def test_flat_ground_never_slides(cells, everywhere):
    x = run("landslide", cells, everywhere, precip_pct=150, veg_pct=-100, duration_days=30)
    assert x[cells.slope <= 2].max() == 0


def test_gentle_slope_in_weak_soil_is_riskier_than_steep_rock(cells, everywhere):
    """Lo que se observa en La Paz: fallan laderas de 12° en arcilla, no las de 25° en arenisca."""
    tan = lambda d: np.tan(np.radians(d))  # noqa: E731
    clay = replace(cells, slope=np.full(cells.n, 12.0), stress=np.full(cells.n, tan(12) / tan(15)))
    rock = replace(cells, slope=np.full(cells.n, 25.0), stress=np.full(cells.n, tan(25) / tan(37)))
    assert run("landslide", clay, everywhere).mean() > run("landslide", rock, everywhere).mean()


@pytest.mark.parametrize("hazard", HAZARDS)
def test_levers_do_not_leak_outside_the_zone(hazard, cells):
    mask = np.zeros(cells.n, bool)
    mask[150:260] = True
    base = scenario_index(hazard, cells, Levers(), mask)
    assert np.allclose(scenario_index(hazard, cells, MIXED, mask)[~mask], base[~mask])


def test_urban_growth_adds_the_requested_area_within_capacity(cells, everywhere):
    grown = expand_urban(cells, 20, everywhere)
    assert grown.sum() == pytest.approx(cells.built.sum() * 1.2, rel=1e-3)
    assert (grown >= cells.built).all() and grown.max() <= 0.95 + 1e-9
    assert grown[cells.water == 1].max() == 0


def test_road_speed_changes_priority_but_not_hazard(cells, everywhere):
    slow = Result("landslide", Levers(road_speed_pct=-60), cells, everywhere, 0.25)
    assert np.allclose(slow.index, slow.base)
    normal = Result("landslide", Levers(), cells, everywhere, 0.25)
    assert slow.priority.sum() > normal.priority.sum()


def test_rain_threshold_matches_published_curve():
    # Guzzetti et al. (2008): I = 2,20·D^-0,44 -> 24 h: 0,543 mm/h
    assert rain_threshold(1) == pytest.approx(13.04, abs=0.05)
    assert rain_threshold(3) > rain_threshold(1)


def test_uncertainty_is_reproducible_and_positive(cells, everywhere):
    a, b = (uncertainty("landslide", cells, MIXED, everywhere, 0.25) for _ in range(2))
    assert np.array_equal(a.sd, b.sd) and a.mean_range == b.mean_range
    assert a.mean_range[0] < a.mean_range[1]


def test_levers_reject_values_out_of_range():
    with pytest.raises(ValueError):
        Levers(precip_pct=900)
    with pytest.raises(ValueError):
        Levers(desconocida=1)


def test_trend_detects_direction():
    years = list(range(2001, 2026))
    up = trend(years, np.linspace(40, 50, 25))
    assert up["significant"] and up["per_decade"] == pytest.approx(10 / 24 * 10, rel=1e-3)
    assert trend(years, np.full(25, 3.0))["per_decade"] == 0


@pytest.mark.parametrize("hazard", HAZARDS)
def test_fast_uncertainty_path_matches_the_model(cells, everywhere, hazard):
    """El camino rápido del Monte Carlo debe dar lo mismo que recalcular el modelo entero."""
    lv = Levers(precip_pct=35, duration_days=6, temp_delta=1.5, veg_pct=-30, urban_pct=40)
    built = expand_urban(cells, lv.urban_pct, everywhere)
    fast = perturbed_index(hazard, cells, lv, built)
    for p in PERTURBATIONS[hazard][:12]:
        np.testing.assert_allclose(fast(p), scenario_index(hazard, cells, lv, everywhere, p, built), atol=1e-9)


def test_effects_inside_a_zone_match_the_full_calculation(cells):
    zone = np.zeros(cells.n, bool)
    zone[150:260] = True
    lv = Levers(precip_pct=40, veg_pct=-50, urban_pct=30)
    r = Result("landslide", lv, cells, zone, 0.25)
    np.testing.assert_allclose(sum(r.effects.values()), r.delta, atol=1e-9)
    assert not np.any(r.uncertainty.sd[~zone])


def test_only_active_cells_give_the_same_result(cells):
    """Guardar solo las celdas con datos no debe cambiar el crecimiento urbano, que mira a las vecinas."""
    keep = np.flatnonzero(cells.water == 0)
    part = replace(cells.subset(keep), rows=cells.rows, cols=cells.cols, pos=keep)
    assert part.n == len(keep) == cells.n - 1
    full = expand_urban(cells, 40, np.ones(cells.n, bool))
    assert np.allclose(expand_urban(part, 40, np.ones(part.n, bool)), full[keep], atol=1e-6)


def test_uncertainty_does_not_depend_on_the_chunks(cells, everywhere, monkeypatch):
    from app.engine import simulate

    lv = Levers(precip_pct=30)
    one = simulate.uncertainty("drought", cells, lv, everywhere, 0.25)
    monkeypatch.setattr(simulate, "CHUNK", 50)
    many = simulate.uncertainty("drought", cells, lv, everywhere, 0.25)
    assert np.allclose(one.sd, many.sd) and one.mean_range == pytest.approx(many.mean_range) and one.high_km2_range == pytest.approx(many.high_km2_range)
