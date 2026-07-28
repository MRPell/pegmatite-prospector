import numpy as np

from pegmatite_prospector.detect.coverage import blind_spot_mask, coverage_confidence


def test_dense_returns_give_full_confidence():
    counts = np.full((10, 10), 10.0)
    assert np.allclose(coverage_confidence(counts, cellsize=0.5, target_density=4.0), 1.0)


def test_no_returns_give_zero_confidence():
    counts = np.zeros((10, 10))
    assert np.allclose(coverage_confidence(counts, cellsize=0.5), 0.0)


def test_confidence_scales_with_density_relative_to_target():
    # 0.5 m cells are 0.25 m2, so 1 return per cell is 4 returns per m2.
    counts = np.full((10, 10), 1.0)
    conf = coverage_confidence(counts, cellsize=0.5, target_density=8.0)
    assert np.allclose(conf, 0.5)


def test_blind_spots_are_where_confidence_is_low():
    counts = np.zeros((4, 4))
    counts[0, 0] = 20.0
    mask = blind_spot_mask(coverage_confidence(counts, cellsize=0.5))
    assert not mask[0, 0]
    assert mask[3, 3]


def test_a_negative_result_under_canopy_is_distinguishable_from_open_ground():
    canopy = coverage_confidence(np.zeros((5, 5)), cellsize=0.5)
    open_ground = coverage_confidence(np.full((5, 5), 8.0), cellsize=0.5)
    assert canopy.max() < open_ground.min()
