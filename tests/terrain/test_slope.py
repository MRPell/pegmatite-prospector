import numpy as np

from pegmatite_prospector.terrain.slope import slope_degrees
from tests.synthetic import add_plane, flat


def test_flat_ground_is_zero_degrees():
    assert np.allclose(slope_degrees(flat((50, 50)), cellsize=0.5), 0.0)


def test_a_known_gradient_gives_the_arctangent():
    dem = add_plane(flat((50, 50)), cellsize=0.5, dzdx=0.5, dzdy=0.0)
    slope = slope_degrees(dem, cellsize=0.5)
    assert np.allclose(slope[5:-5, 5:-5], np.degrees(np.arctan(0.5)))


def test_gradient_direction_does_not_change_magnitude():
    down_x = slope_degrees(add_plane(flat((50, 50)), 0.5, dzdx=0.5, dzdy=0.0), 0.5)
    down_y = slope_degrees(add_plane(flat((50, 50)), 0.5, dzdx=0.0, dzdy=0.5), 0.5)
    assert np.isclose(down_x[25, 25], down_y[25, 25])
