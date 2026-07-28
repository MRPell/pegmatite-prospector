import numpy as np

from pegmatite_prospector.terrain.hillshade import hillshade, multi_azimuth_hillshade
from tests.synthetic import add_plane, flat


def test_flat_ground_is_uniformly_lit_at_the_sine_of_the_sun_altitude():
    shaded = hillshade(flat((50, 50)), cellsize=0.5, altitude=45.0)
    assert np.allclose(shaded, np.sin(np.radians(45.0)))


def test_a_slope_facing_the_sun_is_brighter_than_one_facing_away():
    lit = hillshade(add_plane(flat((50, 50)), 0.5, dzdx=0.5, dzdy=0.0), 0.5, azimuth=270.0)
    dark = hillshade(add_plane(flat((50, 50)), 0.5, dzdx=-0.5, dzdy=0.0), 0.5, azimuth=270.0)
    assert lit[25, 25] > dark[25, 25]


def test_output_stays_within_zero_and_one():
    dem = add_plane(flat((50, 50)), 0.5, dzdx=3.0, dzdy=3.0)
    shaded = hillshade(dem, 0.5)
    assert shaded.min() >= 0.0
    assert shaded.max() <= 1.0


def test_multi_azimuth_lights_a_slope_that_a_single_azimuth_leaves_dark():
    dem = add_plane(flat((50, 50)), 0.5, dzdx=0.6, dzdy=0.0)
    single = hillshade(dem, 0.5, azimuth=90.0)
    multi = multi_azimuth_hillshade(dem, 0.5)
    assert multi[25, 25] > single[25, 25]
