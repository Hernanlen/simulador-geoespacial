import numpy as np
import pytest

from app.engine.model import DURATIONS, Cells


@pytest.fixture
def cells() -> Cells:
    """Rejilla sintética de 20 x 20: plano al oeste, ladera al este, ciudad en el centro."""
    rows = cols = 20
    rng = np.random.default_rng(1)
    _, x = np.mgrid[0:rows, 0:cols]
    y, _ = np.mgrid[0:rows, 0:cols]
    dist = np.hypot(x - 10, y - 10)
    built = np.clip(0.9 - dist / 8, 0, 1)
    f = np.ravel
    n = rows * cols
    water = np.zeros((rows, cols))
    water[0, 0] = 1
    ppt = 550 + rng.normal(0, 20, n)
    slope = f(np.where(x < 6, 0.5, (x - 5) * 2.4))
    return Cells(
        rows=rows, cols=cols, slope=slope, elevation=f(4000.0 - x * 50),
        stress=np.tan(np.radians(slope)) / np.tan(np.radians(28)), water=f(water), wetland=np.zeros(n), ndvi=f(np.clip(0.5 - built * 0.4, 0, 1)),
        built=f(built * (1 - water)), ppt_year=ppt, ppt_wet=ppt * 0.7, ppt_wet_clim=np.full(n, 385.0),
        pet_year=np.full(n, 1200.0), tmax_hot=f(14.0 + x * 0.3), tmean=np.full(n, 8.0),
        rain_event=np.outer(12 * DURATIONS**0.6, np.ones(n)), population=f(built * 2500),
        hospital_min=f(dist * 4 + 3),
    )


@pytest.fixture
def everywhere(cells):
    return np.ones(cells.n, bool)
