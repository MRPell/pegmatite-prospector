import numpy as np

from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.morphometry import find_depressions
from tests.synthetic import add_pit, add_plane, flat, paraboloid_volume


def test_a_prospect_sized_pit_is_detected():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=2.0, depth=0.4)
    found = find_depressions(dem, 0.5, DetectConfig())
    assert len(found) == 1
    assert np.isclose(found[0].max_depth_m, 0.4, atol=1e-6)


def test_a_shallow_dimple_is_rejected():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=2.0, depth=0.1)
    assert find_depressions(dem, 0.5, DetectConfig()) == []


def test_a_pit_far_larger_than_a_hand_dug_working_is_rejected():
    dem = add_pit(flat((300, 300)), 0.5, (150, 150), diameter=60.0, depth=2.0)
    assert find_depressions(dem, 0.5, DetectConfig()) == []


def test_two_separate_pits_are_reported_separately():
    dem = add_pit(flat((150, 150)), 0.5, (40, 40), diameter=3.0, depth=0.5)
    dem = add_pit(dem, 0.5, (110, 110), diameter=3.0, depth=0.5)
    assert len(find_depressions(dem, 0.5, DetectConfig())) == 2


def test_a_circular_pit_is_not_elongated():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=6.0, depth=0.5)
    assert find_depressions(dem, 0.5, DetectConfig())[0].elongation > 0.7


def test_reported_volume_approximates_the_analytic_volume():
    dem = add_pit(flat((150, 150)), 0.5, (75, 75), diameter=6.0, depth=0.5)
    found = find_depressions(dem, 0.5, DetectConfig())[0]
    expected = paraboloid_volume(diameter=6.0, amplitude=0.5)
    # Cells below the depth threshold are excluded, so measured volume is a
    # slight underestimate.
    assert 0.75 * expected < found.volume_m3 < expected


def test_an_elongated_trench_is_rejected_but_a_circular_pit_of_comparable_area_is_accepted():
    # 1 m-wide (2 cells) × 8 m-long (16 cells) trench, 0.5 m deep, cut into
    # flat ground by subtracting a constant depth from a rectangular slice.
    # The trench is fully surrounded by flat ground, so a closed depression forms.
    cellsize = 0.5
    dem_trench = flat((80, 80))
    dem_trench[38:40, 20:36] -= 0.5
    assert find_depressions(dem_trench, cellsize, DetectConfig()) == []
    # Control: trench is found when the elongation filter is relaxed, proving
    # elongation is what rejects it rather than depth, diameter, or slope.
    assert find_depressions(dem_trench, cellsize, DetectConfig(min_elongation=0.0)) != []
    # A circular pit of comparable area (~4 m diameter) is accepted under the
    # default config.
    dem_pit = add_pit(flat((80, 80)), cellsize, (40, 40), diameter=4.0, depth=0.5)
    assert len(find_depressions(dem_pit, cellsize, DetectConfig())) == 1


def test_a_depression_on_ground_too_steep_to_dig_is_rejected():
    # Depth must exceed the plane's drop across the pit radius (1.2 * 2.0 m),
    # or no closed depression forms at all and the test would pass for the
    # wrong reason. The control assertion below pins that down.
    dem = add_plane(flat((150, 150)), cellsize=0.5, dzdx=1.2, dzdy=0.0)
    dem = add_pit(dem, 0.5, (75, 75), diameter=4.0, depth=3.0)
    assert find_depressions(dem, 0.5, DetectConfig(max_slope_deg=35.0)) == []
    # Control: the same depression survives when the slope filter is relaxed,
    # proving the slope filter is what rejected it.
    assert find_depressions(dem, 0.5, DetectConfig(max_slope_deg=80.0)) != []
