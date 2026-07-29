import numpy as np

from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.coverage import blind_spot_mask, coverage_confidence


def test_the_committed_coverage_defaults_are_the_calibration_starting_point():
    # Every other test here names its own values, which leaves the shipped
    # numbers -- the ones Devil's Head calibration will actually run with --
    # asserted nowhere. Changing either of these is a calibration decision and
    # should show up as a failing test, not a silent behaviour change.
    config = DetectConfig()
    assert config.coverage_target_density == 4.0
    assert config.blind_spot_threshold == 0.25


def test_the_default_target_density_is_reached_by_one_ground_return_per_half_metre_cell():
    # Exercises the default rather than overriding it, so the number above is
    # load-bearing. 0.5 m cells are 0.25 m2, so 1 return per cell is 4 returns
    # per m2 -- exactly the default target, hence full confidence.
    counts = np.full((10, 10), 1.0)
    assert np.allclose(coverage_confidence(counts, cellsize=0.5, config=DetectConfig()), 1.0)


def test_the_default_blind_spot_threshold_splits_confidence_at_a_quarter():
    # Straddles the shipped 0.25 without naming it: 0.3 is seen well enough for a
    # negative result to mean something, 0.2 is not.
    config = DetectConfig()
    mask = blind_spot_mask(np.array([[0.3, 0.2]]), config)
    assert not mask[0, 0]
    assert mask[0, 1]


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
