import numpy as np

from pegmatite_prospector.terrain.curvature import laplacian_curvature
from tests.synthetic import add_mound, add_pit, add_plane, flat


def test_a_plane_has_no_curvature():
    dem = add_plane(flat((50, 50)), cellsize=0.5, dzdx=0.4, dzdy=0.3)
    curv = laplacian_curvature(dem, cellsize=0.5)
    assert np.allclose(curv[5:-5, 5:-5], 0.0, atol=1e-9)


def test_a_pit_centre_is_concave_and_a_mound_centre_is_convex():
    pit = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=6.0, depth=0.6)
    mound = add_mound(flat((100, 100)), 0.5, (50, 50), diameter=6.0, height=0.6)
    assert laplacian_curvature(pit, 0.5)[50, 50] > 0
    assert laplacian_curvature(mound, 0.5)[50, 50] < 0


def test_curvature_of_a_paraboloid_matches_the_analytic_value():
    # z = a * (x^2 + y^2) has Laplacian 4a everywhere.
    a = 0.02
    rows = np.arange(100)[:, None] * 0.5 - 25.0
    cols = np.arange(100)[None, :] * 0.5 - 25.0
    dem = a * (rows**2 + cols**2)
    curv = laplacian_curvature(dem, cellsize=0.5)
    # rtol=0 so atol is the whole tolerance: the default relative term is 8e-7
    # against an expected 0.08, which would nearly double the stated 1e-6.
    assert np.allclose(curv[10:-10, 10:-10], 4 * a, rtol=0, atol=1e-6)
