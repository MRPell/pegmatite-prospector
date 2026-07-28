import numpy as np

from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.coverage import blind_spot_mask, coverage_confidence


def test_dense_returns_give_full_confidence():
    counts = np.full((10, 10), 10.0)
    assert np.allclose(
        coverage_confidence(counts, cellsize=0.5, config=DetectConfig(coverage_target_density=4.0)),
        1.0,
    )


def test_no_returns_give_zero_confidence():
    counts = np.zeros((10, 10))
    assert np.allclose(coverage_confidence(counts, cellsize=0.5, config=DetectConfig()), 0.0)


def test_confidence_scales_with_density_relative_to_target():
    # 0.5 m cells are 0.25 m2, so 1 return per cell is 4 returns per m2.
    counts = np.full((10, 10), 1.0)
    conf = coverage_confidence(
        counts, cellsize=0.5, config=DetectConfig(coverage_target_density=8.0)
    )
    assert np.allclose(conf, 0.5)


def test_blind_spots_are_where_confidence_is_low():
    counts = np.zeros((4, 4))
    counts[0, 0] = 20.0
    config = DetectConfig()
    mask = blind_spot_mask(coverage_confidence(counts, cellsize=0.5, config=config), config)
    assert not mask[0, 0]
    assert mask[3, 3]


def test_blind_spot_boundary_is_not_masked():
    # A cell at exactly the threshold is not masked (strict <).
    config = DetectConfig()
    conf = np.array([[config.blind_spot_threshold]])
    assert not blind_spot_mask(conf, config)[0, 0]


def test_a_negative_result_under_canopy_is_distinguishable_from_open_ground():
    # Weak-coverage region (below blind-spot threshold) vs full-coverage region:
    # the negative result means something only in the open area.
    config = DetectConfig()
    cellsize = 0.5
    cell_area = cellsize**2
    # 10 % of target density — below the blind-spot threshold.
    sparse_counts = np.full((4, 4), 0.1 * config.coverage_target_density * cell_area)
    # 100 % of target density.
    dense_counts = np.full((4, 4), config.coverage_target_density * cell_area)
    sparse_conf = coverage_confidence(sparse_counts, cellsize=cellsize, config=config)
    dense_conf = coverage_confidence(dense_counts, cellsize=cellsize, config=config)
    assert sparse_conf.max() < dense_conf.min()
    assert blind_spot_mask(sparse_conf, config).all()
    assert not blind_spot_mask(dense_conf, config).any()
