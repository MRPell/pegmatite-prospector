import numpy as np

from tests.synthetic import add_mound, add_pit, add_plane, flat


def test_flat_is_constant():
    dem = flat((50, 50), z=2000.0)
    assert dem.shape == (50, 50)
    assert np.allclose(dem, 2000.0)


def test_pit_reaches_full_depth_at_centre_and_is_undisturbed_at_the_rim():
    dem = add_pit(flat((100, 100)), cellsize=0.5, center_rc=(50, 50), diameter=4.0, depth=0.6)
    assert dem[50, 50] == 2000.0 - 0.6
    # 2.0 m from centre is the rim of a 4 m pit: displacement has fallen to zero.
    # rtol=0: at an elevation of 2000 m the default 1e-5 is 2 cm, which would
    # admit a real pit wall rather than the exact-zero displacement asserted.
    assert np.isclose(dem[50, 54], 2000.0, rtol=0, atol=1e-9)
    assert dem.min() == 2000.0 - 0.6


def test_mound_is_the_inverse_of_a_pit():
    dem = add_mound(flat((100, 100)), cellsize=0.5, center_rc=(50, 50), diameter=4.0, height=0.6)
    assert dem[50, 50] == 2000.0 + 0.6
    assert dem.max() == 2000.0 + 0.6


def test_plane_has_the_requested_gradient():
    dem = add_plane(flat((50, 50)), cellsize=0.5, dzdx=0.25, dzdy=0.0)
    # One column step is 0.5 m, so elevation rises 0.125 m per column.
    assert np.isclose(dem[10, 11] - dem[10, 10], 0.125)
    assert np.isclose(dem[11, 10] - dem[10, 10], 0.0)
