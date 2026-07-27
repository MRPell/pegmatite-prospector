import numpy as np

from pegmatite_prospector.terrain.relief import local_relief
from tests.synthetic import add_pit, add_plane, flat


def test_flat_ground_has_no_relief():
    lrm = local_relief(flat((100, 100)), cellsize=0.5)
    assert np.allclose(lrm, 0.0, atol=1e-9)


def test_a_uniform_slope_is_removed_as_regional_trend():
    dem = add_plane(flat((200, 200)), cellsize=0.5, dzdx=0.3, dzdy=0.2)
    lrm = local_relief(dem, cellsize=0.5)
    # Interior only: the filter has no data beyond the edge, so borders are unreliable.
    assert np.abs(lrm[40:-40, 40:-40]).max() < 0.02


def test_a_pit_survives_trend_removal_on_a_slope():
    dem = add_plane(flat((200, 200)), cellsize=0.5, dzdx=0.3, dzdy=0.2)
    dem = add_pit(dem, cellsize=0.5, center_rc=(100, 100), diameter=4.0, depth=0.6)
    lrm = local_relief(dem, cellsize=0.5)
    # Smoothing attenuates the trough, so require most of the depth, not all of it.
    assert lrm[100, 100] < -0.4
    assert abs(lrm[100, 160]) < 0.02
