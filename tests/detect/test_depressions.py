import numpy as np
import pytest

from pegmatite_prospector.detect.depressions import depression_depth, fill_depressions
from tests.synthetic import add_pit, add_plane, flat


def test_ground_without_hollows_has_zero_depression_depth():
    dem = add_plane(flat((100, 100)), cellsize=0.5, dzdx=0.3, dzdy=0.1)
    assert np.allclose(depression_depth(dem), 0.0, atol=1e-9)


def test_depression_depth_recovers_the_pit_depth_at_its_centre():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=4.0, depth=0.6)
    depth = depression_depth(dem)
    # rtol=0 throughout: the default 1e-5 is several times atol at these
    # magnitudes, so atol alone would not be the tolerance the numbers state.
    assert np.isclose(depth[50, 50], 0.6, rtol=0, atol=1e-6)
    assert np.isclose(depth[50, 20], 0.0, rtol=0, atol=1e-9)


def test_filling_never_lowers_the_surface():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=4.0, depth=0.6)
    assert (fill_depressions(dem) >= dem).all()
    assert depression_depth(dem).min() >= 0.0


def test_a_pit_on_a_slope_is_still_found():
    dem = add_plane(flat((150, 150)), cellsize=0.5, dzdx=0.2, dzdy=0.0)
    dem = add_pit(dem, 0.5, (75, 75), diameter=4.0, depth=0.6)
    # A 4 m pit on a 0.2 gradient drops 0.8 m across its width, so its
    # downhill rim is breached and the retained depth is less than 0.6.
    depth = depression_depth(dem)
    assert 0.05 < depth[75, 75] < 0.6


def test_float_dem_is_accepted():
    dem = add_pit(flat((50, 50)), 0.5, (25, 25), diameter=4.0, depth=0.6)
    assert dem.dtype == np.float64
    # Must not raise.
    fill_depressions(dem)


def test_integer_dem_raises_type_error():
    dem = add_pit(flat((50, 50)), 0.5, (25, 25), diameter=4.0, depth=0.6)
    dem_int = dem.astype(np.int16)
    with pytest.raises(TypeError, match="floating-point"):
        fill_depressions(dem_int)
