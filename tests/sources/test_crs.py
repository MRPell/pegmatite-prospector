import pytest

from pegmatite_prospector.sources.crs import (
    LIDAR_CRS,
    NAD27,
    WGS84,
    CrsMismatch,
    assert_crs,
    reproject,
)


def test_the_project_crs_constants_are_the_ones_the_lidar_actually_uses():
    # These are asserted nowhere else, and getting one wrong moves every
    # candidate by tens of metres without any error surfacing. 6342 is
    # NAD83(2011) / UTM 13N, which is what CO_ArapahoRooseveltPikeNF_D23 ships.
    assert LIDAR_CRS == "EPSG:6342"
    assert WGS84 == "EPSG:4326"
    assert NAD27 == "EPSG:4267"


def test_a_matching_crs_passes_silently():
    assert assert_crs("EPSG:4326", WGS84, "test source") is None


def test_a_mismatched_crs_raises_and_names_the_source():
    # The message has to identify which adapter is wrong, because by the time
    # this fires there will be six of them.
    with pytest.raises(CrsMismatch, match="usmin"):
        assert_crs("EPSG:4326", NAD27, "usmin")


def test_nad27_to_nad83_utm_moves_a_point_by_tens_of_metres_near_topaz_point():
    # This is the trap that motivated the whole crs module: USMIN publishes
    # NAD27 while the lidar is NAD83(2011). If the shift were negligible we
    # could ignore it; it is not. Anything under 10 m here means the transform
    # is not actually being applied.
    xs, ys = reproject([-105.1191561], [39.2577683], NAD27, LIDAR_CRS)
    xs83, ys83 = reproject([-105.1191561], [39.2577683], WGS84, LIDAR_CRS)
    offset = ((xs[0] - xs83[0]) ** 2 + (ys[0] - ys83[0]) ** 2) ** 0.5
    assert 10.0 < offset < 200.0


def test_reprojecting_to_the_same_crs_is_the_identity():
    xs, ys = reproject([-105.1191561], [39.2577683], WGS84, WGS84)
    assert xs[0] == pytest.approx(-105.1191561, abs=1e-9)
    assert ys[0] == pytest.approx(39.2577683, abs=1e-9)


def test_reproject_rejects_mismatched_input_lengths():
    with pytest.raises(ValueError, match="same length"):
        reproject([1.0, 2.0], [3.0], WGS84, LIDAR_CRS)
