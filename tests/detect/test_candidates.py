import numpy as np
from affine import Affine

from pegmatite_prospector.detect.candidates import find_candidates
from pegmatite_prospector.detect.config import DetectConfig
from tests.synthetic import add_mound, add_pit, flat

# UTM 13N-style transform: origin at 500000, 4350000, 0.5 m cells, north-up.
TRANSFORM = Affine(0.5, 0.0, 500000.0, 0.0, -0.5, 4350000.0)


def test_a_paired_pit_becomes_a_paired_candidate():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    dem = add_mound(dem, 0.5, (100, 110), diameter=4.0, height=0.6)
    candidates = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())
    assert len(candidates) == 1
    assert candidates[0].paired is True
    assert candidates[0].spoil is not None


def test_an_unpaired_depression_is_still_reported_but_flagged_unpaired():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidates = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())
    assert len(candidates) == 1
    assert candidates[0].paired is False
    assert candidates[0].spoil is None


def test_candidates_are_georeferenced_through_the_transform():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert np.isclose(candidate.easting, 500000.0 + 100 * 0.5, atol=1.0)
    assert np.isclose(candidate.northing, 4350000.0 - 100 * 0.5, atol=1.0)


def test_coverage_confidence_is_attached_when_counts_are_supplied():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    counts = np.full(dem.shape, 1.0)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig(), counts)[0]
    assert np.isclose(candidate.coverage_confidence, 1.0)


def test_confidence_is_none_when_no_counts_are_supplied():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert candidate.coverage_confidence is None


def test_featureless_ground_yields_no_candidates():
    assert find_candidates(flat((100, 100)), 0.5, TRANSFORM, DetectConfig()) == []
