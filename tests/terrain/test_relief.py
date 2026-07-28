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


def test_smoothing_radius_is_metres_not_pixels():
    """A smoothing radius in metres describes the same physical distance regardless
    of raster resolution. Build the same physical scene at two cell sizes; the pit
    LRM values at the pit centre must agree within a tight tolerance.

    With the correct conversion (sigma_px = smoothing_radius / cellsize) both
    scenes apply a 10 m physical kernel and produce comparable LRM depths (~-0.6 m).
    With the inverted form (sigma_px = smoothing_radius * cellsize) the fine scene
    uses a 2.5 m physical kernel while the coarse scene uses a 10 m kernel; the
    fine pit retains much less signal, and the two results diverge by > 0.1 m.
    """
    smoothing_radius = 10.0  # metres — much larger than the pit
    pit_diameter = 4.0
    pit_depth = 0.6

    # Fine: 0.5 m/px — pit is 8 px wide; correct sigma = 10/0.5 = 20 px
    cs_fine = 0.5
    center_fine = (60, 60)
    dem_fine = add_pit(flat((120, 120)), cs_fine, center_fine, pit_diameter, pit_depth)
    lrm_fine = local_relief(dem_fine, cellsize=cs_fine, smoothing_radius=smoothing_radius)

    # Coarse: 1.0 m/px — pit is 4 px wide; correct sigma = 10/1.0 = 10 px
    cs_coarse = 1.0
    center_coarse = (30, 30)
    dem_coarse = add_pit(flat((60, 60)), cs_coarse, center_coarse, pit_diameter, pit_depth)
    lrm_coarse = local_relief(dem_coarse, cellsize=cs_coarse, smoothing_radius=smoothing_radius)

    # Both sigma values are >> pit radius in metres, so the Gaussian averages over
    # predominantly flat surroundings at the pit centre in both resolutions. The
    # LRM should be nearly -pit_depth in both cases and match to within 0.05 m.
    assert abs(lrm_fine[center_fine] - lrm_coarse[center_coarse]) < 0.05
