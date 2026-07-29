import numpy as np

from pegmatite_prospector.detect.config import DetectConfig
from pegmatite_prospector.detect.morphometry import find_depressions
from tests.synthetic import add_pit, add_plane, flat, paraboloid_volume


def test_a_prospect_sized_pit_is_detected():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=2.0, depth=0.4)
    found = find_depressions(dem, 0.5, DetectConfig())
    assert len(found) == 1
    # rtol=0 so the stated 1e-6 is the whole tolerance: the default 1e-5 relative
    # term is four times atol at a depth of 0.4 m.
    assert np.isclose(found[0].max_depth_m, 0.4, rtol=0, atol=1e-6)


def test_a_shallow_dimple_is_rejected():
    dem = add_pit(flat((100, 100)), 0.5, (50, 50), diameter=2.0, depth=0.1)
    assert find_depressions(dem, 0.5, DetectConfig()) == []


def test_a_pit_far_larger_than_a_hand_dug_working_is_rejected():
    dem = add_pit(flat((300, 300)), 0.5, (150, 150), diameter=60.0, depth=2.0)
    assert find_depressions(dem, 0.5, DetectConfig()) == []


def test_a_pit_narrower_than_a_boot_scuff_is_rejected_by_the_diameter_floor():
    # Three cells cut 0.4 m deep: 0.75 m2 of area, an equivalent diameter of
    # 0.98 m, just under the 1.0 m floor. The footprint is cut directly rather
    # than with `add_pit` because a sub-metre paraboloid loses every cell but its
    # centre to `min_depth_m` and never forms a labelled depression at all, which
    # would make this a test of the depth threshold instead.
    cellsize = 0.5
    dem = flat((80, 80))
    for row, col in [(40, 40), (40, 41), (41, 40)]:
        dem[row, col] -= 0.4
    assert find_depressions(dem, cellsize, DetectConfig()) == []
    # Controls proving it is the diameter floor doing the rejecting: relaxing
    # that floor admits the depression, so it does exist and it clears depth,
    # elongation, and ground slope. Relaxing each of those in turn admits
    # nothing, so none of them is the cause.
    admitted = find_depressions(dem, cellsize, DetectConfig(min_diameter_m=0.5))
    assert len(admitted) == 1
    assert admitted[0].equivalent_diameter_m < 1.0
    assert find_depressions(dem, cellsize, DetectConfig(min_depth_m=0.05)) == []
    assert find_depressions(dem, cellsize, DetectConfig(min_elongation=0.0)) == []
    assert find_depressions(dem, cellsize, DetectConfig(max_slope_deg=90.0)) == []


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
    # The one pit geometry, planted twice, varying only the ground it sits on.
    # Holding the pit fixed is what makes this a test of ground slope: a
    # measurement taken inside the footprint cannot tell the two scenes apart
    # except by the walls, and the walls get *shallower* on the steeper plane
    # (45.1 deg flat against 29.7 deg tilted, because the downhill wall is
    # truncated where fill spills out), so a footprint measurement inverts both
    # assertions rather than merely weakening them.
    #
    # 3.0 m x 1.5 m is deeper than the 0.3-0.6 m target so that enough depth
    # survives the downhill spill on the tilted plane for a closed depression to
    # form at all; the retention controls below pin that down.
    def scene(dzdx):
        dem = add_plane(flat((150, 150)), cellsize=0.5, dzdx=dzdx, dzdy=0.0)
        return add_pit(dem, 0.5, (75, 75), diameter=3.0, depth=1.5)

    # A steep-sided pit on flat ground is diggable ground and must survive. This
    # is the regression: its own walls are far steeper than `max_slope_deg`.
    on_flat = find_depressions(scene(0.0), 0.5, DetectConfig())
    assert len(on_flat) == 1
    assert on_flat[0].mean_slope_deg < 10.0

    # The same pit on a 42 deg hillside is rejected.
    steep = scene(0.9)
    assert find_depressions(steep, 0.5, DetectConfig()) == []
    # Controls: the depression is retained on the tilted plane, and the ground
    # slope it reports is the hillside's, so the rejection is the slope filter
    # acting on ground slope rather than the depression failing to form.
    retained = find_depressions(steep, 0.5, DetectConfig(max_slope_deg=90.0))
    assert len(retained) == 1
    assert retained[0].mean_slope_deg > 40.0


def test_a_neighbouring_pits_walls_are_excluded_from_measured_ground_slope():
    # Two 2 m pits on flat ground 2.5 m apart, so each sits inside the other's
    # 2.0 m slope ring. Ground slope is 0, so every degree reported is artefact:
    # the pit's own rim flare, plus -- unless the neighbour's *labelled* cells are
    # excluded -- its walls. Excluding only this depression's own label measures
    # 6.66 deg here against the shipped 4.87.
    #
    # The residual 4.87 against a lone pit's 3.20 is the neighbour's rim flare,
    # which is unlabelled ground and correctly included. So the bound below sits
    # between the two measurements rather than at the lone-pit value.
    cellsize = 0.5
    lone = add_pit(flat((150, 150)), cellsize, (75, 60), diameter=2.0, depth=0.6)
    paired = add_pit(lone, cellsize, (75, 65), diameter=2.0, depth=0.6)

    assert find_depressions(lone, cellsize, DetectConfig())[0].mean_slope_deg < 3.5
    neighbours = find_depressions(paired, cellsize, DetectConfig())
    # Guard the fixture: the pits must stay separate labels, or there is no
    # neighbour label to exclude and the assertion below is vacuous.
    assert len(neighbours) == 2
    for depression in neighbours:
        assert depression.mean_slope_deg < 5.5
