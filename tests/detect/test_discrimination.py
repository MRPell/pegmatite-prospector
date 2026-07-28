"""Does pairing separate workings from natural depressions on a mixed scene?

Every other test feeds a function input designed to suit it. This one builds a
scene with both populations and measures the separation, because the design
spec names pairing as the single largest technical risk in the project.
"""

import numpy as np
from affine import Affine

from pegmatite_prospector.detect.candidates import find_candidates
from pegmatite_prospector.detect.config import DetectConfig
from tests.synthetic import add_mound, add_noise, add_pit, add_plane, flat

TRANSFORM = Affine(0.5, 0.0, 500000.0, 0.0, -0.5, 4350000.0)
CELLSIZE = 0.5

WORKINGS = [(60, 60), (60, 200), (200, 60), (200, 200), (130, 330)]
NATURAL = [(60, 330), (200, 330), (330, 60), (330, 200), (330, 330), (130, 130)]


def _scene(noise_sigma=0.0):
    # Gradient is deliberately gentle. On steeper ground a 3 m pit 0.5 m deep
    # spills downhill and its retained depth falls below `min_depth`, which
    # would make this a test of depression retention rather than of pairing.
    dem = add_plane(flat((400, 400)), CELLSIZE, dzdx=0.08, dzdy=0.04)
    for rc in WORKINGS:
        dem = add_pit(dem, CELLSIZE, rc, diameter=3.0, depth=0.5)
        # 6 m offset: inside the pairing search annulus, clear of the pit rim.
        dem = add_mound(dem, CELLSIZE, (rc[0], rc[1] + 12), diameter=3.2, height=0.52)
    for rc in NATURAL:
        dem = add_pit(dem, CELLSIZE, rc, diameter=3.0, depth=0.5)
    if noise_sigma:
        dem = add_noise(dem, noise_sigma, seed=20260727)
    return dem


def _nearest_truth(candidate, truth_rcs):
    best = min(
        truth_rcs,
        key=lambda rc: np.hypot(
            candidate.depression.centroid_rc[0] - rc[0],
            candidate.depression.centroid_rc[1] - rc[1],
        ),
    )
    return np.hypot(
        candidate.depression.centroid_rc[0] - best[0],
        candidate.depression.centroid_rc[1] - best[1],
    )


def test_every_planted_depression_is_detected():
    candidates = find_candidates(_scene(), CELLSIZE, TRANSFORM, DetectConfig())
    assert len(candidates) >= len(WORKINGS) + len(NATURAL)


def test_pairing_separates_workings_from_natural_depressions():
    candidates = find_candidates(_scene(), CELLSIZE, TRANSFORM, DetectConfig())
    paired_are_workings = 0
    paired_are_natural = 0
    for candidate in candidates:
        to_working = _nearest_truth(candidate, WORKINGS)
        to_natural = _nearest_truth(candidate, NATURAL)
        if candidate.paired:
            if to_working < to_natural:
                paired_are_workings += 1
            else:
                paired_are_natural += 1
    # Recall on workings, and no natural depression paired.
    assert paired_are_workings == len(WORKINGS)
    assert paired_are_natural == 0


def test_pairing_survives_realistic_dtm_noise():
    # 5 cm is roughly the tested vertical accuracy of the D23 acquisition.
    candidates = find_candidates(_scene(noise_sigma=0.05), CELLSIZE, TRANSFORM, DetectConfig())
    paired = [c for c in candidates if c.paired]
    recalled = sum(1 for c in paired if _nearest_truth(c, WORKINGS) < _nearest_truth(c, NATURAL))
    falsely_paired = sum(
        1 for c in paired if _nearest_truth(c, NATURAL) < _nearest_truth(c, WORKINGS)
    )
    assert recalled >= 4  # 5 planted workings; one may be lost to noise
    assert falsely_paired == 0  # no natural depression may pair, even under noise
