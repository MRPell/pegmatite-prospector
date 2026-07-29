import numpy as np
import pytest
from affine import Affine

from pegmatite_prospector.detect.candidates import find_candidates
from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.coverage import coverage_confidence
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
    # Asymmetric centroid (row=60, col=140): a row/col swap would land ~40 m
    # off in both easting and northing, which atol=1.0 must catch.
    dem = add_pit(flat((200, 200)), 0.5, (60, 140), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    # rtol=0: the default 1e-5 is +/-5 m at an easting of 500000 and +/-43 m at a
    # northing of 4350000, so atol would govern neither axis and the northing
    # assertion would not even catch the 40 m transposition it exists for.
    assert np.isclose(candidate.easting, 500000.0 + 140 * 0.5, rtol=0, atol=1.0)
    assert np.isclose(candidate.northing, 4350000.0 - 60 * 0.5, rtol=0, atol=1.0)


def test_spoil_is_georeferenced_through_the_transform():
    # Asymmetric pit centroid (row=60, col=140) with spoil offset along columns
    # only, so the spoil centroid stays asymmetric too: a row/col swap lands
    # ~40 m off in both axes, and swapping spoil for pit coordinates shifts the
    # easting by the 6 m offset. atol=1.0 catches both.
    dem = add_pit(flat((200, 200)), 0.5, (60, 140), diameter=4.0, depth=0.6)
    dem = add_mound(dem, 0.5, (60, 152), diameter=4.0, height=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert candidate.paired is True

    row, col = candidate.spoil.centroid_rc
    # Guard the fixture: a symmetric centroid would let a transposed lookup pass.
    assert abs(row - col) > 1.0
    # rtol=0: the default 1e-5 is +/-5 m at an easting of 500000, which would
    # swamp atol and hide the 6 m pit-to-spoil offset asserted below.
    assert np.isclose(candidate.spoil_easting, 500000.0 + col * 0.5, rtol=0, atol=1.0)
    assert np.isclose(candidate.spoil_northing, 4350000.0 - row * 0.5, rtol=0, atol=1.0)
    # And the spoil is not merely the depression's own position echoed back.
    assert abs(candidate.spoil_easting - candidate.easting) > 1.0


def test_spoil_coordinates_are_none_when_unpaired():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert candidate.paired is False
    assert candidate.spoil_easting is None
    assert candidate.spoil_northing is None


def test_coverage_confidence_is_attached_when_counts_are_supplied():
    # Asymmetric centroid (row=60, col=140) plus counts that vary by row only,
    # so reading confidence[col, row] instead of confidence[row, col] lands on
    # a genuinely different, measurable value rather than an indistinguishable one.
    dem = add_pit(flat((200, 200)), 0.5, (60, 140), diameter=4.0, depth=0.6)
    counts = np.arange(dem.shape[0], dtype=float)[:, None] * np.ones(dem.shape[1]) * 0.01
    config = DetectConfig()
    candidate = find_candidates(dem, 0.5, TRANSFORM, config, counts)[0]

    row, col = candidate.depression.centroid_rc
    confidence = coverage_confidence(counts, 0.5, config)
    expected = confidence[round(row), round(col)]
    transposed = confidence[round(col), round(row)]
    # Guard the fixture itself: if this ever collapses, the test below would
    # pass regardless of index order and the mutation would go undetected.
    assert not np.isclose(expected, transposed)
    assert np.isclose(candidate.coverage_confidence, expected)


def test_confidence_is_none_when_no_counts_are_supplied():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    candidate = find_candidates(dem, 0.5, TRANSFORM, DetectConfig())[0]
    assert candidate.coverage_confidence is None


def test_featureless_ground_yields_no_candidates():
    assert find_candidates(flat((100, 100)), 0.5, TRANSFORM, DetectConfig()) == []


def test_counts_larger_than_the_dem_are_rejected():
    # Silently indexing an oversized counts array reads a real number from the
    # wrong cell, so it never raises on its own.
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    counts = np.ones((400, 400))
    with pytest.raises(ValueError, match=r"\(400, 400\).*\(200, 200\)"):
        find_candidates(dem, 0.5, TRANSFORM, DetectConfig(), counts)


def test_counts_smaller_than_the_dem_are_rejected():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    counts = np.ones((100, 100))
    with pytest.raises(ValueError, match=r"\(100, 100\).*\(200, 200\)"):
        find_candidates(dem, 0.5, TRANSFORM, DetectConfig(), counts)


def test_cellsize_disagreeing_with_the_transform_is_rejected():
    # 1.0 m cellsize against a 0.5 m transform: eastings stay plausible while
    # every metric attribute is out by a factor of two.
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    with pytest.raises(ValueError, match=r"cellsize 1\.0.*0\.5"):
        find_candidates(dem, 1.0, TRANSFORM, DetectConfig())


def test_non_square_transform_pixels_are_rejected():
    # A cellsize cannot describe 0.5 x 1.0 m pixels, whatever value is passed.
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    anisotropic = Affine(0.5, 0.0, 500000.0, 0.0, -1.0, 4350000.0)
    with pytest.raises(ValueError, match=r"0\.5.*1\.0"):
        find_candidates(dem, 0.5, anisotropic, DetectConfig())


def test_a_rotated_transform_is_rejected():
    # Pixels genuinely 0.5 m square, but rotated 30 degrees. `abs(a)` reads
    # 0.5*cos(30) = 0.433, so checking it instead of `hypot(a, d)` would reject
    # the correct 0.5 cellsize and accept 0.433 -- scaling area and volume by
    # cos(30)**2, a 25% error, with eastings still plausible.
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    rotated = (
        Affine.translation(500000.0, 4350000.0) * Affine.rotation(30) * Affine.scale(0.5, -0.5)
    )
    with pytest.raises(ValueError, match="rotated or sheared"):
        find_candidates(dem, 0.5, rotated, DetectConfig())


def test_a_sheared_transform_is_rejected():
    # Shear leaves `abs(a)` and `abs(e)` both 0.5 -- indistinguishable from
    # north-up on the magnitudes alone -- while column steps carry a row
    # component, displacing eastings.
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    sheared = Affine(0.5, 0.25, 500000.0, 0.0, -0.5, 4350000.0)
    with pytest.raises(ValueError, match="rotated or sheared"):
        find_candidates(dem, 0.5, sheared, DetectConfig())


def test_matching_shapes_and_cellsize_pass_validation():
    dem = add_pit(flat((200, 200)), 0.5, (100, 100), diameter=4.0, depth=0.6)
    counts = np.full(dem.shape, 2.0)
    candidates = find_candidates(dem, 0.5, TRANSFORM, DetectConfig(), counts)
    assert len(candidates) == 1
    assert candidates[0].coverage_confidence is not None
